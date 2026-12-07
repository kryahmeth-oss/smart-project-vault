"""Cihaz kurulumu, yerel proje klasörü ataması ve diğer cihazın yedeğini geri yükleme."""
import json, re, shutil
from pathlib import Path

from . import paths, protocol as P, winlock, device
from .db import now

SECRET_PATTERNS = ('.env', '*\\.env', '*.env.*', '*.pem', '*.key', '*.pfx', '*.p12', '*id_rsa', '*id_ed25519', '*credentials.json',
                   '*secrets.json', '*settings.dpapi')


def connect_archive(svc, endpoint, bucket, access, secret, password, create=False):
    """Arşive bağlanır, doğrular ve DPAPI ile saklar. create=True yalnız kullanıcı "yeni arşiv" seçtiğinde şifreli depo
    oluşturur; kovada depo zaten varsa restic reddeder ve hiçbir şeyin üzerine yazılmaz."""
    from vault_core import Credentials
    creds = Credentials(endpoint.strip().rstrip('/'), bucket.strip(), access.strip(), secret.strip(), password)
    creds.validate()
    engine = svc.engine(creds.env())
    if create:
        engine.init()
    count = len(engine.snapshots())
    svc.store.save(creds)
    return count


def prepare_device(svc, name, joining=False):
    """Cihaz adını kaydeder. Mevcut arşive katılan yeni cihazda diğer kova boyutları eşitlenene kadar bilinmiyor sayılır."""
    from .sync import UNKNOWN_BUCKETS
    name = name.strip()
    if not name or len(name) > 60:
        raise ValueError('Cihaz adı 1-60 karakter olmalı.')
    svc.db.set_setting('device', name)
    if joining and svc.db.setting('other_buckets') is None and not svc.db.one('SELECT 1 FROM backups'):
        svc.db.set_setting('other_buckets', UNKNOWN_BUCKETS)
    return device.ensure_id()


def assign_folder(svc, pid, folder):
    """Projenin BU cihazdaki klasörünü kaydeder. Proje kimliği değişmez; diğer cihazın yolu etkilenmez."""
    from .service import load_profiles, local_profiles_file
    project = svc.db.project(pid)
    if not project:
        raise KeyError(pid)
    folder = Path(folder).resolve(strict=True)
    if not folder.is_dir() or folder.parent == folder:
        raise ValueError('Sürücü kökü olmayan bir proje klasörü seçin.')
    primary = svc.db.one("SELECT id FROM sources WHERE project_id=? AND role='primary' ORDER BY id LIMIT 1", (pid,))
    if primary:
        svc.db.x("UPDATE sources SET path=?, kind='dir', in_backup=1 WHERE id=?", (str(folder), primary['id']))
    else:
        svc.db.x("INSERT INTO sources(project_id,path,role,label,kind,in_backup) VALUES(?,?,'primary','Proje kökü','dir',1)", (pid, str(folder)))
    svc.profiles = load_profiles()
    if not svc.has_profile(pid):
        try:
            extra = json.loads(local_profiles_file().read_text(encoding='utf-8'))
        except (OSError, ValueError):
            extra = {}
        rules = [{'op': '+', 'pattern': '*'}] + [{'op': '-', 'pattern': p} for p in SECRET_PATTERNS]
        name = svc.inv_name(pid)
        extra[name] = {'name': name, 'project_id': pid, 'profiles': {
            'A': {'mode': 'rules', 'rules': rules}, 'B': {'mode': 'rules', 'rules': rules}, 'C': {'mode': 'rules', 'rules': rules}}}
        P.atomic_json(local_profiles_file(), extra)
        for label, spec in extra[name]['profiles'].items():
            svc.db.x('INSERT OR IGNORE INTO profiles VALUES(?,?,?,?,?,?)',
                     (pid, label, json.dumps(spec, ensure_ascii=False), 1, 'genel', now()))
        svc.profiles = load_profiles()
    return str(folder)


