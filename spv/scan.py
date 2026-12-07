"""Proje ana klasörünü tarar: her alt klasör bir projedir.

Tarama proje dosyalarını değiştirmez ve proje klasörüne hiçbir şey yazmaz. Kimlik bir kez üretilir; yeniden taramada
aynı klasör aynı projeyle eşleşir, yalnız ölçümler güncellenir.
"""
import datetime, json, os
from pathlib import Path

from . import paths, radar, multidevice, manifest, protocol as P
from .db import now, new_id

SKIP = {'node_modules', 'venv', '__pycache__', '$recycle.bin', 'system volume information'}


def _is_link(path):
    return path.is_symlink() or bool(getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)


def measure(svc, folder, name):
    """Klasörün envanter özeti: boyut, dosya/klasör sayısı, türler, en büyük dosyalar."""
    files, errors, links = manifest.scan(folder)
    exts, dirs = {}, set()
    for f in files:
        e = exts.setdefault(f['ext'] or '(uzantısız)', [0, 0])
        e[0] += f['size']
        e[1] += 1
        parts = f['rel'].split('\\')[:-1]
        dirs.update('\\'.join(parts[:i]) for i in range(1, len(parts) + 1))
    newest = max((f['mtime'] for f in files), default=None)
    profiles = svc.profiles
    return {'name': name, 'scanned': now(), 'total': sum(f['size'] for f in files), 'files': len(files), 'dirs': len(dirs),
            'mtime': datetime.datetime.fromtimestamp(newest).isoformat(timespec='seconds') if newest else None,
            'dep_size': sum(f['size'] for f in files if profiles and profiles.dep_re.search(f['rel'])),
            'git_size': sum(f['size'] for f in files if profiles and profiles.git_re.search(f['rel'])),
            'exts': sorted(([k, v[0], v[1]] for k, v in exts.items()), key=lambda x: -x[1])[:15],
            'top': [{'rel': f['rel'], 'size': f['size']} for f in sorted(files, key=lambda f: -f['size'])[:12]],
            'opts': {}, 'errors': len(errors), 'links': len(links)}


def _unique_name(db, base):
    taken = {p['name'].casefold() for p in db.projects()}
    name, n = base, 2
    while name.casefold() in taken:
        name, n = f'{base} ({n})', n + 1
    return name


def _register(pid, name, store, folder):
    """spv_cli'nin projeyi adıyla bulabilmesi için merkezi dizine yazar (aynı proje ikinci kez açılmasın)."""
    index = paths.CENTRAL / 'index.json'
    with P.file_lock(paths.CENTRAL):
        try:
            data = json.loads(index.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = {}
        data[pid] = {'name': name, 'dirs': [str(store.dir)], 'root': str(folder)}
        P.atomic_json(index, data)


def scan_root(svc, root, remember=True):
    """Dönüş: {'created', 'updated', 'skipped': [açıklama]}."""
    root = Path(root).resolve(strict=True)
    if not root.is_dir() or root.parent == root:
        raise ValueError('Sürücü kökü olmayan bir proje ana klasörü seçin.')
    app, state = paths.APP_DIR.resolve(), paths.STATE.resolve()
    result = {'created': 0, 'updated': 0, 'skipped': []}
    for child in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
        try:
            if not child.is_dir() or child.name.startswith('.') or child.name.casefold() in SKIP:
                continue
            if _is_link(child):
                result['skipped'].append(f'{child.name}: bağlantı/junction')
                continue
            if child.resolve() in (app, state):
                continue
            row = svc.db.one("SELECT project_id FROM sources WHERE role='primary' AND lower(path)=lower(?)", (str(child),))
            if row:
                pid = row['project_id']
                inv = measure(svc, child, svc.inv_name(pid))
                svc.db.x('UPDATE projects SET inventory_json=? WHERE project_id=?', (json.dumps(inv, ensure_ascii=False), pid))
                result['updated'] += 1
                continue
            pid, name = new_id('prj'), _unique_name(svc.db, child.name)
            inv = measure(svc, child, name)
            svc.db.x('INSERT INTO projects(project_id,name,status,inventory_json,created,updated,last_work) VALUES(?,?,?,?,?,?,?)',
                     (pid, name, '', json.dumps(inv, ensure_ascii=False), now(), now(), inv['mtime']))
            multidevice.assign_folder(svc, pid, child)
            _register(pid, name, radar.ensure_store(svc.db, pid), child)
            result['created'] += 1
        except (OSError, ValueError) as e:
            result['skipped'].append(f'{child.name}: {e}')
    if remember:
        svc.db.set_setting('project_root', str(root))
    total = sum(json.loads(p['inventory_json']).get('total') or 0 for p in svc.db.projects() if p.get('inventory_json'))
    svc.db.x('INSERT OR REPLACE INTO baseline VALUES(?,?,?)', ('total_bytes', json.dumps(total), now()))
    radar.sync(svc.db)
    svc.db.record('Proje taraması', 'Başarılı', f"{result['created']} yeni, {result['updated']} güncellendi, {len(result['skipped'])} atlandı")
    return result
