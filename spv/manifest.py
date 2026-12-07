"""Dosya manifesti: profil kurallarını canlı dosya sistemine uygular, her dosyanın neden dahil/hariç olduğunu kaydeder.

- Uzun yollar (\\\\?\\), Türkçe karakterler, boşluklar ve özel karakterler desteklenir.
- Sembolik bağlantı / junction izlenmez; raporlanır.
- Erişilemeyen öğeler projeyi "okunamadı" yapmaz; ayrı listelenir.
- Restic için verbatim liste: her satır bir dosya, kaynak kökünün üst klasörüne göreli (V1.3 ile aynı göreli kaynak yaklaşımı).
"""
import os, json, hashlib, datetime
from pathlib import Path
from . import paths

def relpath(root, rel):
    return Path(root).joinpath(*rel.replace('\\', '/').split('/'))


SQLITE_MAGIC = b'SQLite format 3\x00'
ELECTRON_CACHE = {'cache', 'code cache', 'gpucache', 'dawncache', 'dawngraphitecache', 'dawnwebgpucache', 'crashpad', 'shadercache',
                  'grshadercache', 'graphitedawncache', 'blob_storage', 'service worker'}


def scan(root, top_files_only=False, skip_dirs=None):
    """root altındaki dosyalar → (files, errors, links). files: rel, name, ext, size, mtime, depth."""
    root = Path(root)
    if root.is_symlink() or (os.name == 'nt' and root.exists() and getattr(root.lstat(), 'st_file_attributes', 0) & 0x400):
        return [], [{'rel': '.', 'error': 'Kaynak bağlantı/junction olamaz'}], ['.']
    files, errors, links = [], [], []
    skip = {s.casefold() for s in (skip_dirs or ())}

    def walk(absdir, rel, depth):
        try:
            it = list(os.scandir(paths.long_path(absdir)))
        except OSError as e:
            errors.append({'rel': rel or '.', 'error': f'{type(e).__name__}: {e.strerror}'})
            return
        for de in it:
            r = (rel + '\\' + de.name) if rel else de.name
            try:
                if de.is_symlink() or (os.name == 'nt' and de.is_dir(follow_symlinks=False) and _is_junction(de)):
                    links.append(r)
                    continue
                if de.is_dir(follow_symlinks=False):
                    if top_files_only or de.name.casefold() in skip:
                        continue
                    walk(os.path.join(absdir, de.name), r, depth + 1)
                else:
                    st = de.stat(follow_symlinks=False)
                    files.append({'rel': r, 'name': de.name, 'ext': os.path.splitext(de.name)[1].lower(), 'size': st.st_size,
                                  'mtime': st.st_mtime, 'depth': depth + 1})
            except OSError as e:
                errors.append({'rel': r, 'error': f'{type(e).__name__}: {e.strerror}'})
    walk(str(root), '', 0)
    return files, errors, links


def _is_junction(de):
    try:
        return bool(de.stat(follow_symlinks=False).st_file_attributes & 0x400)
    except (OSError, AttributeError):
        return False


def is_sqlite(path):
    try:
        with open(paths.long_path(path), 'rb') as f:
            return f.read(16) == SQLITE_MAGIC
    except OSError:
        return False


def sha256(path, chunk=8 << 20):
    h = hashlib.sha256()
    with open(paths.long_path(path), 'rb') as f:
        for b in iter(lambda: f.read(chunk), b''):
            h.update(b)
    return h.hexdigest()


