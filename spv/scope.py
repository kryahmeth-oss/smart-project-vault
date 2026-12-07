"""Versioned authorization fingerprints. Snapshot manifests serve a separate purpose."""
import hashlib
import json
import os
from pathlib import Path
from .plans import backup_excluded


PREFIX = 'scope/1.4.3:'


class ScopeChanged(RuntimeError):
    pass


def digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def active_sources(service, pid):
    if backup_excluded(service.db, pid):
        return []
    rows = service.db.sources(pid)
    primary = next((s for s in rows if s['role'] == 'primary'), None)
    active = [primary] if primary and primary['in_backup'] else []
    return active + [s for s in rows if s['in_backup'] and s['role'] in ('data_outside', 'extra')]


def source_path(source):
    return Path(os.path.expandvars(source['path']))


def legacy(service, pid, profile, manual=None):
    sources = sorted((s['path'], s['role'], s['kind']) for s in service.db.sources(pid) if s['in_backup'])
    rule = service.profiles.data if service.has_profile(pid) else None
    return digest({'schema': 'scope/1.4.1', 'profile': profile, 'sources': sources, 'rules': rule,
                   'git': service.db.project(pid).get('include_git'),
                   'manual': service.overrides(pid, profile) if manual is None else manual,
                   'refs': references(service, pid, profile) if rule else {}})


def references(service, pid, profile):
    profiles = service.profiles
    for key in list(profiles._cache):
        if isinstance(key, tuple) and key[0] == 'js':
            profiles._cache.pop(key, None)
    pc = profiles.project(service.inv_name(pid))
    refs = {}
    for rule in pc['profiles'].get(profile, {}).get('rules', []) + pc.get('protect', []):
        if rule.get('source'):
            source = rule['source']
            fs, ds, ok = profiles._json_sources(source, os.path.expandvars(service.primary(pid) or ''))
            if not ok:
                raise ScopeChanged('Profil kaynak listesi okunamadı: ' + source['file'])
            refs[source['file']] = [sorted(fs), sorted(ds)]
    return refs


def current(service, pid, profile, *, bind_reference_membership=True):
    sources = active_sources(service, pid)
    uses_profile = any(s['role'] == 'primary' and source_path(s).is_dir() for s in sources)
    rule, refs = None, {}
    if uses_profile:
        profiles = service.profiles
        if not service.has_profile(pid):
            raise ScopeChanged('Profil kuralı bulunamadı.')
        pc = profiles.project(service.inv_name(pid))
        rule = {'globals': profiles.data['globals'], 'constants': profiles.data['constants'],
                'name': pc['name'], 'scan': pc.get('scan'), 'protect': pc.get('protect', []),
                'profile': pc['profiles'].get(profile)}
        refs = references(service, pid, profile)
        if not bind_reference_membership:
            refs = sorted(refs)
    roots = []
    for s in sources:
        path = source_path(s)
        if not path.is_absolute():
            raise ScopeChanged('Yedekleme kaynağı mutlak yol olmalıdır: ' + s['path'])
        expected = 'file' if path.is_file() else 'dir' if path.is_dir() else None
        declared = 'dir' if s['kind'] == 'top_files' else s['kind']
        if expected != declared or expected is None:
            raise ScopeChanged('Yedekleme kaynağı eksik veya türü değişti: ' + str(path))
        if any(p.is_symlink() or getattr(p.lstat(), 'st_file_attributes', 0) & 0x400 for p in (path, *path.parents)):
            raise ScopeChanged('Yedekleme kaynağı bir bağlantı üzerinden çözümleniyor: ' + str(path))
        resolved = path.resolve(strict=True)
        roots.append((os.path.normcase(str(resolved)), s['role'], expected))
    manual = [{'rel': r['rel'].replace('/', '\\').casefold(), 'folder': r['folder'], 'include': r['include']}
              for r in service.overrides(pid, profile)] if uses_profile else []
    return PREFIX + digest({'project': pid, 'profile': profile, 'sources': sorted(roots), 'rules': rule,
                            'git': service.db.project(pid).get('include_git') or 'auto', 'manual': manual, 'refs': refs})


def migration_proof(service, pid, profile, approved):
    """Only reconstruct an old fingerprint when the current authorization is provably equivalent."""
    sources = service.db.sources(pid)
    active = active_sources(service, pid)
    if len([s for s in sources if s['role'] == 'primary']) > 1:
        return None
    if any(s['role'] == 'primary' and not s['in_backup'] for s in sources):
        return None
    if any(not Path(s['path']).is_absolute() or str(source_path(s)) != str(Path(s['path'])) for s in active):
        return None
    if legacy(service, pid, profile) == approved:
        return 'Eski kapsam özeti birebir eşleşti.'
    manual = service.overrides(pid, profile)
    if profile != 'B' or len(manual) != 1 or not service.has_profile(pid):
        return None
    rule = manual[0]
    spec = service.profiles.project(service.inv_name(pid))['profiles'].get('B', {})
    rel = rule['rel']
    if (rule['folder'] or not rule['include'] or service.profiles.git_re.search(rel)
            or spec != {'mode': 'rules', 'rules': [{'op': '+', 'pattern': '*'}]}):
        return None
    # This exact file is already included by B's only rule, for any contents or size.
    # Dependency exclusions and SQLite sidecar handling apply in both selections.
    if legacy(service, pid, profile, manual=[]) == approved:
        return 'Eski özet eşleşti; B profili tekil manuel dahil kuralından önce de aynı yolu seçiyor: ' + rel
    return None
