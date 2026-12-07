"""Profil tabanlı Restic yedekleme, snapshot↔manifest doğrulaması, geri yükleme ve SHA-256 karşılaştırması.

Restic'e yalnız manifestteki dosyalar --files-from-verbatim ile verilir (dışlama deseni değil, kesin liste).
Yedekten sonra `restic ls --json` ile snapshot içeriği okunur ve manifestle BİREBİR karşılaştırılır.
"""
import contextlib
import os, sys, json, queue, threading, subprocess, tempfile, time, sqlite3, shutil, datetime, urllib.parse
from pathlib import Path
from . import paths
from .manifest import Manifest, sha256, scan, relpath

sys.path.insert(0, str(paths.APP_DIR))
from vault_core import Restic  # noqa: E402  (V1.3'ten değiştirilmeden alındı)


def _norm(p):
    return p.replace('/', '\\').strip('\\').casefold()


class Engine(Restic):
    """V1.3 Restic sınıfını genişletir (gizli bilgileri argümana koymaz, ortamı izole eder)."""

    def __init__(self, exe, settings, host=None):
        super().__init__(exe, {'RESTIC_CACHE_DIR': str(paths.STATE / 'restic-cache'), **settings})
        self.host = host

    def _popen_json(self, args, cwd, progress=None, timeout=6 * 3600):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('RESTIC_', 'AWS_'))}
        env.update(self.settings)
        env['RESTIC_PROGRESS_FPS'] = '1'
        events, summary, errors = queue.Queue(), None, []
        with tempfile.TemporaryFile() as err:
            p = subprocess.Popen([self.exe, *args], cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=err, text=True, encoding='utf-8',
                                 errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            t = threading.Thread(target=lambda: ([events.put(l) for l in p.stdout], events.put(None)), daemon=True)
            t.start()
            deadline = time.monotonic() + timeout
            try:
                while True:
                    if time.monotonic() > deadline:
                        raise TimeoutError('Restic zaman aşımı; yedek başarılı sayılmadı.')
                    try:
                        line = events.get(timeout=.25)
                    except queue.Empty:
                        continue
                    if line is None:
                        break
                    try:
                        o = json.loads(line)
                    except ValueError:
                        continue
                    mt = o.get('message_type')
                    if mt == 'status' and progress:
                        progress(min(99.0, float(o.get('percent_done', 0)) * 100))
                    elif mt == 'summary':
                        summary = o
                    elif mt == 'error':
                        errors.append(str(o.get('error', {}).get('message') or o)[:300])
                rc = p.wait(timeout=60)
                if rc not in (0, 3) or (rc == 3 and not summary):
                    err.seek(0)
                    msg = err.read().decode('utf-8', 'replace')[-1800:]
                    for k, v in self.settings.items():
                        if v and ('KEY' in k or 'PASSWORD' in k):
                            msg = msg.replace(v, '[gizli]')
                    raise RuntimeError(f'Restic hata kodu {rc}: {msg}')
                if rc == 3:
                    raise RuntimeError('Restic bazı dosyaları okuyamadı (çıkış kodu 3) — yedek başarılı sayılmadı.')
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
                t.join(timeout=2)
                p.stdout.close()
        return summary, errors

    def backup_manifest(self, m: Manifest, tags=(), progress=None):
        if not m.included:
            raise ValueError(f'{m.project_name} / {m.profile}: seçimde dosya yok.')
        lst = m.write_files_from()
        cwd = str(Path(m.root).parent)
        args = ['--json', 'backup', '--force', '--files-from-verbatim', str(lst)]
        for t in ('spv14', f'profile:{m.profile}', *tags):
            args += ['--tag', t]
        if self.host:
            args += ['--host', self.host]
        summary, errs = self._popen_json(args, cwd, progress)
        sid = (summary or {}).get('snapshot_id')
        if not sid:
            raise RuntimeError('Yedek bitti ancak snapshot kimliği alınamadı.')
        return {'snapshot': sid, 'files_new': summary.get('files_new'), 'files_changed': summary.get('files_changed'),
                'files_unmodified': summary.get('files_unmodified'), 'data_added': summary.get('data_added'),
                'data_added_packed': summary.get('data_added_packed'), 'total_files': summary.get('total_files_processed'),
                'total_bytes': summary.get('total_bytes_processed'), 'warnings': errs, 'list_file': str(lst)}

    def ls_files(self, snapshot):
        out = self.run(['ls', '--json', snapshot], timeout=3600)
        res = {}
        for line in out.splitlines():
            try:
                o = json.loads(line)
            except ValueError as e:
                raise RuntimeError('Snapshot dosya listesi okunamadı.') from e
            if o.get('struct_type') == 'node' or o.get('message_type') == 'node' or 'type' in o and 'path' in o:
                if o.get('type') == 'file':
                    key = _norm(o['path'])
                    if key in res or type(o.get('size')) is not int:
                        raise RuntimeError('Snapshot dosya listesinde yinelenen yol veya geçersiz boyut.')
                    res[key] = o['size']
        return res

    def verify_snapshot(self, m: Manifest, snapshot):
        """Snapshot içeriği ↔ manifest birebir mi? (yol + boyut)"""
        snap = self.ls_files(snapshot)
        want = {_norm(e): r['size'] for e, r in zip(m.restic_entries(), m.included)}
        # mutlak yol kaydedildiyse (ör. /D/...), sondan eşle
        if want and snap and not set(want) & set(snap):
            base = _norm(str(Path(m.root).parent))
            prefix = base.replace(':', '') + '\\'
            snap = {k[len(prefix):] if k.startswith(prefix) else k: v for k, v in snap.items()}
        missing = sorted(k for k in want if k not in snap)
        extra = sorted(k for k in snap if k not in want)
        size_diff = sorted(k for k in want if k in snap and snap[k] is not None and snap[k] != want[k])
        return {'ok': not (missing or extra or size_diff), 'manifest_files': len(want), 'snapshot_files': len(snap),
                'missing': missing[:50], 'extra': extra[:50], 'size_diff': size_diff[:50]}

    def restore_to(self, snapshot, target):
        return self.restore(snapshot, target)


def compare_restore(m: Manifest, target, hashes=None):
    """Geri yüklenen dosyaları kaynakla (veya kayıtlı SHA-256 ile) karşılaştırır."""
    files, errors, links = scan(target)
    expected = set(m.restic_entries())
    actual = {f['rel'] for f in files}
    target = Path(target) if m.kind == 'file' else Path(target) / Path(m.root).name
    bad = sorted(actual - expected) + [e['rel'] for e in errors] + links
    checked = 0
    for r in m.included:
        src = Path(m.root) if m.kind == 'file' else relpath(m.root, r['rel'])
        dst = relpath(target, r['rel'])
        try:
            h_dst = sha256(dst)
            h_src = hashes.get(r['rel']) if hashes is not None else sha256(src)
            if h_src is None:
                bad.append(r['rel'] + ' (snapshot SHA-256 eksik)')
                continue
            checked += 1
            if h_dst != h_src:
                bad.append(r['rel'])
        except OSError as e:
            bad.append(f"{r['rel']} ({e.strerror})")
    return {'ok': not bad and checked == len(m.included), 'checked': checked, 'mismatch': bad[:50]}


def sqlite_consistent_copies(m: Manifest, project_id):
    """Manifestteki SQLite dosyalarının tutarlı kopyalarını (sqlite3 backup API) staging altında oluşturur."""
    dbs = [r for r in m.included if r.get('sqlite')]
    if not dbs:
        return None
    stage = paths.STAGING / f'sqlite-{project_id}' / Path(m.root).name
    if stage.exists():
        shutil.rmtree(paths.long_path(stage))
    report = []
    for r in dbs:
        src = Path(m.root) / r['rel']
        dst = stage / r['rel']
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            s = sqlite3.connect('file:' + urllib.parse.quote(src.as_posix(), safe='/:') + '?mode=ro', uri=True, timeout=30)
            d = sqlite3.connect(str(dst))
            with d:
                s.backup(d)
            ok = d.execute('PRAGMA integrity_check').fetchone()[0]
            s.close()
            d.close()
            report.append({'rel': r['rel'], 'integrity': ok})
        except sqlite3.Error as e:
            report.append({'rel': r['rel'], 'error': str(e)})
    files, errors, links = scan(stage)
    rows = [{'rel': f['rel'], 'size': f['size'], 'mtime': f['mtime'], 'included': True, 'reason': 'SQLite tutarlı kopya (backup API)'} for f in files]
    return Manifest(project_id, m.project_name + ' [SQLite tutarlı kopya]', m.profile, stage, rows, errors, links, kind='sqlite'), report


def prepare_sqlite_source(m, base):
    """Copy selected source into isolated staging when it contains live SQLite.
    SQLite backup API replaces live DB bytes; WAL/SHM/journal are not copied.
    No source is changed. Return staged manifest with same snapshot-relative paths.
    """
    dbs = [r for r in m.included if r.get('sqlite')]
    if not dbs:
        return m
    target = Path(base) / Path(m.root).name
    sidecars = {r['rel'].casefold() + s for r in dbs for s in ('-wal', '-shm', '-journal')}
    rows = []
    for r in m.included:
        if r['rel'].casefold() in sidecars:
            continue
        src = Path(m.root) if m.kind == 'file' else relpath(m.root, r['rel'])
        dst = target if m.kind == 'file' else relpath(target, r['rel'])
        dst_long = Path(paths.long_path(dst))
        dst_long.parent.mkdir(parents=True, exist_ok=True)
        if r.get('sqlite'):
            source_uri = src.resolve().as_uri() + '?mode=ro'
            if os.name == 'nt' and len(str(src.resolve())) >= 240:
                source_uri = 'file:' + urllib.parse.quote(paths.long_path(src), safe='\\:/') + '?mode=ro&vfs=win32-longpath'
            with contextlib.closing(sqlite3.connect(source_uri, uri=True, timeout=30)) as s:
                with contextlib.closing(sqlite3.connect(str(dst_long), timeout=30)) as d:
                    s.backup(d)
                    if d.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                        raise RuntimeError('SQLite bütünlük testi başarısız: ' + r['rel'])
        else:
            shutil.copy2(paths.long_path(src), dst_long)
        st = dst_long.stat()
        rows.append(dict(r, size=st.st_size, mtime=st.st_mtime))
    return Manifest(m.project_id, m.project_name, m.profile, target, rows, [], [], kind=m.kind)


def capture_hashes(m):
    for r in m.included:
        src = Path(m.root) if m.kind == 'file' else relpath(m.root, r['rel'])
        if Path(paths.long_path(src)).stat().st_size != r['size']:
            raise RuntimeError('Dosya boyutu seçimden sonra değişti: ' + r['rel'])
        r['sha256'] = sha256(src)
    return m


def assert_hashes(m):
    for r in m.included:
        src = Path(m.root) if m.kind == 'file' else relpath(m.root, r['rel'])
        if sha256(src) != r['sha256']:
            raise RuntimeError('Dosya yedekleme sırasında değişti: ' + r['rel'])
