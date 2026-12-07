"""Cihazlar arası proje hafızası eşitlemesi (şifreli Restic arşivi üzerinden).

Her cihaz kendi olay günlüklerini ve özet bilgilerini tek bir JSON paketi olarak `spv-sync` etiketiyle arşive yazar.
Diğer cihaz en son paketi `restic dump` ile okur ve olayları event_id'ye göre birleştirir. SQLite dosyası taşınmaz,
proje dosyaları indirilmez, hiçbir snapshot silinmez. Aynı hedefe yapılan eşzamanlı değişiklikler iki olay olarak
korunur ve çelişki listesine yazılır.
"""
import contextlib, datetime, hashlib, json, re, shutil, tempfile
from pathlib import Path

from . import paths, protocol as P, radar, capacity, device
from .db import now

SCHEMA = 'spv.sync/1'
TAG = 'spv-sync'
FOLDER = 'spv-sync'
HEARTBEAT_HOURS = 6
PID_RE = re.compile(r'[A-Za-z0-9_-]{3,64}\Z')
EID_RE = re.compile(r'ev-[0-9a-f]{20}\Z')
DEV_RE = re.compile(r'dev-[0-9a-f]{12}\Z')
META = ('name', 'kind', 'group_name', 'status', 'importance', 'urgency', 'deadline', 'pinned_urgent', 'description', 'goals',
        'why_started', 'manual_progress', 'manual_progress_note', 'remaining_hours')
UNKNOWN_BUCKETS = [{'name': 'Diğer kovalar (henüz eşitlenmedi)', 'bytes': None, 'source': 'bilinmiyor', 'same_account': True}]


def sync_dir():
    return paths.STATE / 'sync'


