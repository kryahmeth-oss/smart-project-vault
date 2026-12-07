"""Tamamen kurgusal örnek projeler. examples/ klasörü uygulamanın veri klasörüne kopyalanır; hiçbiri gerçek değildir."""
import datetime, shutil

from . import paths, radar, scan
from .i18n import tr

SAMPLES = {
    'tarif-defteri': {'importance': 4, 'urgency': 3, 'days': 14, 'description': tr('Kurgusal örnek: ev tarifleri için küçük bir uygulama.'),
                      'tasks': [('T1', tr('Tarif ekleme ekranı'), 2, 'implemented'), ('T2', tr('Malzemeye göre arama'), 2, 'in_progress'),
                                ('T3', tr('Yazdırma görünümü'), 1, 'planned')]},
    'bahce-planlayici': {'importance': 3, 'urgency': 2, 'days': 45, 'description': tr('Kurgusal örnek: bahçe ekim takvimi.'),
                         'tasks': [('T1', tr('Ekim takvimi tablosu'), 1, 'implemented'), ('T2', tr('Sulama hatırlatıcısı'), 1, 'planned')]},
    'yuruyus-gunlugu': {'importance': 2, 'urgency': 1, 'days': None, 'description': tr('Kurgusal örnek: yürüyüş rotası günlüğü.'), 'tasks': []},
}


def load(svc):
    """Örnekleri ekler; yeniden çalıştırmak yinelenen proje veya görev oluşturmaz. Dönüş: yeni proje sayısı."""
    target = paths.ensure() / 'ornek_projeler'
    if not target.exists():
        shutil.copytree(paths.APP_DIR / 'examples', target)
    created = scan.scan_root(svc, target, remember=False)['created']
    for folder, spec in SAMPLES.items():
        row = svc.db.one("SELECT project_id FROM sources WHERE role='primary' AND lower(path)=lower(?)", (str((target / folder).resolve()),))
        if not row:
            continue
        pid = row['project_id']
        store = radar.ensure_store(svc.db, pid)
        if store.state()['tasks'] or svc.db.project(pid)['description']:
            continue
        deadline = (datetime.date.today() + datetime.timedelta(days=spec['days'])).isoformat() if spec['days'] else None
        svc.db.x('UPDATE projects SET importance=?, urgency=?, deadline=?, description=?, status=? WHERE project_id=?',
                 (spec['importance'], spec['urgency'], deadline, spec['description'], 'active', pid))
        store.append({'type': 'status_change', 'agent': 'user', 'data': {'status': 'active'}})
        for task_id, title, weight, status in spec['tasks']:
            store.append({'type': 'task_add', 'agent': 'user', 'task_id': task_id,
                          'data': {'task_id': task_id, 'title': title, 'weight': weight, 'acceptance': tr('Örnek kabul koşulu'), 'gate': False}})
            if status != 'planned':
                store.append({'type': 'task_status', 'agent': 'user', 'task_id': task_id, 'data': {'status': status}})
    radar.sync(svc.db)
    return created
