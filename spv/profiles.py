"""Yedekleme profili kural motoru (A/B/C/D).

Kural sırası: her dosya için kurallar baştan sona değerlendirilir, SON eşleşen kural kazanır ('+' dahil, '-' hariç).
Hiçbiri eşleşmezse dosya hariçtir. Sonra genel aşamalar uygulanır:
  1. Bağımlılık klasörleri (node_modules, .venv, venv, site-packages, __pycache__, .pytest_cache, .mypy_cache) her
     profilde hariç — yeniden kurulabilir oldukları için. Kullanıcıya açıkça gösterilir.
  2. A profili: .git ve geçici dosyalar hariç.
  3. B profili: seçilen .git toplamı büyük_git_sınırını (100 MiB) aşarsa .git hariç; project.include_git ile değiştirilebilir.
  4. Koruma kuralları (protect): bağımlılık dışında her şeyin üstündedir (ör. derleme klasörü içindeki gerçek kullanıcı verisi).
C: bağımlılıklar hariç her şey. D: hiçbir şey (yedekleme dışı — silme/gereksiz anlamına gelmez).
"""
import ast, json, re, fnmatch
from pathlib import Path

PROFILE_NAMES = {'A': 'Minimum kurtarılabilir yedek', 'B': 'Önerilen çalışma yedeği', 'C': 'Tam proje arşivi', 'D': 'Şimdilik yedekleme dışında'}
_ALLOWED = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE,
            ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Subscript, ast.Name, ast.Load, ast.Constant, ast.Tuple, ast.List, ast.BinOp,
            ast.Mult, ast.Add, ast.Call, ast.Attribute)
_FIELDS = {'rel', 'rcf', 'name', 'ext', 'size', 'depth', 'project', 'mtime'}


class RuleError(ValueError):
    pass


def compile_cond(expr):
    """Koşul ifadesini güvenli biçimde derler. İzinli: f['alan'], TEXT, MB, karşılaştırma, and/or/not, .casefold()/.lower()."""
    try:
        tree = ast.parse(expr, mode='eval')
    except SyntaxError as e:
        raise RuleError(f'Koşul sözdizimi hatalı: {expr} ({e})')
    for n in ast.walk(tree):
        if not isinstance(n, _ALLOWED):
            raise RuleError(f'Koşulda izin verilmeyen öğe ({type(n).__name__}): {expr}')
        if isinstance(n, ast.Name) and n.id not in ('f', 'TEXT', 'MB'):
            raise RuleError(f'Bilinmeyen ad: {n.id} — {expr}')
        if isinstance(n, ast.Attribute) and n.attr not in ('casefold', 'lower'):
            raise RuleError(f'İzin verilmeyen öznitelik: {n.attr}')
        if isinstance(n, ast.Call) and (not isinstance(n.func, ast.Attribute) or n.args or n.keywords):
            raise RuleError(f'İzin verilmeyen çağrı: {expr}')
        if isinstance(n, ast.Subscript):
            if not (isinstance(n.value, ast.Name) and n.value.id == 'f' and isinstance(n.slice, ast.Constant) and n.slice.value in _FIELDS):
                raise RuleError(f'Yalnız f[alan] erişimine izin var ({sorted(_FIELDS)}): {expr}')
    return compile(tree, '<spv-kural>', 'eval')


