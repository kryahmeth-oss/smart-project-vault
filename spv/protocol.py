"""SPV Project Protocol V1.0 — dosya tabanlı ortak proje kaydı.

Gerçeğin kaynağı yalnız-ekleme history.jsonl dosyasıdır. roadmap.json, progress.json, issues.json ve
handover.md bu günlükten türetilen anlık görünümlerdir (kilit altında atomik yazılır).
Uygulayıcının kendi 'verified' beyanı bağımsız doğrulama sayılmaz (bkz. fold()).
"""
import os, json, time, hashlib, datetime, tempfile, contextlib, re
from pathlib import Path
from . import device
from .i18n import tr, trf

PROTOCOL_VERSION = '1.0'
DIRNAME = '.project_vault'
TASK_STATES = ('planned', 'in_progress', 'implemented', 'verified', 'blocked', 'failed', 'reopened', 'cancelled')
PROJECT_STATES = ('planning', 'active', 'to_continue', 'waiting_quota', 'waiting_approval', 'testing', 'critical', 'on_hold', 'done', 'archived')
PROJECT_STATE_TR = {'planning': tr('Planlama'), 'active': tr('Aktif geliştirme'), 'to_continue': tr('Devam edilecek'), 'waiting_quota': tr('Kota bekliyor'),
                    'waiting_approval': tr('Onay bekliyor'), 'testing': tr('Test aşamasında'), 'critical': tr('Kritik sorun var'), 'on_hold': tr('Beklemeye alındı'),
                    'done': tr('Tamamlandı'), 'archived': tr('Arşivlendi')}
TASK_STATE_TR = {'planned': tr('Planlandı'), 'in_progress': tr('Sürüyor'), 'implemented': tr('Uygulandı (doğrulanmadı)'), 'verified': tr('Doğrulandı'),
                 'blocked': tr('Engellendi'), 'failed': tr('Başarısız'), 'reopened': tr('Yeniden açıldı'), 'cancelled': tr('İptal')}
EVENT_TYPES = ('project_init', 'session_start', 'checkpoint', 'session_end', 'task_add', 'task_update', 'task_status', 'test_result',
               'user_verification', 'issue_open', 'issue_update', 'decision', 'failed_attempt', 'files_changed', 'note',
               'version_mark', 'scope_change', 'status_change')
INDEPENDENT_SOURCES = ('spv_runner', 'user', 'acceptance_check')
SEVERITIES = ('critical', 'high', 'medium', 'low')


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix='.spv-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        for i in range(20):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:      # başka okuyucu dosyayı kısa süre tutuyorsa
                time.sleep(0.05 * (i + 1))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_json(path, obj):
    atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


