"""Uygulama servisi: ilk kurulum, manifest, yedekleme orkestrasyonu, geri yükleme, zamanlanmış çalışma.
Arayüzden bağımsızdır; arayüz ve --scheduled kipi bunu kullanır."""
import contextlib, json, os, sys, datetime, socket, tempfile, re, shutil, stat, warnings
from pathlib import Path
if os.name == 'nt':        # Windows sertifika deposu (TLS doğrulaması açık kalır)
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass
from . import paths, radar, plans, capacity, scheduler, winlock, scope, protocol, device
from .db import DB, now
from .profiles import Profiles
from .manifest import build, build_outside, apply_overrides, exclude_sqlite_sidecars

sys.path.insert(0, str(paths.APP_DIR))
from vault_core import SecretStore, R2  # noqa: E402

PROFILES_FILE = paths.APP_DIR / 'YEDEKLEME_PROFILLERI.json'


def local_profiles_file():
    return paths.STATE / 'profiles_local.json'


def load_profiles():
    """Paket profilleri + bu cihazda klasör atanarak eklenen genel profiller (durum klasöründe)."""
    if not PROFILES_FILE.exists():
        return None
    profiles = Profiles.load(PROFILES_FILE)
    try:
        extra = json.loads(local_profiles_file().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return profiles
    for name, spec in extra.items():
        try:
            profiles.project(spec.get('project_id') or name)
        except KeyError:
            profiles.data['projects'][name] = spec
    return profiles


class CapacityBlocked(RuntimeError):
    pass


class ConnectionFailed(RuntimeError):
    pass


class PartialBackup(RuntimeError):
    pass


@contextlib.contextmanager
def backup_staging():
    root = paths.STAGING.resolve()
    workspace = Path(tempfile.mkdtemp(prefix='spv141-', dir=root))
    try:
        yield workspace
    finally:
        if workspace.resolve().parent == root:
            try:
                shutil.rmtree(paths.long_path(workspace), onerror=retry_readonly_staged_file)
            except OSError as e:
                warnings.warn(f'Geçici SPV kopyası temizlenemedi: {e}', RuntimeWarning, stacklevel=2)


def retry_readonly_staged_file(remove, name, error):
    path = Path(name)
    attrs = path.lstat()
    if not isinstance(error[1], PermissionError) or not stat.S_ISREG(attrs.st_mode) or getattr(attrs, 'st_file_attributes', 0) & 0x400:
        raise error[1]
    path.chmod(stat.S_IWRITE | stat.S_IREAD)
    remove(name)


class Service:
    def __init__(self, db_path=None):
        paths.ensure()
        self.db = DB(db_path)
        self.profiles = load_profiles()
        self.store = SecretStore(paths.STATE / 'settings.dpapi')

    # ------------------------------------------------------------ kurulum
    def first_run(self):
        if not self.db.setting('device'):
            self.db.set_setting('device', socket.gethostname())
        device.ensure_id()
        return {'sync': radar.sync(self.db)}

    # ------------------------------------------------------------ manifest
    def inv_name(self, pid):
        p = self.db.project(pid)
        try:
            return json.loads(p['inventory_json'])['name']
        except (TypeError, ValueError, KeyError):
            return p['name']

    def primary(self, pid):
        r = self.db.one("SELECT path FROM sources WHERE project_id=? AND role='primary' ORDER BY id LIMIT 1", (pid,))
        return r['path'] if r else None

    def has_profile(self, pid):
        if not self.profiles:
            return False
        try:
            self.profiles.project(self.inv_name(pid))
            return True
        except KeyError:
            return False

    def manifests(self, pid, profile):
        """Proje için kesin dosya seçimi: birincil kaynak (profil kuralları) + yedeğe dahil dış kaynaklar."""
        out = []
        p = self.db.project(pid)
        if profile == 'D':
            return out
        for s in scope.active_sources(self, pid):
            root = scope.source_path(s)
            if not root.exists():
                raise FileNotFoundError('Kaynak bulunamadı: ' + str(root))
            if s['role'] == 'primary' and not root.is_file():
                if not self.has_profile(pid):
                    raise ValueError(f'{p["name"]}: profil kuralı yok — önce profil tanımlayın (inceleme bekliyor).')
                m = build(self.profiles, self.inv_name(pid), pid, profile, root, include_git=p.get('include_git') or 'auto')
                out.append(apply_overrides(m, self.overrides(pid, profile), self.profiles))
            else:
                label = p['name'] if s['role'] == 'primary' else f"{p['name']} • {s['label'] or s['path']}"
                out.append(build_outside(pid, label, root))
        return [exclude_sqlite_sidecars(m) for m in out]

    def overrides(self, pid, profile):
        return self.db.setting(f'override:{pid}:{profile}', []) or []

    def set_override(self, pid, profile, rel, folder, include, reason=''):
        if profile not in ('A', 'B', 'C'):
            raise ValueError('A/B/C profili seçin.')
        rel = rel.replace('/', '\\').strip('\\')
        if not rel or ':' in rel or any(x in ('', '.', '..') for x in rel.split('\\')):
            raise ValueError('Geçersiz göreli yol.')
        rules = [r for r in self.overrides(pid, profile) if (r['rel'].casefold(), r['folder']) != (rel.casefold(), folder)]
        if include is not None:
            rules.append({'rel': rel, 'folder': folder, 'include': bool(include), 'reason': reason or 'Kullanıcı kararı'})
        self.db.set_setting(f'override:{pid}:{profile}', rules)

    def scope_hash(self, pid, profile):
        return scope.current(self, pid, profile)

    def check_approval(self, pid, profile, approved, actual, plan_id):
        """Return a migration proof without modifying the approved plan or its items."""
        if actual == approved:
            return None
        if approved and not approved.startswith(scope.PREFIX):
            key = f'scope-migration:{plan_id}:{pid}:{profile}'
            migrated = self.db.setting(key) if plan_id is not None else None
            if migrated and migrated.get('previous') == approved:
                if migrated.get('current') == actual:
                    return None
            elif plan_id is not None:
                proof = scope.migration_proof(self, pid, profile, approved)
                if proof:
                    return key, {'plan_id': plan_id, 'project_id': pid, 'profile': profile, 'previous': approved,
                                 'current': actual, 'proof': proof, 'time': now()}
        raise scope.ScopeChanged('Onaylı plan kapsamı değişti veya doğrulanamadı; yeniden onaylayın.')

    # ------------------------------------------------------------ R2 / restic
    def creds(self):
        c = self.store.load()
        if not c:
            raise RuntimeError('Bağlantı ayarı yok. Kurulum sihirbazından veya Ayarlar ekranından girin.')
        return c

    def restic_exe(self):
        exe = self.db.setting('restic_exe') or paths.find_restic()
        if not exe or not Path(exe).is_file():
            raise RuntimeError('Restic çalıştırılabilir dosyası bulunamadı (Ayarlar).')
        return exe

    def engine(self, settings=None):
        from .backup import Engine
        return Engine(self.restic_exe(), settings or self.creds().env(), host=self.db.setting('device') or socket.gethostname())

    def measure(self):
        c = self.creds()
        u, n, cfg = R2(c).usage()
        self.db.x('INSERT INTO capacity(time,bucket_bytes,objects,repo_scope,other_source) VALUES(?,?,?,?,?)', (now(), u, n, c.bucket, 'v14'))
        return u, n, cfg

    # ------------------------------------------------------------ yedekleme
    def backup_project(self, pid, profile, progress=None, settings=None, check_quota=True, approved_hash=None, plan_id=None, tags=(), reserve_bytes=0):
        from .backup import prepare_sqlite_source, capture_hashes, assert_hashes
        with winlock.exclusive_backup(), backup_staging() as tmp:
            stamp = self.scope_hash(pid, profile)
            migration = None
            if approved_hash is not None:
                migration = self.check_approval(pid, profile, approved_hash, stamp, plan_id)
            ms = self.manifests(pid, profile)
            if not ms or not any(m.included for m in ms):
                raise ValueError('Seçimde dosya yok.')
            if any(m.errors for m in ms):
                raise RuntimeError('Okunamayan kaynak var; eksik yedek başlatılmadı.')
            if stamp != self.scope_hash(pid, profile):
                raise scope.ScopeChanged('Manifest hazırlanırken yedekleme kapsamı değişti.')
            ms = [m for m in ms if m.included]
            if check_quota:
                try:
                    self.measure()
                except Exception as e:
                    raise ConnectionFailed('R2 kapasite ölçümü başarısız: ' + str(e)) from e
                verdict, why = capacity.preflight(capacity.account(self.db), reserve_bytes + sum(capacity.estimate_rows(m.rows)['upper'] for m in ms))
                if verdict == 'block':
                    raise CapacityBlocked(why)
                if verdict == 'warn':
                    self.db.notify(why, 'warn', pid)
            # All SQLite copies must succeed before any cloud write.
            staged = [prepare_sqlite_source(m, Path(tmp) / str(i)) for i, m in enumerate(ms)]
            if check_quota:
                verdict, why = capacity.preflight(capacity.account(self.db), reserve_bytes + sum(capacity.estimate_rows(m.rows)['upper'] for m in staged))
                if verdict == 'block':
                    raise CapacityBlocked(why)
            for m in staged:
                capture_hashes(m)
            if stamp != self.scope_hash(pid, profile):
                raise scope.ScopeChanged('Yedek başlatılmadan önce kapsam değişti.')
            if migration:
                self.db.set_setting(*migration)
            try:
                eng = self.engine(settings)
            except Exception as e:
                raise ConnectionFailed(str(e)) from e
            results = []
            for i, (original, m) in enumerate(zip(ms, staged)):
                try:
                    r = eng.backup_manifest(m, tags=[f'project:{pid}', f'device:{device.ensure_id()}', *tags], progress=(lambda pct, i=i: progress and progress((i + pct / 100) * 100 / len(ms))))
                    v = eng.verify_snapshot(m, r['snapshot'])
                    if not v['ok']:
                        raise RuntimeError('Snapshot manifestle eşleşmedi: ' + json.dumps(v, ensure_ascii=False)[:600])
                    assert_hashes(m)
                    mdir = paths.STATE / 'manifests'
                    mdir.mkdir(exist_ok=True)
                    mf = mdir / f"{pid}-{profile}-{r['snapshot']}.json"
                    mj = m.to_json(with_excluded=False)
                    mj['root'] = original.root
                    protocol.atomic_json(mf, mj)
                    self.db.x('INSERT INTO backups(project_id,profile,snapshot_id,source_path,time,files,bytes,added_bytes,manifest_hash,verified,repo_scope,detail) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                              (pid, profile, r['snapshot'], original.root, now(), len(m.included), m.totals()['bytes'], r.get('data_added_packed'),
                               m.digest(), 1, (settings or {}).get('RESTIC_REPOSITORY', 'r2'), json.dumps({'verify': v, 'manifest_file': str(mf), 'warnings': r['warnings']}, ensure_ascii=False)))
                except Exception as e:
                    if results:
                        raise PartialBackup(f'{len(results)}/{len(ms)} kaynak doğrulandı: {e}') from e
                    if re.search(r'(dial tcp|connection refused|no such host|network is unreachable|TLS handshake timeout|AccessDenied|invalidaccesskeyid|signaturedoesnotmatch)', str(e), re.I):
                        raise ConnectionFailed(str(e)) from e
                    raise
                results.append({'source': original.root, 'snapshot': r['snapshot'], 'verify': v, 'added': r.get('data_added_packed')})
        self.db.record(f'Yedek • {self.db.project(pid)["name"]} [{profile}]', 'Başarılı', json.dumps(results, ensure_ascii=False))
        return results

    def restore(self, snapshot, target, settings=None):
        from .backup import compare_restore
        res = {'snapshot': snapshot, 'target': str(target), 'compare': None, 'verification': 'Restic --verify'}
        try:
            with winlock.exclusive_backup():
                m, hashes = self.restore_manifest(snapshot)
                self.engine(settings).restore_to(snapshot, target)
                if m:
                    res['compare'] = compare_restore(m, target, hashes)
                    res['verification'] += ' + snapshot SHA-256'
                    if not res['compare']['ok']:
                        raise RuntimeError('Geri yükleme dosya listesi veya SHA-256 uyuşmazlığı: ' + str(res['compare']['mismatch']))
        except Exception as e:
            self.db.record('Geri yükleme', 'Hata', str(e))
            raise
        self.db.record('Geri yükleme', 'Başarılı' if m else 'Restic doğrulaması', json.dumps(res, ensure_ascii=False)[:1500])
        return res

    def restore_manifest(self, snapshot):
        from .manifest import Manifest
        if not re.fullmatch(r'[a-f0-9]{8,64}', snapshot):
            raise ValueError('Snapshot kimliği geçersiz.')
        records = self.db.q('SELECT * FROM backups WHERE snapshot_id LIKE ?', (snapshot + '%',))
        if len({r['snapshot_id'] for r in records}) > 1:
            raise ValueError('Snapshot öneki birden çok kayda eşleşiyor.')
        b = next((r for r in records if r.get('manifest_hash')), None)
        if not b:
            return None, None
        try:
            detail = json.loads(b['detail'])
            original = Path(detail['manifest_file'])
            local = paths.STATE / 'manifests' / original.name
            mf = local if local.is_file() else original
            mj = json.loads(mf.read_text(encoding='utf-8'))
            rows = mj['files']
            if (mj['schema'] != 'spv.manifest/1.0' or mj['project_id'] != b['project_id']
                    or mj['profile'] not in (b['profile'], 'DIS') or mj['root'] != b['source_path']
                    or mj['kind'] not in ('project', 'top_files_only', 'outside', 'file') or mj['errors']
                    or not rows or len(rows) != b['files']):
                raise ValueError('Manifest kimliği veya dosya sayısı uyuşmuyor.')
            hashes = {}
            names = set()
            for r in rows:
                rel = r['rel']
                parts = rel.split('\\')
                if ('/' in rel or ':' in rel or any(x in ('', '.', '..') for x in parts)
                        or rel.casefold() in names or not r['included'] or not re.fullmatch(r'[a-f0-9]{64}', r['sha256'])):
                    raise ValueError('Geçersiz dosya yolu veya SHA-256.')
                names.add(rel.casefold())
                hashes[rel] = r['sha256']
            m = Manifest(mj['project_id'], mj['project'], mj['profile'], mj['root'], rows, [], [], kind=mj['kind'])
            if m.digest() != mj['digest'] or m.digest() != b['manifest_hash']:
                raise ValueError('Manifest özeti uyuşmuyor.')
            return m, hashes
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as e:
            raise RuntimeError('Snapshot manifesti eksik veya bozuk: ' + str(e)) from e

    # ------------------------------------------------------------ zamanlama
    def scheduled_run(self):
        from .scheduler import Code, Result
        row = self.db.one("SELECT value FROM settings WHERE key='schedule'")
        sch = json.loads(row['value']) if row else {}
        if not sch.get('enabled'):
            return Result(Code.SKIPPED, 'Zamanlama kapalı')
        current = datetime.datetime.now()
        interval = sch.get('interval', 'daily')
        if interval == 'weekdays' and current.weekday() >= 5:
            return Result(Code.SKIPPED, 'İş günü dışında')
        if (sch.get('next') or 0) > current.timestamp():
            return Result(Code.SKIPPED, 'Zamanı gelmedi')
        sch['next'] = scheduler.next_due(interval, sch.get('clock', '18:00'), current)
        claimed = self.db.x("UPDATE settings SET value=? WHERE key='schedule' AND value=?",
                            (json.dumps(sch, ensure_ascii=False), row['value']))
        if claimed.rowcount != 1:
            return Result(Code.SKIPPED, 'Zamanlama başka süreç tarafından alındı veya değiştirildi')
        ap = plans.latest(self.db, 'approved')
        selected = [(pid, it) for pid, it in plans.items(self.db, ap['id']).items() if it['option'] in ('A', 'B', 'C')] if ap else []
        if not selected:
            msg = 'Yedeklenecek proje içeren onaylı plan yok.'
            self.db.record('Otomatik yedekleme', 'Hata', msg)
            self.db.notify(msg, 'warn')
            return Result(Code.NO_APPROVAL, msg)
        categories = {scope.ScopeChanged: Code.SCOPE, CapacityBlocked: Code.CAPACITY, ConnectionFailed: Code.CONNECTION,
                      winlock.BackupBusy: Code.BUSY, PartialBackup: Code.PARTIAL}
        done, errors = 0, []
        codes = set()
        for pid, it in selected:
            try:
                if not it['manifest_hash']:
                    raise scope.ScopeChanged('Onaylı kapsam özeti eksik; yeni taslak onaylayın.')
                self.backup_project(pid, it['option'], approved_hash=it['manifest_hash'], plan_id=ap['id'])
                done += 1
            except Exception as e:  # noqa: BLE001
                code = categories.get(type(e), Code.FAILED)
                codes.add(code)
                name = (self.db.project(pid) or {}).get('name', pid)
                errors.append(f'[{code.name}] {name}: {e}')
                if code in (Code.BUSY, Code.CONNECTION, Code.CAPACITY):
                    break
        code = Code.PARTIAL if (done and errors) or Code.PARTIAL in codes else Code.OK if not codes else next(iter(codes)) if len(codes) == 1 else Code.FAILED
        summary = f'Plan #{ap["id"]}: {done}/{len(selected)} proje; {len(errors)} hata; {len(selected) - done - len(errors)} denenmedi'
        detail = summary + (' | ' + ' | '.join(errors) if errors else '')
        self.db.record('Otomatik yedekleme', 'Başarılı' if code == Code.OK else 'Kısmi' if code == Code.PARTIAL else 'Hata', detail)
        if errors:
            self.db.notify('Otomatik yedekte sorun: ' + errors[0][:300], 'error')
        return Result(code, detail)
