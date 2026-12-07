"""Project Radar + akıllı önceliklendirme + Project Insights (yerel, açıklanabilir; yapay zekâ API'si kullanmaz)."""
import json, datetime, os
from pathlib import Path
from . import paths, protocol as P
from .db import now
from .i18n import tr, trf

DEFAULT_WEIGHTS = {'urgency': 3.0, 'importance': 2.5, 'deadline': 3.0, 'verified': 1.0, 'readiness': 1.0, 'remaining': 1.0,
                   'waiting': 1.0, 'critical': 2.0, 'dependency': 1.0, 'quota': 1.5}
CRIT_TR = {'urgency': 'aciliyet', 'importance': tr('önem'), 'deadline': tr('teslim tarihi'), 'verified': tr('doğrulanmış ilerleme'), 'readiness': tr('kullanıma hazırlık'),
           'remaining': tr('kalan süre'), 'waiting': tr('bekleme süresi'), 'critical': tr('kritik sorun'), 'dependency': tr('bağımlılık'), 'quota': 'kota'}
MODES = {'today': tr('Bugünün acil işleri'), 'near_done': tr('Bitmeye yakın projeler'), 'quick': tr('Kısa sürede tamamlanabilecek işler'),
         'long_waiting': tr('Uzun süredir bekleyen projeler'), 'quota': tr('Kota nedeniyle bekleyen projeler'), 'critical': tr('Kritik sorunları olan projeler'),
         'backup': tr('Yedeklenmesi gereken projeler'), 'long_term': tr('Uzun vadeli geliştirmeler')}


def store_for(db, pid):
    p = db.project(pid)
    d = (p or {}).get('protocol_dir') or str(paths.CENTRAL / pid)
    return P.Store(d)


def ensure_store(db, pid):
    s = store_for(db, pid)
    if not s.exists():
        p = db.project(pid)
        s.init(pid, p['name'], agent='spv_app', description=p.get('description'), goals=p.get('goals'), why_started=p.get('why_started'))
        db.x('UPDATE projects SET protocol_dir=? WHERE project_id=?', (str(s.dir), pid))
    return s