class Manifest:
    def __init__(self, project_id, project_name, profile, root, rows, errors, links, kind='project'):
        self.project_id, self.project_name, self.profile = project_id, project_name, profile
        self.root = str(root)
        self.rows, self.errors, self.links, self.kind = rows, errors, links, kind
        self.created = datetime.datetime.now().isoformat(timespec='seconds')

    @property
    def included(self):
        return [r for r in self.rows if r['included']]

    def totals(self):
        inc = self.included
        return {'files': len(inc), 'bytes': sum(r['size'] for r in inc), 'excluded_files': len(self.rows) - len(inc),
                'excluded_bytes': sum(r['size'] for r in self.rows if not r['included']), 'errors': len(self.errors), 'links': len(self.links),
                'sqlite': sum(1 for r in inc if r.get('sqlite'))}

    def digest(self):
        h = hashlib.sha256()
        for r in sorted(self.included, key=lambda r: r['rel'].casefold()):
            h.update(f"{r['rel']}\x00{r['size']}\x00{int(r['mtime'])}\n".encode('utf-8'))
        return h.hexdigest()

    def restic_entries(self):
        """Kaynak kökünün ÜST klasörüne göreli yollar (cwd = üst klasör)."""
        if self.kind == 'file':
            return [Path(self.root).name for r in self.included]
        base = Path(self.root).name
        if self.kind == 'top_files_only':
            return [base + '\\' + r['rel'] for r in self.included]
        return [base + '\\' + r['rel'] for r in self.included]

    def write_files_from(self, path=None):
        paths.ensure()
        path = Path(path or (paths.STAGING / f'files-from-{self.project_id}-{self.profile}-{datetime.datetime.now():%Y%m%d%H%M%S}.txt'))
        # verbatim: satır sonu \n, kaçış/yorum yok; UTF-8
        path.write_bytes(('\n'.join(self.restic_entries()) + '\n').encode('utf-8'))
        return path

    def to_json(self, with_excluded=True):
        return {'schema': 'spv.manifest/1.0', 'project_id': self.project_id, 'project': self.project_name, 'profile': self.profile,
                'root': self.root, 'kind': self.kind, 'created': self.created, 'digest': self.digest(), 'totals': self.totals(),
                'files': [{k: r[k] for k in ('rel', 'size', 'mtime', 'included', 'reason', 'sha256') if k in r} | ({'sqlite': True} if r.get('sqlite') else {})
                          for r in self.rows if with_excluded or r['included']],
                'errors': self.errors, 'links': self.links}

    def reasons_summary(self):
        agg = {}
        for r in self.rows:
            k = ('DAHİL — ' if r['included'] else 'HARİÇ — ') + r['reason']
            a = agg.setdefault(k, [0, 0])
            a[0] += 1
            a[1] += r['size']
        return sorted(([k, n, b] for k, (n, b) in agg.items()), key=lambda x: -x[2])


def build(profiles, project_name, project_id, profile, root, include_git='auto', detect_sqlite=True):
    pc = profiles.project(project_name)
    top = pc.get('scan') == 'top_files_only'
    files, errors, links = scan(root, top_files_only=top)
    res = profiles.evaluate(files, project_name, profile, root=root, include_git=include_git)
    for rule in pc['profiles'].get(profile, {}).get('rules', []):
        if rule.get('source') and not profiles._json_sources(rule['source'], root)[2]:
            errors.append({'rel': rule['source']['file'], 'error': 'Profil kaynak listesi okunamadı'})
    rows = []
    for f, inc, why in res:
        row = {'rel': f['rel'], 'size': f['size'], 'mtime': f['mtime'], 'included': inc, 'reason': why}
        if inc and detect_sqlite and f['ext'] in ('.db', '.sqlite', '.sqlite3', '.db3') and is_sqlite(relpath(root, f['rel'])):
            row['sqlite'] = True
        rows.append(row)
    return Manifest(project_id, project_name, profile, root, rows, errors, links, kind='top_files_only' if top else 'project')


def build_outside(project_id, label, root):
    """PROGRAMLAR dışı veri kaynağı: tamamı, Electron önbellekleri hariç."""
    if Path(root).is_file() and not Path(root).is_symlink():
        st = Path(root).stat()
        return Manifest(project_id, label, 'DIS', root, [{'rel': Path(root).name, 'size': st.st_size, 'mtime': st.st_mtime, 'included': True, 'reason': 'Tekil dış kaynak', 'sqlite': is_sqlite(root)}], [], [], kind='file')
    files, errors, links = scan(root, skip_dirs=ELECTRON_CACHE)
    rows = [{'rel': f['rel'], 'size': f['size'], 'mtime': f['mtime'], 'included': True, 'reason': 'Dış veri kaynağı (önbellekler hariç)'}
            for f in files]
    for r in rows:
        if r['rel'].lower().endswith(('.sqlite', '.sqlite3', '.db', '.db3')) and is_sqlite(relpath(root, r['rel'])):
            r['sqlite'] = True
    return Manifest(project_id, label, 'DIS', root, rows, errors, links, kind='outside')


def apply_overrides(m, overrides, profiles=None):
    """Explicit last matching rule; dependency exclusion remains absolute."""
    if m.profile == 'D':
        return m
    for r in m.rows:
        key = r['rel'].replace('/', '\\').casefold()
        for rule in overrides:
            pat = rule['rel'].replace('/', '\\').strip('\\').casefold()
            if key != pat and not (rule['folder'] and key.startswith(pat + '\\')):
                continue
            if rule['include'] and profiles and profiles.dep_re.search(r['rel']):
                continue
            r['included'] = rule['include']
            r['reason'] = 'Manuel seçim — ' + rule['reason']
            if r['included'] and r['rel'].lower().endswith(('.db', '.sqlite', '.sqlite3', '.db3')):
                r['sqlite'] = is_sqlite(relpath(m.root, r['rel']))
    return m


def exclude_sqlite_sidecars(m):
    names = {r['rel'].casefold() + suffix for r in m.included if r.get('sqlite') for suffix in ('-wal','-shm','-journal')}
    for r in m.rows:
        if r['rel'].casefold() in names:
            r['included'] = False
            r['reason'] = 'SQLite tutarlı kopyasına birleştirilen canlı yan dosya'
    return m