def _read(name, default):
    try:
        return json.loads((sync_dir() / name).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def load_state():
    return _read('state.json', {})


def load_remote():
    return _read('remote.json', {'devices': {}})


def excluded(db):
    return set(db.setting('sync_excluded', []) or [])


def _scheduled(db):
    r = db.one("SELECT time,result,detail FROM history WHERE name LIKE 'Otomatik yedekleme%' ORDER BY time DESC LIMIT 1")
    return {'time': r['time'], 'result': r['result'], 'detail': P.redact((r['detail'] or '').split(' | ')[0])[:200]} if r else None


def device_status(db):
    """Bu cihazın uzaktan görülecek durumu (açık oturumlar, son otomatik yedek, kapasite, Ajan Merkezi)."""
    from . import ajanmerkezi
    sessions = []
    for p in db.projects():
        s = radar.store_for(db, p['project_id'])
        if not s.exists():
            continue
        st = s.state()
        for x in st['sessions'].values():
            if x['status'] == 'open':
                sessions.append({'project_id': p['project_id'], 'project': p['name'], 'agent': x['agent'], 'started': x['started'],
                                 'goal': P.redact(x.get('summary') or '')[:200], 'next_task': P.redact(st.get('next_task') or '')[:200]})
    acc = capacity.account(db)
    return {'device_id': device.ensure_id(), 'name': device.name(db), 'open_sessions': sessions, 'last_scheduled': _scheduled(db),
            'capacity': {k: acc.get(k) for k in ('bucket', 'account_total', 'bucket_measured')}, 'agent_center': ajanmerkezi.summary()}


def build_bundle(db):
    me = device.ensure_id()
    skip, projects, local_paths = excluded(db), {}, {}
    for p in db.projects():
        pid = p['project_id']
        if pid in skip or not PID_RE.match(pid):
            continue
        store = radar.store_for(db, pid)
        pj = (store.read_json('project.json') or {}) if store.exists() else {}
        pj.pop('root', None)
        events = [dict(e, origin=e.get('origin') or me) for e in store.events()] if store.exists() else []
        versions = db.q('SELECT kind,label,confidence,run_verified,recorded FROM versions WHERE project_id=? ORDER BY id', (pid,))
        projects[pid] = {'meta': {k: p.get(k) for k in META}, 'updated': p.get('updated'), 'project_json': pj, 'events': events, 'versions': versions}
        primary = next((s['path'] for s in db.sources(pid) if s['role'] == 'primary'), None)
        if primary:
            local_paths[pid] = primary
    backups = [b for b in db.q('SELECT project_id,profile,snapshot_id,time,files,bytes,added_bytes,verified FROM backups ORDER BY time DESC LIMIT 3000')
               if b['project_id'] not in skip]
    others = capacity.account(db)['others']
    return {'schema': SCHEMA, 'device_id': me, 'device_name': device.name(db), 'created': P.now(), 'status': device_status(db),
            'projects': projects, 'paths': local_paths, 'backups': backups,
            'other_buckets': others if others != UNKNOWN_BUCKETS else None}


def bundle_hash(bundle):
    core = {k: v for k, v in bundle.items() if k != 'created'}
    return hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()


def _valid_event(ev, pid):
    return (isinstance(ev, dict) and ev.get('type') in P.EVENT_TYPES and ev.get('project_id') == pid
            and isinstance(ev.get('event_id'), str) and EID_RE.match(ev['event_id']) is not None
            and isinstance(ev.get('time'), str) and isinstance(ev.get('data'), dict))


def _keys(ev):
    d, out = ev.get('data') or {}, []
    if ev['type'] in ('task_status', 'task_update'):
        tid = ev.get('task_id') or d.get('task_id')
        out.append((f'görev {tid}', d.get('status') or json.dumps(d, sort_keys=True, ensure_ascii=False)))
    elif ev['type'] == 'status_change':
        out.append(('proje durumu', d.get('status')))
    elif ev['type'] == 'issue_update':
        out.append((f"sorun {d.get('issue_id')}", d.get('status')))
    if d.get('next_task'):
        out.append(('sıradaki görev', d['next_task']))
    if d.get('manual_progress') is not None:
        out.append(('manuel ilerleme', d['manual_progress']))
    return out


def find_conflicts(local, remote, me):
    """Son ortak olaydan sonra iki tarafta da değişen ve değeri farklı olan hedefler."""
    local_ids, remote_ids = {e['event_id'] for e in local}, {e['event_id'] for e in remote}
    common = [e for e in local if e['event_id'] in remote_ids]
    if not common:
        return []
    key = P.order_key(me)
    cut = max(key(e)[0] for e in common)

    def latest(events, other_ids):
        out = {}
        for ev in sorted(events, key=key):
            if ev['event_id'] not in other_ids and key(ev)[0] >= cut:
                for k, v in _keys(ev):
                    out[k] = (v, ev)
        return out
    mine, theirs = latest(local, remote_ids), latest(remote, local_ids)
    result = []
    for k in mine.keys() & theirs.keys():
        (a, ea), (b, eb) = mine[k], theirs[k]
        if a != b:
            winner = max((ea, eb), key=key)
            result.append({'target': k, 'local': P.redact(str(a))[:200], 'remote': P.redact(str(b))[:200],
                           'applied': 'bu cihaz' if winner is ea else 'diğer cihaz', 'local_time': ea['time'], 'remote_time': eb['time']})
    return result


def merge(db, bundle):
    """Gelen paketi yerel kayıtlara ekler. Dönüş: {'events', 'projects_new', 'conflicts', 'invalid'}."""
    if not isinstance(bundle, dict) or bundle.get('schema') != SCHEMA or not DEV_RE.match(str(bundle.get('device_id'))):
        raise ValueError('Eşitleme paketi tanınmadı (sürüm veya cihaz kimliği).')
    me, dev, dname = device.ensure_id(), bundle['device_id'], str(bundle.get('device_name') or bundle['device_id'])[:80]
    report = {'events': 0, 'projects_new': 0, 'conflicts': [], 'invalid': 0}
    skip = excluded(db)
    for pid, rec in (bundle.get('projects') or {}).items():
        if not PID_RE.match(str(pid)) or not isinstance(rec, dict) or pid in skip:
            report['invalid'] += 0 if pid in skip else 1
            continue
        meta = {k: v for k, v in (rec.get('meta') or {}).items() if k in META and isinstance(v, (str, int, float, type(None)))}
        row = db.project(pid)
        if not row:
            if not meta.get('name'):
                report['invalid'] += 1
                continue
            cols = ['project_id', 'protocol_dir', 'created', 'updated', *meta]
            vals = [pid, str(paths.CENTRAL / pid), now(), rec.get('updated') or now(), *meta.values()]
            db.x(f"INSERT INTO projects({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
            row = db.project(pid)
            report['projects_new'] += 1
        else:
            newer = str(rec.get('updated') or '') > str(row.get('updated') or '')
            for k, v in meta.items():
                mine = row.get(k)
                if v in (None, '') or mine == v or k == 'status':       # durum olay günlüğünden türetilir
                    continue
                if mine in (None, ''):
                    db.x(f'UPDATE projects SET {k}=? WHERE project_id=?', (v, pid))
                    continue
                if newer:
                    db.x(f'UPDATE projects SET {k}=? WHERE project_id=?', (v, pid))
                report['conflicts'].append({'project_id': pid, 'project': row['name'], 'target': f'proje alanı {k}',
                                            'local': P.redact(str(mine))[:200], 'remote': P.redact(str(v))[:200],
                                            'applied': 'diğer cihaz' if newer else 'bu cihaz'})
        store = radar.store_for(db, pid)
        pj = {k: v for k, v in (rec.get('project_json') or {}).items() if k != 'root'}
        events = rec.get('events') or []
        good = [e for e in events if _valid_event(e, pid)]
        report['invalid'] += len(events) - len(good)
        if not good and not pj:
            continue
        current = store.read_json('project.json')
        if current is None:
            store.dir.mkdir(parents=True, exist_ok=True)
            P.atomic_json(store.p('project.json'), {**pj, 'schema': 'spv.project/' + P.PROTOCOL_VERSION, 'project_id': pid,
                                                    'name': pj.get('name') or row['name']})
        else:
            filled = {k: v for k, v in pj.items() if v not in (None, '') and current.get(k) in (None, '')}
            if filled:
                P.atomic_json(store.p('project.json'), {**current, **filled})
        for c in find_conflicts(store.events(), good, me):
            report['conflicts'].append({'project_id': pid, 'project': row['name'], **c})
        report['events'] += len(store.merge(good))
        for v in rec.get('versions') or []:
            if not isinstance(v, dict) or not v.get('kind') or not v.get('label'):
                continue
            have = db.one('SELECT recorded FROM versions WHERE project_id=? AND kind=? ORDER BY recorded DESC LIMIT 1', (pid, v['kind']))
            if not have or str(v.get('recorded') or '') > str(have['recorded'] or ''):
                db.x('INSERT INTO versions(project_id,kind,label,path,note,confidence,run_verified,recorded,source) VALUES(?,?,?,?,?,?,?,?,?)',
                     (pid, v['kind'], v['label'], '', f'{dname} cihazından', v.get('confidence'), v.get('run_verified') or 0, v.get('recorded'), 'sync:' + dev))
    others = bundle.get('other_buckets')
    if isinstance(others, list) and db.setting('other_buckets') == UNKNOWN_BUCKETS:
        db.set_setting('other_buckets', others)
    remote = load_remote()
    remote['devices'][dev] = {'name': dname, 'last_seen': bundle.get('created'), 'status': bundle.get('status') or {},
                              'backups': [b for b in bundle.get('backups') or [] if isinstance(b, dict)], 'paths': bundle.get('paths') or {}}
    sync_dir().mkdir(parents=True, exist_ok=True)
    P.atomic_json(sync_dir() / 'remote.json', remote)
    radar.sync(db)
    return report


def _snapshots(eng):
    return json.loads(eng.run(['--json', 'snapshots', '--tag', TAG]) or '[]') or []


def pull(db, eng, state):
    me = device.ensure_id()
    latest = {}
    for s in _snapshots(eng):
        dev = next((t[7:] for t in s.get('tags') or [] if t.startswith('device:')), None)
        if dev and dev != me and DEV_RE.match(dev) and s.get('time', '') >= latest.get(dev, {}).get('time', ''):
            latest[dev] = s
    total = {'events': 0, 'projects_new': 0, 'conflicts': [], 'invalid': 0, 'devices': len(latest)}
    peers = state.setdefault('peers', {})
    for dev, snap in latest.items():
        if peers.get(dev) == snap['id']:
            continue
        bundle = json.loads(eng.run(['dump', snap['id'], f'/{FOLDER}/state.json']))
        if bundle.get('device_id') != dev:
            raise ValueError('Eşitleme paketinin cihaz kimliği snapshot etiketiyle uyuşmuyor.')
        r = merge(db, bundle)
        peers[dev] = snap['id']
        for k in ('events', 'projects_new', 'invalid'):
            total[k] += r[k]
        total['conflicts'] += r['conflicts']
    return total


def push(db, eng, state, gate=None):
    me = device.ensure_id()
    bundle = build_bundle(db)
    digest = bundle_hash(bundle)
    own = sorted(e['event_id'] for r in bundle['projects'].values() for e in r['events'] if e.get('origin') == me)
    outgoing = len(set(own) - set(state.get('pushed_ids') or []))
    last = state.get('last_push')
    fresh = last and (datetime.datetime.now() - datetime.datetime.fromisoformat(last)).total_seconds() < HEARTBEAT_HOURS * 3600
    if digest == state.get('pushed_hash') and fresh:
        return {'snapshot': None, 'outgoing': 0}
    paths.ensure()
    tmp = Path(tempfile.mkdtemp(prefix='sync-', dir=paths.STAGING))
    try:
        (tmp / FOLDER).mkdir()
        payload = json.dumps(bundle, ensure_ascii=False, default=str)
        (tmp / FOLDER / 'state.json').write_text(payload, encoding='utf-8')
        if gate:
            gate(len(payload.encode('utf-8')))
        out = eng.run(['--json', 'backup', '--tag', TAG, '--tag', f'device:{me}', '--host', device.name(db), '--', FOLDER], cwd=str(tmp))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    snapshot = None
    for line in out.splitlines():
        with contextlib.suppress(ValueError):
            o = json.loads(line)
            if o.get('message_type') == 'summary':
                snapshot = o.get('snapshot_id')
    if not snapshot:
        raise RuntimeError('Eşitleme paketi gönderildi ancak snapshot kimliği alınamadı.')
    state.update(pushed_hash=digest, pushed_ids=own, last_push=now())
    return {'snapshot': snapshot, 'outgoing': outgoing}


def sync_now(svc, settings=None):
    """Önce gelenleri al, sonra giden paketi yaz. settings verilirse (yerel deneme deposu) R2 kapasite ölçümü yapılmaz."""
    sync_dir().mkdir(parents=True, exist_ok=True)
    with P.file_lock(sync_dir(), timeout=2):
        state = load_state()
        try:
            eng = svc.engine(settings)

            def gate(size):
                from .service import CapacityBlocked
                svc.measure()
                verdict, why = capacity.preflight(capacity.account(svc.db), size * 115 // 100 + 1_000_000)
                if verdict == 'block':
                    raise CapacityBlocked(why)
            incoming = pull(svc.db, eng, state)
            outgoing = push(svc.db, eng, state, None if settings else gate)
        except Exception as e:
            state.update(result='error', error=P.redact(str(e))[:600], attempted=now())
            P.atomic_json(sync_dir() / 'state.json', state)
            svc.db.record('Hafıza eşitleme', 'Hata', state['error'])
            raise
        seen = {(c.get('project_id'), c.get('target'), c.get('local'), c.get('remote')) for c in state.get('conflicts') or []}
        added = [dict(c, found=now()) for c in incoming['conflicts']
                 if (c.get('project_id'), c.get('target'), c.get('local'), c.get('remote')) not in seen]
        summary = {'incoming': incoming['events'], 'projects_new': incoming['projects_new'], 'outgoing': outgoing['outgoing'],
                   'conflicts': len(added), 'invalid': incoming['invalid'], 'devices': incoming['devices'], 'snapshot': outgoing['snapshot']}
        state.update(result='ok', error=None, attempted=now(), last_sync=now(), last=summary,
                     conflicts=((state.get('conflicts') or []) + added)[-200:])
        P.atomic_json(sync_dir() / 'state.json', state)
        svc.db.record('Hafıza eşitleme', 'Başarılı', json.dumps(summary, ensure_ascii=False))
        return summary


def all_backups(db):
    """Bu cihaz + eşitlenen cihazların yedek kayıtları (yeniden eskiye)."""
    me = device.name(db)
    rows = [dict(b, device=me, local=True) for b in db.q('SELECT project_id,profile,snapshot_id,time,files,bytes,verified FROM backups')]
    for dev in load_remote()['devices'].values():
        rows += [dict(b, device=dev['name'], local=False) for b in dev.get('backups', [])]
    return sorted(rows, key=lambda b: str(b.get('time') or ''), reverse=True)