def approve_quick_backup(svc, pid, option='B'):
    """Kullanıcının arayüzde onayladığı kapsam; ARYA/Telegram 'yedekle' komutu yalnız bununla çalışır."""
    if option not in ('A', 'B', 'C'):
        raise ValueError('A/B/C profili seçin.')
    svc.db.set_setting(f'quick_backup:{pid}', {'option': option, 'manifest_hash': svc.scope_hash(pid, option), 'approved': now()})


def archive_backups(svc, settings=None):
    """Arşivdeki proje yedekleri, cihaz ve proje bazında; parçalı yedekler tek kayıtta toplanır."""
    names = {p['project_id']: p['name'] for p in svc.db.projects()}
    snaps = [s for s in svc.engine(settings).snapshots() if 'spv14' in (s.get('tags') or [])]
    groups, open_parts = [], {}
    for s in sorted(snaps, key=lambda s: s.get('time', '')):
        tags = s.get('tags') or []
        value = lambda prefix: next((t[len(prefix):] for t in tags if t.startswith(prefix)), None)
        pid, part, day, host = value('project:'), value('part:'), value('scheduled:'), s.get('hostname') or '?'
        m = re.fullmatch(r'(\d+)/(\d+)', part or '')
        index, total = (int(m[1]), int(m[2])) if m else (1, 1)
        key = (host, pid, day, total)
        group = open_parts.get(key) if m and total > 1 else None
        if group is None or index in group['parts']:
            group = {'host': host, 'device_id': value('device:'), 'project_id': pid, 'project': names.get(pid, pid or 'Bilinmiyor'),
                     'profile': value('profile:'), 'time': s.get('time', ''), 'total': total, 'parts': {}}
            groups.append(group)
            open_parts[key] = group
        group['parts'][index] = s['id']
        group['time'] = s.get('time', group['time'])
    for g in groups:
        g['complete'] = len(g['parts']) == g['total']
    return sorted(groups, key=lambda g: g['time'], reverse=True)


def restore_authorized(db):
    return set(db.setting('restore_authorized', []) or [])


def authorize_restore(db, pid, allowed=True):
    current = restore_authorized(db)
    current.add(pid) if allowed else current.discard(pid)
    db.set_setting('restore_authorized', sorted(current))


def restore_group(svc, group, target, settings=None):
    """Seçilen yedeğin tüm parçalarını BOŞ bir klasöre geri yükler (restic --verify). Mevcut dosyanın üzerine yazılmaz."""
    pid = group.get('project_id')
    if not pid or pid not in restore_authorized(svc.db):
        raise PermissionError('Bu proje bu cihazda geri yükleme için yetkilendirilmedi.')
    if not group['complete']:
        raise RuntimeError(f"Yedek eksik: {len(group['parts'])}/{group['total']} parça arşivde bulundu; geri yükleme başlatılmadı.")
    ids = [group['parts'][i] for i in sorted(group['parts'])]
    if not all(re.fullmatch(r'[a-f0-9]{8,64}', i) for i in ids):
        raise ValueError('Snapshot kimliği geçersiz.')
    target = Path(target).resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError('Geri yükleme hedefi boş bir klasör olmalıdır.')
    free = shutil.disk_usage(target if target.exists() else target.parent).free
    if free < 200_000_000:
        raise RuntimeError('Hedef diskte yeterli boş alan yok.')
    with winlock.exclusive_backup():
        eng = svc.engine(settings)
        eng.restore(ids[0], target)                     # boş hedef denetimi burada
        for sid in ids[1:]:                             # aynı yedeğin ayrık dosya parçaları
            eng.run(['restore', sid, '--target', str(target), '--overwrite', 'never', '--verify'], timeout=3600)
    svc.db.record('Geri yükleme (cihazlar arası)', 'Başarılı',
                  json.dumps({'project': group['project'], 'device': group['host'], 'parts': len(ids), 'target': str(target)}, ensure_ascii=False))
    return {'parts': len(ids), 'target': str(target)}