@contextlib.contextmanager
def file_lock(directory, timeout=30):
    """Süreçler arası özel kilit (Windows: msvcrt, diğer: fcntl)."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    lp = directory / '.lock'
    f = open(lp, 'a+b')
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError(trf('Kayıt kilidi alınamadı: {}', lp))
                time.sleep(0.05)
        yield
    finally:
        try:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        f.close()


def event_id(ev):
    """İçerikten belirlenimci kimlik → aynı kayıt iki kez yazılırsa ayıklanır."""
    core = {k: ev.get(k) for k in ('project_id', 'type', 'agent', 'session_id', 'task_id', 'data', 'time')}
    return 'ev-' + hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


class Store:
    """Tek bir projenin protokol klasörü (.project_vault veya merkezi kayıt)."""

    def __init__(self, directory):
        self.dir = Path(directory)

    def p(self, name):
        return self.dir / name

    def exists(self):
        return self.p('project.json').is_file()

    def read_json(self, name, default=None):
        try:
            return json.loads(self.p(name).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return default

    def events(self):
        out, seen = [], set()
        hp = self.p('history.jsonl')
        if not hp.is_file():
            return out
        with open(hp, 'rb') as f:
            for n, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except (ValueError, UnicodeDecodeError):
                    continue            # yarım yazılmış satır (ör. elektrik kesintisi) atlanır
                eid = ev.get('event_id') or event_id(ev)
                if eid in seen:
                    continue
                seen.add(eid)
                ev['event_id'] = eid
                out.append(ev)
        return out

    def init(self, project_id, name, agent='user', **info):
        with file_lock(self.dir):
            proj = self.read_json('project.json') or {}
            proj.update({'schema': 'spv.project/' + PROTOCOL_VERSION, 'project_id': project_id, 'name': name,
                         'updated': now(), 'source_agent': agent})
            proj.setdefault('created', now())
            for k, v in info.items():
                if v is not None:
                    proj[k] = v
            atomic_json(self.p('project.json'), proj)
        self.append({'type': 'project_init', 'agent': agent, 'data': {'name': name}}, project_id)
        return proj

    def append(self, ev, project_id=None):
        """Olayı ekler (kilit + tekrar ayıklama) ve görünümleri yeniden üretir."""
        proj = self.read_json('project.json') or {}
        ev = dict(ev)
        ev.setdefault('schema', 'spv.event/' + PROTOCOL_VERSION)
        ev.setdefault('project_id', project_id or proj.get('project_id'))
        ev.setdefault('time', now())
        ev.setdefault('agent', 'unknown')
        ev.setdefault('data', {})
        if ev['type'] not in EVENT_TYPES:
            raise ValueError(tr('Bilinmeyen olay türü: ') + ev['type'])
        ev['event_id'] = ev.get('event_id') or event_id(ev)
        origin = device.current_id()      # isteğe bağlı alan: kimliğe dahil değil, cihazlar arası sıralama için
        if origin:
            ev.setdefault('origin', origin)
        with file_lock(self.dir):
            existing = {e['event_id'] for e in self.events()}
            if ev['event_id'] not in existing:
                with open(self.p('history.jsonl'), 'a+b') as f:
                    if f.tell():
                        f.seek(-1, os.SEEK_END)
                        if f.read(1) != b'\n':
                            f.write(b'\n')
                    f.write((json.dumps(ev, ensure_ascii=False) + '\n').encode('utf-8'))
                    f.flush()
                    os.fsync(f.fileno())
            self._materialize()
        return ev

    def merge(self, events):
        """Başka cihazdan gelen olayları event_id ile tekilleştirip ekler. Mevcut satırlar değiştirilmez."""
        with file_lock(self.dir):
            seen = {e['event_id'] for e in self.events()}
            fresh = []
            for ev in events:
                if ev['event_id'] not in seen:
                    seen.add(ev['event_id'])
                    fresh.append(ev)
            if fresh:
                with open(self.p('history.jsonl'), 'a+b') as f:
                    if f.tell():
                        f.seek(-1, os.SEEK_END)
                        if f.read(1) != b'\n':
                            f.write(b'\n')
                    f.write(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in fresh).encode('utf-8'))
                    f.flush()
                    os.fsync(f.fileno())
                self._materialize()
        return fresh

    def _materialize(self):
        proj = self.read_json('project.json') or {}
        st = fold(self.events())
        prog, revision = progress_views(st)
        pid = proj.get('project_id')
        roadmap = {'schema': 'spv.roadmap/' + PROTOCOL_VERSION, 'project_id': pid, 'updated': now(),
                   'tasks': list(st['tasks'].values()), 'scope_changes': st['scope_changes']}
        master = st.get('imported_memory', {}).get('master_roadmap')
        if master:
            roadmap['master_roadmap'] = master
        atomic_json(self.p('roadmap.json'), roadmap)
        atomic_json(self.p('issues.json'), {'schema': 'spv.issues/' + PROTOCOL_VERSION, 'project_id': pid, 'updated': now(),
                                            'issues': list(st['issues'].values())})
        atomic_json(self.p('progress.json'), {'schema': 'spv.progress/' + PROTOCOL_VERSION, 'project_id': pid, 'updated': now(),
                                              'computed': prog, 'manual': st['manual'], 'status': st['status'],
                                              'current_version': st['current_version'], 'next_task': st['next_task'],
                                              'last_session': st['last_session'], **({'revision': revision} if revision else {})})
        atomic_write(self.p('handover.md'), handover_md(proj, st, prog, revision))

    def state(self):
        st = fold(self.events())
        st['progress'], st['revision'] = progress_views(st)
        st['project'] = self.read_json('project.json') or {}
        return st


# ---------------------------------------------------------------- durum türetme
def order_key(local):
    """Anlık zaman + kaynak cihaz. Aynı cihazın aynı saniyedeki olayları dosya sırasını korur (sıralama kararlıdır)."""
    def key(ev):
        try:
            instant = datetime.datetime.fromisoformat(ev.get('time', '')).timestamp()
        except (ValueError, TypeError, OverflowError, OSError):
            instant = 0.0
        return instant, ev.get('origin') or local or ''
    return key


def fold(events):
    st = {'tasks': {}, 'issues': {}, 'sessions': {}, 'decisions': [], 'failed': [], 'tests': [], 'files': [], 'notes': [],
          'scope_changes': [], 'manual': None, 'status': None, 'current_version': None, 'versions': [], 'next_task': None,
          'last_session': None, 'remaining': None, 'last_agent': None, 'last_time': None}
    for ev in sorted(events, key=order_key(device.current_id())):
        t, d, tid = ev['type'], ev.get('data') or {}, ev.get('task_id') or (ev.get('data') or {}).get('task_id')
        st['last_time'] = ev.get('time')
        if ev.get('agent') not in (None, 'unknown', 'spv_app', 'spv_runner', 'user'):
            st['last_agent'] = ev.get('agent')
        if t == 'task_add':
            old = st['tasks'].get(tid)
            st['tasks'][tid] = {'task_id': tid, 'title': d.get('title', tid), 'weight': float(d.get('weight', 1)), 'phase': d.get('phase'),
                                'acceptance': d.get('acceptance', ''), 'gate': bool(d.get('gate')), 'status': (old or {}).get('status', 'planned'),
                                'claimed_verified': False, 'evidence': (old or {}).get('evidence', []), 'reopened_at': None, 'updated': ev['time']}
            if old is None and len(st['tasks']) > 1:
                st['scope_changes'].append({'time': ev['time'], 'change': 'task_added', 'task_id': tid, 'weight': float(d.get('weight', 1))})
        elif t == 'task_update' and tid in st['tasks']:
            for k in ('title', 'weight', 'acceptance', 'phase', 'gate'):
                if k in d:
                    if k == 'weight' and float(d[k]) != st['tasks'][tid]['weight']:
                        st['scope_changes'].append({'time': ev['time'], 'change': 'weight', 'task_id': tid, 'from': st['tasks'][tid]['weight'], 'to': float(d[k])})
                    st['tasks'][tid][k] = float(d[k]) if k == 'weight' else d[k]
        elif t == 'task_status' and tid in st['tasks']:
            s = d.get('status')
            task = st['tasks'][tid]
            if s == 'verified':
                task['claimed_verified'] = True     # yalnız beyan; bağımsız kanıt aranır
                if task['status'] not in ('verified',):
                    task['status'] = 'implemented'
            elif s in TASK_STATES:
                task['status'] = s
                if s == 'reopened':
                    task['reopened_at'] = ev['time']
                    task['claimed_verified'] = False
                if s == 'cancelled':
                    st['scope_changes'].append({'time': ev['time'], 'change': 'task_cancelled', 'task_id': tid})
            task['updated'] = ev['time']
        elif t in ('test_result', 'user_verification'):
            indep = (t == 'user_verification') or (d.get('runner') in INDEPENDENT_SOURCES)
            rec = {'time': ev['time'], 'task_id': tid, 'name': d.get('name') or d.get('command') or 'test', 'result': d.get('result'),
                   'version': d.get('version'), 'path': d.get('evidence_path'), 'runner': 'user' if t == 'user_verification' else d.get('runner', ev.get('agent')),
                   'independent': bool(indep), 'exit_code': d.get('exit_code'), 'output_sha256': d.get('output_sha256')}
            st['tests'].append(rec)
            if tid in st['tasks']:
                st['tasks'][tid]['evidence'].append(rec)
        elif t == 'issue_open':
            iid = d.get('issue_id')
            st['issues'][iid] = {'issue_id': iid, 'title': d.get('title'), 'severity': d.get('severity', 'medium'), 'status': 'open',
                                 'related_tasks': d.get('related_tasks', []), 'created': ev['time'], 'detail': d.get('detail', '')}
            if d.get('severity') in ('critical', 'high'):
                for rt in d.get('related_tasks', []):
                    if rt in st['tasks'] and st['tasks'][rt]['status'] in ('verified', 'implemented'):
                        st['tasks'][rt]['status'] = 'reopened'
                        st['tasks'][rt]['reopened_at'] = ev['time']
        elif t == 'issue_update' and d.get('issue_id') in st['issues']:
            st['issues'][d['issue_id']].update({k: v for k, v in d.items() if k in ('status', 'severity', 'detail', 'title')})
            if d.get('status') in ('resolved', 'closed', 'wontfix'):
                st['issues'][d['issue_id']]['resolved'] = ev['time']
        elif t == 'decision':
            st['decisions'].append({'time': ev['time'], 'agent': ev.get('agent'), 'decision': d.get('decision'), 'reason': d.get('reason')})
        elif t == 'failed_attempt':
            st['failed'].append({'time': ev['time'], 'agent': ev.get('agent'), 'attempt': d.get('attempt'), 'why': d.get('why'), 'task_id': tid})
        elif t == 'files_changed':
            st['files'].append({'time': ev['time'], 'agent': ev.get('agent'), 'files': d.get('files', []), 'task_id': tid})
        elif t == 'note':
            st['notes'].append({'time': ev['time'], 'agent': ev.get('agent'), 'text': d.get('text')})
            if isinstance(d.get('memory_import'), dict):
                st['imported_memory'] = d['memory_import']
            for key in ('project_lifecycle', 'priority_task_plan', 'resume_summary'):
                if key in d:
                    st[key] = d[key]
            if 'resume_summary' in d:
                st['resume_summary_time'] = ev['time']
        elif t == 'version_mark':
            st['versions'].append({'time': ev['time'], 'kind': d.get('kind'), 'label': d.get('label'), 'path': d.get('path'), 'evidence': d.get('evidence')})
            if d.get('kind') in ('last_working', 'current'):
                st['current_version'] = d.get('label')
        elif t == 'status_change':
            st['status'] = d.get('status')
        elif t == 'scope_change':
            st['scope_changes'].append({'time': ev['time'], 'change': d.get('change'), 'note': d.get('note')})
        if t == 'session_start':
            st['sessions'][ev.get('session_id')] = {'session_id': ev.get('session_id'), 'agent': ev.get('agent'), 'started': ev['time'],
                                                    'ended': None, 'status': 'open', 'checkpoints': 0, 'active_seconds': None, 'summary': d.get('goal')}
        elif t in ('checkpoint', 'session_end') and ev.get('session_id') in st['sessions']:
            s = st['sessions'][ev['session_id']]
            s['checkpoints'] += 1
            s['last_checkpoint'] = ev['time']
            if d.get('summary'):
                s['summary'] = d['summary']
            if t == 'session_end':
                s['ended'] = ev['time']
                s['status'] = d.get('outcome', 'completed')
                s['active_seconds'] = d.get('active_seconds')
        if d.get('manual_progress_clear'):
            st['manual'] = None
        elif d.get('manual_progress') is not None:
            st['manual'] = {'value': float(d['manual_progress']), 'note': d.get('manual_note'), 'time': ev['time'], 'agent': ev.get('agent')}
        if d.get('next_task'):
            st['next_task'] = d['next_task']
        if d.get('remaining_hours_clear'):
            st['remaining'] = None
        elif d.get('remaining_hours') is not None:
            st['remaining'] = d['remaining_hours']
    # bağımsız doğrulama: yeniden açılmadan SONRA alınmış, geçen, bağımsız kanıt
    for task in st['tasks'].values():
        if task['status'] in ('cancelled', 'blocked', 'failed', 'reopened', 'planned', 'in_progress'):
            ok = False
        else:
            after = task['reopened_at'] or ''
            ev_ok = [e for e in task['evidence'] if e['independent'] and e['time'] >= after]
            ok = bool(ev_ok) and ev_ok[-1]['result'] == 'pass'
        if ok:
            task['status'] = 'verified'
        elif task['status'] == 'verified':
            task['status'] = 'implemented'
    sess = sorted(st['sessions'].values(), key=lambda s: s['started'] or '')
    st['last_session'] = sess[-1] if sess else None
    # açık kalan oturum: tamamlanmış sayılmaz
    for s in sess:
        if s['status'] == 'open':
            s['state_note'] = tr('Oturum kapatılmadı — yarıda kalmış olabilir; tamamlandı sayılmaz.')
    return st


def compute_progress(st):
    tasks = [t for t in st['tasks'].values() if t['status'] != 'cancelled']
    total = sum(t['weight'] for t in tasks)
    if not tasks or total <= 0:
        return {'known': False, 'dev': None, 'verified': None, 'readiness': None, 'total_weight': 0, 'tasks': 0,
                'reason': tr('Görev planı yok — ilerleme bilinmiyor.')}
    dev = sum(t['weight'] for t in tasks if t['status'] in ('implemented', 'verified')) / total * 100
    ver = sum(t['weight'] for t in tasks if t['status'] == 'verified') / total * 100
    open_issues = [i for i in st['issues'].values() if i['status'] == 'open']
    crit = [i for i in open_issues if i['severity'] == 'critical']
    high = [i for i in open_issues if i['severity'] == 'high']
    gates = [t for t in tasks if t['gate']]
    gate_part = (sum(t['weight'] for t in gates if t['status'] == 'verified') / sum(t['weight'] for t in gates) * 100) if gates else ver
    readiness = min(ver, gate_part)
    reasons = []
    if crit:
        readiness = min(readiness, 25.0)
        reasons.append(trf('{} açık kritik sorun → hazırlık en fazla %25', len(crit)))
    if high:
        readiness *= 0.8
        reasons.append(trf('{} açık yüksek önemli sorun → %20 düşüş', len(high)))
    if gates:
        reasons.append(trf('{} teslim koşulu görevinden {} doğrulandı', len(gates), sum(1 for t in gates if t["status"] == "verified")))
    return {'known': True, 'dev': round(dev, 1), 'verified': round(ver, 1), 'readiness': round(readiness, 1), 'total_weight': total,
            'tasks': len(tasks), 'critical_open': len(crit), 'reason': '; '.join(reasons) or tr('Kanıta dayalı hesap')}


def progress_views(st):
    if st.get('project_lifecycle') != 'continuous':
        return compute_progress(st), None
    overall = {'known': False, 'dev': None, 'verified': None, 'readiness': None,
               'total_weight': 0, 'tasks': 0, 'reason': tr('Sürekli geliştirme')}
    plan = st.get('priority_task_plan') or {}
    cycle = plan.get('cycle_id')
    if not cycle:
        return overall, None
    listed = set(plan.get('task_ids', {}).values())
    tasks = {tid: t for tid, t in st['tasks'].items() if tid in listed or t['phase'] == cycle}
    issues = {iid: issue for iid, issue in st['issues'].items() if tasks.keys() & set(issue.get('related_tasks') or [])}
    progress = compute_progress({'tasks': tasks, 'issues': issues})
    return overall, {'id': cycle, 'title': plan.get('cycle_title') or cycle, 'progress': progress}


SECRET_RE = re.compile(r'(?i)((api[_-]?key|secret|token|password|parola|şifre|sifre|bearer|access[_-]?key)\s*[:=]\s*)(\S+)|'
                       r'(sk-[A-Za-z0-9_\-]{12,})|(ghp_[A-Za-z0-9]{20,})|(AKIA[0-9A-Z]{16})|([A-Fa-f0-9]{40,})')


def redact(text):
    if text is None:
        return ''
    return SECRET_RE.sub(lambda m: (m.group(1) + tr('[GİZLİ]')) if m.group(1) else tr('[GİZLİ]'), str(text))


def handover_md(proj, st, prog, revision=None):
    tasks = list(st['tasks'].values())
    def tl(status):
        return [t for t in tasks if t['status'] == status]
    lines = [trf('# Devir teslim — {}', proj.get('name', '')), '',
             trf('_Otomatik üretildi: {} · project_id: `{}` · SPV Protocol {}_', now(), proj.get('project_id'), PROTOCOL_VERSION), '']
    if prog['known']:
        lines.append(trf('**İlerleme:** geliştirme %{} · doğrulanmış %{} · kullanıma hazırlık %{} ({})', prog['dev'], prog['verified'], prog['readiness'], prog['reason']))
    elif st.get('project_lifecycle') == 'continuous':
        lines.append(trf('**Genel proje durumu:** {} · Sürekli geliştirme', PROJECT_STATE_TR.get(st['status'], tr('Belirlenmedi'))))
        if revision:
            rp = revision['progress']
            percent = trf('geliştirme %{} · doğrulanmış %{}', rp['dev'], rp['verified']) if rp['known'] else tr('bilinmiyor')
            lines.append(trf('**Mevcut revizyon · {}:** {}', revision['title'], percent))
    else:
        lines.append(tr('**İlerleme:** bilinmiyor (görev planı yok)'))
    if st['manual']:
        lines.append(trf('**Manuel tahmin:** %{} — {} (kanıta dayalı değil)', st['manual']['value'], st['manual'].get('note') or ''))
    lines += ['', trf('**Son çalışan sürüm:** {}', st['current_version'] or tr('kayıt yok')),
              trf('**Son uygulayıcı:** {}', st['last_agent'] or tr('kayıt yok')), trf('**Sıradaki görev:** {}', st['next_task'] or 'belirtilmedi'), '']
    ls = st['last_session']
    if ls:
        lines.append(trf('**Son oturum:** {} · {} → {} · {}', ls['agent'], ls['started'], ls['ended'] or tr('KAPATILMADI (yarıda kalmış olabilir)'), redact(ls.get('summary') or '')))
    for title, items in ((tr('Doğrulanmamış uygulanan görevler'), tl('implemented')), (tr('Sürüyor'), tl('in_progress')), (tr('Yeniden açılan'), tl('reopened')),
                         (tr('Engellenen'), tl('blocked')), (tr('Planlanan'), tl('planned'))):
        if items:
            lines += ['', f'## {title}'] + [trf('- `{}` {} (ağırlık {:g}) — kabul: {}', t['task_id'], t['title'], t['weight'], redact(t['acceptance'])) for t in items]
    oi = [i for i in st['issues'].values() if i['status'] == 'open']
    if oi:
        lines += ['', tr('## Açık sorunlar')] + [f"- [{i['severity']}] `{i['issue_id']}` {redact(i['title'])}" for i in oi]
    if st['decisions']:
        lines += ['', tr('## Teknik kararlar (son 10)')] + [trf('- {} {} — gerekçe: {}', d['time'][:10], redact(d['decision']), redact(d['reason'] or '')) for d in st['decisions'][-10:]]
    if st['failed']:
        lines += ['', tr('## Başarısız denemeler — TEKRAR DENEMEYİN (son 10)')] + [trf('- {} {} — neden: {}', f['time'][:10], redact(f['attempt']), redact(f['why'] or '')) for f in st['failed'][-10:]]
    if st['tests']:
        lines += ['', tr('## Son testler')] + [trf('- {} {}: **{}** (sürüm {}; {})', t['time'][:16], t['name'], t['result'], t['version'] or '?', tr('bağımsız') if t['independent'] else tr('uygulayıcı beyanı')) for t in st['tests'][-8:]]
    if st['files']:
        lines += ['', tr('## Son değişen dosyalar')] + [f"- {x}" for f in st['files'][-3:] for x in f['files'][:15]]
    lines += ['', trf('Doğrulanmış tamamlanan: {} görev.', len(tl('verified')))]
    return '\n'.join(lines) + '\n'