class Profiles:
    def __init__(self, data, root_dir=None):
        self.data = data
        g = data['globals']
        self.MB = data['constants']['MB']
        self.TEXT = frozenset(data['constants']['TEXT'])
        self.dep_re = re.compile(g['dependency_regex'], re.I)
        self.git_re = re.compile(g['git_regex'], re.I)
        self.temp_re = re.compile(g['temp_regex'], re.I)
        self.temp_ext = set(g['temp_ext'])
        self.big_git = g['big_git_limit_bytes']
        self.root_dir = root_dir
        self._cache = {}

    @classmethod
    def load(cls, path, root_dir=None):
        return cls(json.loads(Path(path).read_text(encoding='utf-8')), root_dir)

    def project(self, name):
        for k, v in self.data['projects'].items():
            if k == name or v.get('project_id') == name:
                return v
        raise KeyError(name)

    # --- doğrulayıcı
    def validate(self):
        errors, warnings = [], []
        for name, pc in self.data['projects'].items():
            for prof, spec in pc['profiles'].items():
                if prof not in PROFILE_NAMES:
                    errors.append(f'{name}: bilinmeyen profil {prof}')
                for i, r in enumerate(spec.get('rules', [])):
                    if r.get('op') not in ('+', '-'):
                        errors.append(f'{name}/{prof} #{i}: op + veya - olmalı')
                    if not r.get('pattern') and not r.get('source'):
                        errors.append(f'{name}/{prof} #{i}: desen veya kaynak yok')
                    if r.get('cond'):
                        try:
                            compile_cond(r['cond'])
                        except RuleError as e:
                            errors.append(f'{name}/{prof} #{i}: {e}')
                    pat = r.get('pattern') or ''
                    if '/' in pat:
                        warnings.append(f'{name}/{prof} #{i}: "/" yerine "\\\\" kullanın: {pat}')
                if prof in 'AB' and spec.get('mode') == 'rules' and not spec.get('rules'):
                    warnings.append(f'{name}/{prof}: kural yok → boş seçim')
            for p in pc.get('protect', []):
                if not p.get('pattern'):
                    errors.append(f'{name}: koruma kuralında desen yok')
        return errors, warnings

    # --- değerlendirme
    def _cond(self, expr):
        c = self._cache.get(expr)
        if c is None:
            c = self._cache[expr] = compile_cond(expr)
        return c

    def _json_sources(self, src, root):
        key = ('js', src['file'], str(root))
        # JSON references are live; reload each manifest evaluation, not each file.
        if key in self._cache:
            return self._cache[key]
        files, dirs = set(), []
        try:
            base = Path(root).absolute()
            data = json.loads((base.joinpath(*src['file'].replace('\\', '/').split('/'))).read_text(encoding='utf-8-sig'))
            for c in data.get('groups', []):
                for s in c.get('sources', []):
                    p = s['path'].replace('/', '\\').casefold()
                    (dirs.append(p + '\\') if s.get('kind') == 'directory' else files.add(p))
            ok = True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            ok = False
        self._cache[key] = (files, dirs, ok)
        return self._cache[key]

    @staticmethod
    def match(rcf, pat):
        p = pat.casefold()
        if p.endswith('\\'):
            return rcf.startswith(p)
        if any(c in p for c in '*?['):
            return fnmatch.fnmatchcase(rcf, p)
        return rcf == p or rcf.startswith(p + '\\')

    def classify(self, f):
        r = f['rel']
        return {'dep': bool(self.dep_re.search(r)), 'git': bool(self.git_re.search(r)),
                'temp': bool(self.temp_re.search(r)) or f['ext'] in self.temp_ext or f['name'].startswith('~$')}

    def evaluate(self, files, project_name, profile, root=None, include_git='auto'):
        """files: dict listesi (rel, name, ext, size, depth[, mtime]). Dönüş: [(f, dahil_mi, gerekçe)]."""
        for key in list(self._cache):
            if isinstance(key, tuple) and key[0] == 'js':
                self._cache.pop(key, None)
        pc = self.project(project_name)
        spec = pc['profiles'].get(profile, {'mode': 'none'})
        mode = spec.get('mode', 'rules')
        out = []
        env = {'TEXT': self.TEXT, 'MB': self.MB, '__builtins__': {}}
        rules = spec.get('rules', [])
        comp = [(r, self._cond(r['cond']) if r.get('cond') else None) for r in rules]
        protect = [(p, self._cond(p['cond']) if p.get('cond') else None) for p in pc.get('protect', [])] if profile in 'ABC' else []
        for f in files:
            f.setdefault('rcf', f['rel'].casefold())
            f.setdefault('project', pc['name'])
            cls = self.classify(f)
            env['f'] = f
            if mode == 'none':
                inc, why = False, 'D profili — yedekleme dışında (silme anlamına gelmez)'
            elif mode == 'all_minus_dependencies':
                inc, why = True, 'C profili — tam arşiv'
            else:
                inc, why = False, 'Hiçbir dahil kuralı eşleşmedi'
                for i, (r, cc) in enumerate(comp):
                    if r.get('source'):
                        fs, ds, _ = self._json_sources(r['source'], root or self.root_dir or '.')
                        hit = f['rcf'] in fs or any(f['rcf'].startswith(d) for d in ds)
                        pat_txt = '@' + r['source']['file']
                    else:
                        hit = self.match(f['rcf'], r['pattern'])
                        pat_txt = r['pattern']
                    if hit and (cc is None or eval(cc, env)):
                        inc = r['op'] == '+'
                        why = f"Kural #{i + 1} ({r['op']} {pat_txt}{' | ' + r['cond'] if r.get('cond') else ''})"
            if cls['dep']:
                if inc:
                    why = 'Bağımlılık klasörü — yeniden kurulabilir, tüm profillerde hariç'
                inc = False
            elif inc and profile == 'A' and (cls['git'] or cls['temp']):
                inc, why = False, 'A profili — ' + ('Git geçmişi' if cls['git'] else 'geçici/test dosyası') + ' hariç'
            if not cls['dep'] and protect:
                for p, cc in protect:
                    if self.match(f['rcf'], p['pattern']) and (cc is None or eval(cc, env)):
                        if not inc:
                            inc, why = True, 'KORUMA kuralı — ' + p.get('reason', 'kritik veri')
                        break
            f['_git'] = cls['git']
            out.append([f, inc, why])
        if profile == 'B':
            git_sel = sum(f['size'] for f, inc, _ in out if inc and f['_git'])
            drop = (include_git == 'no') or (include_git == 'auto' and git_sel > self.big_git)
            if drop and git_sel:
                for row in out:
                    if row[1] and row[0]['_git']:
                        row[1], row[2] = False, (f'B profili — .git toplamı {git_sel / 1048576:,.0f} MB > {self.big_git / 1048576:,.0f} MB, yalnız C\'de'
                                                 if include_git == 'auto' else 'Proje ayarı: Git geçmişi yedeklenmez')
        if include_git == 'yes' and profile in 'AB':
            for row in out:
                if not row[1] and row[0]['_git'] and not self.dep_re.search(row[0]['rel']):
                    row[1], row[2] = True, 'Proje ayarı: Git geçmişi dahil'
        return out
