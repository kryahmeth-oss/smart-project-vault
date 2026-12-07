"""Bağımlılıksız JSON Schema alt küme doğrulayıcı (type, required, properties, items, enum, pattern, minLength, minimum).
jsonschema paketi kuruluysa onu tercih eder."""
import json, re
from pathlib import Path
from . import paths

TYPES = {'object': dict, 'array': list, 'string': str, 'number': (int, float), 'integer': int, 'boolean': bool, 'null': type(None)}


def _check(v, s, path, errs):
    t = s.get('type')
    if t:
        ts = t if isinstance(t, list) else [t]
        ok = any(isinstance(v, TYPES[x]) and not (x in ('number', 'integer') and isinstance(v, bool)) for x in ts)
        if not ok:
            errs.append(f'{path}: tür {ts} beklenirdi, {type(v).__name__} geldi')
            return
    if 'enum' in s and v not in s['enum']:
        errs.append(f'{path}: {v!r} izinli değil')
    if isinstance(v, str):
        if 'pattern' in s and not re.search(s['pattern'], v):
            errs.append(f'{path}: desen uyuşmadı ({s["pattern"]})')
        if len(v) < s.get('minLength', 0):
            errs.append(f'{path}: çok kısa')
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 'minimum' in s and v < s['minimum']:
        errs.append(f'{path}: {v} < {s["minimum"]}')
    if isinstance(v, dict):
        for r in s.get('required', []):
            if r not in v:
                errs.append(f'{path}: zorunlu alan yok: {r}')
        for k, sub in s.get('properties', {}).items():
            if k in v:
                _check(v[k], sub, f'{path}.{k}', errs)
    if isinstance(v, list) and 'items' in s:
        for i, x in enumerate(v):
            _check(x, s['items'], f'{path}[{i}]', errs)


def validate(obj, schema_name):
    schema = json.loads((paths.SCHEMAS / schema_name).read_text(encoding='utf-8'))
    try:
        import jsonschema  # type: ignore
        return [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(obj)]
    except ImportError:
        errs = []
        _check(obj, schema, '$', errs)
        return errs


def validate_store(directory):
    """Bir .project_vault / merkezi kayıt klasörünün tüm dosyalarını doğrular."""
    d = Path(directory)
    out = {}
    for f, s in (('project.json', 'project.schema.json'), ('roadmap.json', 'roadmap.schema.json'), ('progress.json', 'progress.schema.json'),
                 ('issues.json', 'issues.schema.json')):
        if (d / f).exists():
            out[f] = validate(json.loads((d / f).read_text(encoding='utf-8')), s)
    errs = []
    if (d / 'history.jsonl').exists():
        for i, line in enumerate((d / 'history.jsonl').read_text(encoding='utf-8').splitlines(), 1):
            if line.strip():
                errs += [f'satır {i}: {e}' for e in validate(json.loads(line), 'event.schema.json')]
    out['history.jsonl'] = errs
    return out