def discover_external(db):
    """spv_cli ile oluşturulmuş (merkezi dizinde) ama DB'de olmayan projeleri ekler."""
    added = 0
    ix = paths.CENTRAL / 'index.json'
    try:
        data = json.loads(ix.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 0
    for pid, rec in data.items():
        if not db.project(pid):
            db.x('INSERT INTO projects(project_id,name,status,protocol_dir,created,updated) VALUES(?,?,?,?,?,?)',
                 (pid, rec.get('name', pid), 'active', rec['dirs'][0], now(), now()))
            if rec.get('root'):
                db.x('INSERT OR IGNORE INTO sources(project_id,path,role,label) VALUES(?,?,?,?)', (pid, rec['root'], 'primary', tr('Proje kökü')))
            added += 1
    return added


def sync(db):
    """Protokol günlüklerini DB'ye tekrarsız aktarır; ilerleme değiştiyse geçmişe yazar. Dönüş: yeni olay sayısı."""
    discover_external(db)
    new = 0
    for p in db.q("SELECT project_id, protocol_dir FROM projects"):
        s = store_for(db, p['project_id'])
        if not s.exists():
            continue
        evs = s.events()
        known = {r['dedupe_key'] for r in db.q('SELECT dedupe_key FROM events WHERE project_id=?', (p['project_id'],))}
        rows = [(p['project_id'], e.get('time'), e['type'], e.get('agent'), e.get('session_id'), e.get('task_id'),
                 json.dumps(e.get('data'), ensure_ascii=False), e['event_id'], str(s.dir)) for e in evs if e['event_id'] not in known]
        if rows:
            db.many('INSERT OR IGNORE INTO events(project_id,time,type,agent,session_id,task_id,payload_json,dedupe_key,source) VALUES(?,?,?,?,?,?,?,?,?)', rows)
            new += len(rows)
            st = s.state()
            pr = st['progress']
            last = db.one('SELECT * FROM progress_history WHERE project_id=? ORDER BY id DESC LIMIT 1', (p['project_id'],))
            if pr['known'] and (not last or (last['dev'], last['verified'], last['readiness']) != (pr['dev'], pr['verified'], pr['readiness'])):
                db.x('INSERT INTO progress_history(project_id,time,dev,verified,readiness,total_weight,reason) VALUES(?,?,?,?,?,?,?)',
                     (p['project_id'], now(), pr['dev'], pr['verified'], pr['readiness'], pr['total_weight'], pr['reason']))
            if st['status']:
                db.x('UPDATE projects SET status=? WHERE project_id=?', (st['status'], p['project_id']))
            db.x('UPDATE projects SET last_work=? WHERE project_id=?', (st['last_time'], p['project_id']))
    return new


def project_view(db, pid):
    """Radar kartı için birleşik görünüm."""
    p = db.project(pid)
    s = store_for(db, pid)
    st = s.state() if s.exists() else None
    prog = st['progress'] if st else {'known': False, 'dev': None, 'verified': None, 'readiness': None, 'reason': tr('Görev planı yok — ilerleme bilinmiyor.')}
    inv = json.loads(p['inventory_json']) if p.get('inventory_json') else {}
    lw = db.one("SELECT * FROM versions WHERE project_id=? AND kind='last_working' ORDER BY id DESC LIMIT 1", (pid,))
    lb = db.one('SELECT * FROM backups WHERE project_id=? ORDER BY time DESC LIMIT 1', (pid,))
    if not lb:
        prim = db.one("SELECT path FROM sources WHERE project_id=? AND role='primary'", (pid,))
        if prim:
            lb = db.one('SELECT * FROM backups WHERE lower(source_path)=lower(?) ORDER BY time DESC LIMIT 1', (prim['path'],))
    plan = db.one("SELECT pi.option FROM plan_items pi JOIN plans pl ON pl.id=pi.plan_id WHERE pl.kind='approved' AND pi.project_id=? ORDER BY pl.id DESC LIMIT 1", (pid,))
    rec = db.one("SELECT pi.option FROM plan_items pi JOIN plans pl ON pl.id=pi.plan_id WHERE pl.kind='recommendation' AND pi.project_id=? ORDER BY pl.id DESC LIMIT 1", (pid,))
    manual = (st or {}).get('manual')
    if manual is None and p.get('manual_progress') is not None:
        manual = {'value': p['manual_progress'], 'note': p.get('manual_progress_note')}
    return {'p': p, 'st': st, 'prog': prog, 'revision': (st or {}).get('revision'),
            'continuous': (st or {}).get('project_lifecycle') == 'continuous',
            'inv': inv, 'last_working': lw, 'last_backup': lb,
            'approved_option': plan['option'] if plan else None, 'recommended_option': rec['option'] if rec else None,
            'last_agent': (st or {}).get('last_agent'), 'next_task': ((st or {}).get('next_task') or (P and _next(st))) if st else None,
            'open_issues': [i for i in (st or {}).get('issues', {}).values() if i['status'] == 'open'] if st else [],
            'manual': manual}


def _next(st):
    from .memory import next_open_task
    return next_open_task(st)


def memory_context(db, pid):
    view = project_view(db, pid)
    sources = db.sources(pid)
    root = next((os.path.expandvars(s['path']) for s in sources if s['role'] == 'primary'), None)
    work = view['last_working']
    dev = db.one("SELECT label,path FROM versions WHERE project_id=? AND kind='last_dev' ORDER BY id DESC LIMIT 1", (pid,))
    backup = view['last_backup']
    from .sync import load_remote
    other = max((dict(b, device=d['name']) for d in load_remote()['devices'].values() for b in d.get('backups', [])
                 if b.get('project_id') == pid and b.get('verified')), key=lambda b: str(b.get('time')), default=None)
    if other and (not backup or not backup['verified'] or str(other['time']) > str(backup['time'])):
        backup = other
    return {'root': root, 'protocol_dir': str(store_for(db, pid).dir), 'refs': [s['path'] for s in sources][:6],
            'last_working': f"{work['label']} — {work['path']} ({work['confidence']})" if work else None,
            'last_dev': f"{dev['label']} — {dev['path']}" if dev else None, 'manual': view['manual'],
            'status': view['p']['status'],
            'last_backup': (trf('{} • snapshot {} • {}', backup['time'][:16], backup['snapshot_id'], backup['profile'])
                            + (trf(' • cihaz: {}', backup['device']) if backup.get('device') else '')) if backup and backup['verified'] else None}


def _days_since(iso):
    if not iso:
        return None
    try:
        t = datetime.datetime.fromisoformat(str(iso)[:19])
        return (datetime.datetime.now() - t).days
    except ValueError:
        return None


def priority(db, weights=None, mode=None):
    """Açıklanabilir puan. Bilinmeyen kriter puana katılmaz ve 'bilinmiyor' olarak listelenir."""
    w = dict(DEFAULT_WEIGHTS, **(weights or db.setting('priority_weights', {}) or {}))
    out = []
    for p in db.projects():
        if p['status'] in ('archived', 'done'):
            continue
        v = project_view(db, p['project_id'])
        prog, reasons, unknown, score, wsum = v['prog'], [], [], 0.0, 0.0

        def add(key, val01, why):
            nonlocal score, wsum
            if val01 is None:
                unknown.append(key)
                return
            score += w[key] * val01
            wsum += w[key]
            if why:
                reasons.append(why)
        add('urgency', (p['urgency'] / 5) if p['urgency'] else None, trf('aciliyet {}/5', p['urgency']) if p['urgency'] else '')
        add('importance', (p['importance'] / 5) if p['importance'] else None, trf('önem {}/5', p['importance']) if p['importance'] else '')
        dd = None
        if p['deadline']:
            try:
                dd = (datetime.date.fromisoformat(p['deadline'][:10]) - datetime.date.today()).days
            except ValueError:
                dd = None
        add('deadline', None if dd is None else max(0.0, min(1.0, 1 - dd / 30)), trf('teslime {} gün', dd) if dd is not None else '')
        if prog['known']:
            add('verified', prog['verified'] / 100, trf('doğrulanmış %{}', prog['verified']) if prog['verified'] >= 60 else '')
            add('readiness', prog['readiness'] / 100, '')
        else:
            unknown += ['verified', 'readiness']
        st = v['st'] or {}
        rem = st.get('remaining')
        if rem is None:
            rem = p.get('remaining_hours')
        tasks = [t for t in st.get('tasks', {}).values() if t['status'] != 'cancelled']
        remaining_tasks = sum(t['status'] != 'verified' for t in tasks) if tasks else None
        if rem is not None:
            add('remaining', max(0.0, 1 - float(rem) / 40), trf('kalan ≈{} saat', rem))
        elif remaining_tasks is not None:
            add('remaining', 1 / (1 + remaining_tasks), trf('{} açık görev', remaining_tasks))
        else:
            add('remaining', None, '')
        days = _days_since(p['last_work'])
        add('waiting', None if days is None else min(1.0, days / 60), trf('{} gündür çalışılmadı', days) if days and days >= 14 else '')
        crit = sum(1 for i in v['open_issues'] if i['severity'] == 'critical')
        if crit:
            score -= w['critical'] * 0.5                        # kritik engel "kolay bitirilebilir" sayılmaz
            reasons.append(trf('{} açık kritik sorun → kolay tamamlanabilir sayılmadı', crit))
        quota = p['agent_quota_state']
        if quota == 'blocked':
            score -= w['quota'] * 0.5
            reasons.append(tr('uygulayıcı kotası bekleniyor'))
        norm = (score / wsum * 100) if wsum else None
        if p['pinned_urgent']:
            norm = 1000.0
            reasons.insert(0, tr('KULLANICI SABİT ACİL ÖNCELİK'))
        inv = v['inv']
        expected_backup = any(v[k] in ('A', 'B', 'C') for k in ('recommended_option', 'approved_option'))
        has_backup = bool(v['last_backup'] and v['last_backup'].get('verified'))
        rec = {'project_id': p['project_id'], 'name': p['name'], 'score': None if norm is None else round(norm, 1), 'reasons': reasons,
               'coverage': 100 * wsum / max(0.001, sum(w[k] for k in ('urgency','importance','deadline','verified','readiness','remaining','waiting'))),
               'unknown': [CRIT_TR.get(u, u) for u in unknown], 'status': p['status'], 'prog': prog, 'critical': crit, 'days_idle': days, 'quota': quota,
               'remaining': rem, 'backup_needed': bool(inv) and expected_backup and not has_backup}
        out.append(rec)
    out = [r for r in out if _mode_ok(r, mode)] if mode else out
    out.sort(key=lambda r: (r['score'] is None, -(r['score'] or 0)))
    return out


def _mode_ok(r, mode):
    pr = r['prog']
    if mode == 'today':
        return (r['score'] or 0) >= 60 or tr('KULLANICI SABİT ACİL ÖNCELİK') in r['reasons']
    if mode == 'near_done':
        return pr['known'] and pr['dev'] >= 70 and r['critical'] == 0
    if mode == 'quick':
        return r['remaining'] is not None and float(r['remaining']) <= 4 and r['critical'] == 0
    if mode == 'long_waiting':
        return (r['days_idle'] or 0) >= 30
    if mode == 'quota':
        return r['quota'] == 'blocked' or r['status'] == 'waiting_quota'
    if mode == 'critical':
        return r['critical'] > 0 or r['status'] == 'critical'
    if mode == 'backup':
        return r['backup_needed']
    if mode == 'long_term':
        return pr['known'] and pr['dev'] < 30
    return True


def insights(db, pid):
    p = db.project(pid)
    s = store_for(db, pid)
    st = s.state() if s.exists() else None
    sessions = list((st or {}).get('sessions', {}).values())
    measured = [x['active_seconds'] for x in sessions if x.get('active_seconds') is not None]
    wall = []
    for x in sessions:
        if x.get('started') and x.get('ended'):
            try:
                wall.append((datetime.datetime.fromisoformat(x['ended']) - datetime.datetime.fromisoformat(x['started'])).total_seconds())
            except ValueError:
                pass
    agents = {}
    for x in sessions:
        agents[x['agent']] = agents.get(x['agent'], 0) + 1
    tasks = list((st or {}).get('tasks', {}).values())
    issues = list((st or {}).get('issues', {}).values())
    reopened = sum(1 for e in db.q("SELECT payload_json FROM events WHERE project_id=? AND type='task_status'", (pid,)) if '"reopened"' in (e['payload_json'] or ''))
    created = p.get('created') or (sessions[0]['started'] if sessions else None)
    return {'age_days': _days_since(created), 'last_work': p.get('last_work'), 'sessions': len(sessions),
            'sessions_open': sum(1 for x in sessions if x['status'] == 'open'),
            'active_time_h': round(sum(measured) / 3600, 2) if measured else None,
            'active_time_note': tr('ölçülen aktif süre') if measured else tr('bilinmiyor (uygulayıcılar aktif süre bildirmedi)'),
            'wall_time_h': round(sum(wall) / 3600, 2) if wall else None, 'wall_note': tr('oturum açık kalma süresi — aktif çalışma süresi DEĞİLDİR'),
            'agents': agents, 'tasks_verified': sum(1 for t in tasks if t['status'] == 'verified'), 'tasks_implemented': sum(1 for t in tasks if t['status'] == 'implemented'),
            'tasks_reopened': reopened, 'issues_resolved': sum(1 for i in issues if i['status'] in ('resolved', 'closed')),
            'issues_open': sum(1 for i in issues if i['status'] == 'open'),
            'progress_history': db.q('SELECT time,dev,verified,readiness FROM progress_history WHERE project_id=? ORDER BY time', (pid,)),
            'versions': db.q('SELECT kind,label,recorded FROM versions WHERE project_id=? ORDER BY recorded', (pid,)),
            'backups': db.q('SELECT time,profile,snapshot_id,added_bytes,verified FROM backups WHERE project_id=? ORDER BY time', (pid,)),
            'quota_log': db.setting('quota_log_' + pid, [])}
