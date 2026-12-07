"""Türkçe soru → gerçek SPV kayıtlarından yanıt (ARYA, Telegram, MCP ortak motoru). Yapay zekâ API'si kullanmaz.

answer(db, text, context, channel) → {'handled', 'text', 'context', 'action'}
- Kayıtta olmayan bilgi uydurulmaz; "kayıt yok" denir.
- Yan etkili işlemler (yedek alma, uygulayıcı açma) aynı kanaldan 'evet' onayı ister ve yalnız allow_actions ile çalışır.
- context çağıran tarafta saklanır: son konuşulan proje ve bekleyen onay.
"""
import datetime, re, time

from . import radar, capacity, sync, actions, ajanmerkezi, protocol as P, device
from .memory import resume_summary, next_open_task, progress_text
from .i18n import tr, trf, LANG

PENDING_SECONDS = 120
_FOLD = str.maketrans({'ç': 'c', 'ğ': 'g', 'ı': 'i', 'ö': 'o', 'ş': 's', 'ü': 'u', 'â': 'a', 'î': 'i', 'û': 'u'})
GENERIC = {'proje', 'projesi', 'program', 'programi', 'sistem', 'sistemi', 'full', 'web', 'takip', 'v1', 'v2', 'tam', 'paket', 've', 'icin',
           'yedek', 'yedekleme', 'project', 'backup', 'task', 'test', 'testi', 'gorev', 'bulut', 'otomatik', 'codex', 'claude', 'opencode'}
# Cümle başındaki hitap proje adı sayılmaz ("ARYA projesi/asistanı" hariç).
ADDRESS = re.compile(r'^\s*(hey\s+|merhaba\s+)?arya\b[\s,:!]*(?!proje|asistan)', re.I)


def fold(text):
    return str(text).replace('İ', 'i').replace('I', 'ı').lower().translate(_FOLD)


def words(text):
    return re.findall(r'[a-z0-9]+', fold(text))


def _when(iso):
    if not iso:
        return tr('kayıt yok')
    try:
        return datetime.datetime.fromisoformat(str(iso)[:19]).strftime('%d.%m.%Y %H:%M')
    except ValueError:
        return str(iso)[:16]


def _gb(value):
    return 'bilinmiyor' if value is None else f'{value / 1e9:.2f} GB'.replace('.', ',' if LANG == 'tr' else '.')


def _has_word(token, said):
    """Türkçe ek toleransı: 'haritasinda' ↔ 'haritasi'. Kısa sözcüklerde birebir."""
    return any(w == token or (len(token) >= 4 and w.startswith(token)) for w in said)


def find_project(db, text):
    """En iyi proje eşleşmesi: (pid, ad) | ('?', [adaylar]) | None."""
    said = words(text)
    joined = ' ' + ' '.join(said) + ' '
    scored = []
    for p in db.projects():
        name = words(p['name'])
        if not name:
            continue
        phrase = ' ' + ' '.join(name)
        if phrase + ' ' in joined or (len(phrase) > 6 and phrase in joined):
            scored.append((100 + len(phrase), p))
            continue
        key = [t for t in name if t not in GENERIC and len(t) >= 3]
        hits = [t for t in key if _has_word(t, said)]
        if key and hits:
            share = len(hits) / len(key)
            if share >= 0.5 or any(len(t) >= 6 for t in hits):
                scored.append((share * 50 + sum(map(len, hits)), p))
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 1:
        return '?', [p['name'] for _, p in scored[:4]]
    return scored[0][1]['project_id'], scored[0][1]['name']


INTENTS = (
    # (ad, düzenli ifade) — sade (küçük harf, aksansız) metin üzerinde; sıra önemlidir.
    ('open_agent', r'\b(claude|codex|opencode)\b.*\b(ac|baslat|calistir)\b' r'|\b(open|start|launch)\b.*\b(claude|codex|opencode)\b'),
    ('prompt', r'\b(devam )?prompt\w*\b'),
    ('do_backup', r'\b(yedekle|yedegini al|yedek al)\b' r'|\bback ?up (the |this |my )?\w+ project\b|\bback (this|it) up\b|\bback up (this|now)\b'),
    ('devices', r'(ev|is|diger) (ve (ev|is) )?bilgisayar|\bcihaz' r'|\bother computer|\bdevices?\b'),
    ('capacity', r'kapasite|bulut(ta|um|taki)? (alan|yer|durum)|\bkota(m)? ne kadar|depolama' r'|capacity|cloud (space|usage|storage)'),
    ('auto_backup', r'(otomatik|zamanlanmis|son) yedekleme|yedekleme (basarili|durumu)' r'|(automatic|scheduled) backup|backup status'),
    ('last_backup', r'yedek(len|\b|i|ler|leme)' r'|backed up|\bbackups?\b'),
    ('running', r'(hangi|ne)\b.*\b(calisiyor|calisan)|\bcalisan (proje|uygulayici|gorev)|\b(claude|codex)\b.*\bgorev' r'|\brunning\b'),
    ('waiting', r'(kullanici|benden|mudahale|onay).*bekl|bekle\w* (islem|gorev)' r'|waiting (for|on) me|needs? my'),
    ('open_tasks', r'(tamamlanmamis|acik|bekleyen|kalan|yapilmamis|tamamlanmadi)\w* ?(gorev|is)|gorev\w*.*tamamlanma' r'|(open|unfinished|remaining|pending) tasks?'),
    ('done', r'(hangi )?(proje|gorev)\w*.*\btamamlan(di|an|mis)' r'|(completed|finished|done) (projects?|tasks?)'),
    ('resume', r'nerede kal|kaldigi(m|miz) yer|en son ne yap|son durum ne' r'|where (did )?(we|i) (stop|leave|left)|left off'),
    ('today', r'(bugun|simdi).*(devam|calis|bakma|ugras)|hangi projeye|oncelik' r'|which project|work on today|priorit'),
    ('progress', r'ilerleme|yuzde kac|ne kadar (bitti|tamam)' r'|progress|how (far|much).*(done|complete)'),
    ('overview', r'proje\w*.*(durum|ozet)|durum ozeti|projelerim' r'|status of (my )?projects?|project status|my projects|overview'),
    ('help', r'^(spv )?(yardim|help)?$'),
)
NEEDS_PROJECT = {'open_agent', 'prompt', 'do_backup', 'resume'}
ANCHOR = re.compile(r'proje|\bspv\b|prompt|bulut|gorev|bilgisayar|cihaz|otomatik yedek|nerede kalmistik|\bbunu yedekle' r'|project|cloud|task|computer|device|backup|back up|left off')
HELP = (tr(('Sorabileceklerin: projelerimin durumu; bugün hangi projeye devam etmeliyim; <proje> en son ne zaman yedeklendi; '
        '<proje> projesinde nerede kalmıştık; tamamlanmamış görevler; proje ilerlemesi; bulut kapasitem; son otomatik yedekleme; '
        'diğer bilgisayardaki son yedekler; çalışan projeler; benden bekleyen işlem; <proje> için Codex devam promptu; '
        '<proje> projesini Claude ile aç; <proje> projesini yedekle.')))


def classify(text):
    s = ' '.join(words(text))
    s = re.sub(r'^(hey |merhaba )?arya ', '', s)
    for name, pattern in INTENTS:
        if re.search(pattern, s):
            return name, s
    return None, s


def _result(text, context, handled=True, action=None):
    return {'handled': handled, 'text': P.redact(text), 'context': context, 'action': action}


def answer(db, text, context=None, channel='yazi', allow_actions=False):
    context = dict(context or {})
    pending = context.get('pending')
    if pending:
        reply = ' '.join(words(text))
        if time.time() - pending['time'] > PENDING_SECONDS:
            context.pop('pending')
        elif pending['channel'] == channel and re.fullmatch(r'(arya )?(evet|onayliyorum|tamam|yes|confirm|ok)( (yedekle|ac|baslat|olur))?', reply):
            context.pop('pending')
            return _execute(db, pending, context)
        elif pending['channel'] == channel and re.fullmatch(r'(arya )?(hayir|vazgec|iptal|olmaz|no|cancel)( et)?', reply):
            context.pop('pending')
            return _result(tr('Peki, yapmadım.'), context)
        else:
            context.pop('pending')
    text = ADDRESS.sub('', str(text))
    intent, s = classify(text)
    found = find_project(db, text)
    explicit_spv = s.startswith('spv') or bool(re.search(r'\bspv\b', s))
    # Asistan kanallarında, proje/SPV ile ilgisi olmayan cümleler asistanın kendi motoruna bırakılır.
    if channel not in ('telegram', 'mcp') and not found and not ANCHOR.search(s):
        return _result('', context, handled=False)
    if intent is None:
        if found and found[0] != '?' and explicit_spv:
            intent = 'resume'
        else:
            return _result(HELP if explicit_spv else '', context, handled=explicit_spv)
    if intent == 'help':
        return _result(HELP, context)
    pid = name = None
    refers = bool(re.search(r'\bbu (proje|is)|\bbunu\b|\bonu\b|\bthis (project|one)\b', s))
    if found and found[0] == '?':
        if intent in NEEDS_PROJECT or intent in ('last_backup', 'progress', 'open_tasks'):
            return _result(tr('Hangi proje? ') + ', '.join(found[1]), context)
    elif found:
        pid, name = found
    if not pid and (refers or intent in NEEDS_PROJECT):
        pid = context.get('project_id')
        row = db.project(pid) if pid else None
        if not row:
            return _result(tr('Hangi projeyi kastettiğini anlayamadım; proje adını söyler misin?'), context)
        name = row['name']
    if pid:
        context['project_id'] = pid
    handler = HANDLERS[intent]
    if intent in ('open_agent', 'do_backup'):
        return _ask(db, intent, pid, name, s, context, channel, allow_actions)
    if intent == 'prompt':
        return _prompt(db, pid, name, s, context, allow_actions)
    return _result(handler(db, pid, name, s), context)


# ------------------------------------------------------------ salt okunur yanıtlar
def _views(db):
    return {p['project_id']: radar.project_view(db, p['project_id']) for p in db.projects()}


def h_overview(db, pid, name, s):
    if pid:
        return h_progress(db, pid, name, s) + '\n' + h_resume(db, pid, name, s)
    views = _views(db).values()
    active = [v['p']['name'] for v in views if v['p']['status'] in ('active', 'testing', 'to_continue', 'critical')]
    done = sum(v['p']['status'] == 'done' for v in views)
    crit = [v['p']['name'] for v in views if any(i['severity'] == 'critical' for i in v['open_issues'])]
    text = trf('{} proje kayıtlı. Aktif veya devam edilecek: {}; tamamlanmış: {}.', len(views), len(active), done)
    if active:
        text += tr(' Aktif olanlar: ') + ', '.join(active[:6]) + ('…' if len(active) > 6 else '') + '.'
    text += (tr(' Kritik sorunlu: ') + ', '.join(crit) + '.') if crit else tr(' Açık kritik sorun kaydı yok.')
    return text


def h_today(db, pid, name, s):
    top = [r for r in radar.priority(db) if r['score'] is not None][:3]
    if not top:
        return tr('Öneri üretecek önem, aciliyet veya görev kaydı yok.')
    lines = []
    for i, r in enumerate(top, 1):
        view = radar.project_view(db, r['project_id'])
        nxt = view['next_task']
        lines.append(f"{i}. {r['name']} — {'; '.join(r['reasons'][:2]) or tr('gerekçe kaydı yok')}" + (trf('. Sıradaki: {}', nxt[:160]) if nxt else ''))
    return tr('Bugün için önerilen sıra:\n') + '\n'.join(lines)


def h_last_backup(db, pid, name, s):
    rows = sync.all_backups(db)
    if pid:
        rows = [r for r in rows if r['project_id'] == pid]
        verified = [r for r in rows if r.get('verified')]
        if not verified:
            return trf('{} için doğrulanmış yedek kaydı yok.', name)
        latest = {}
        for r in verified:
            latest.setdefault(r['device'], r)
        return trf('{} son doğrulanmış yedek: ', name) + '; '.join(trf('{} ({}, profil {})', _when(r['time']), d, r['profile']) for d, r in latest.items()) + '.'
    if not rows:
        return tr('Yedek kaydı yok.')
    names = {p['project_id']: p['name'] for p in db.projects()}
    seen, lines = set(), []
    for r in rows:
        if r['project_id'] not in seen:
            seen.add(r['project_id'])
            lines.append(f"{names.get(r['project_id'], r['project_id'])}: {_when(r['time'])} ({r['device']})")
        if len(lines) == 6:
            break
    return tr('Son yedeklenen projeler:\n') + '\n'.join(lines)


def h_auto_backup(db, pid, name, s):
    if pid:
        return h_last_backup(db, pid, name, s)
    last = sync._scheduled(db)
    text = trf('Bu cihazda son otomatik yedekleme {}: {}. {}', _when(last['time']), last['result'], last['detail']) if last else tr('Bu cihazda otomatik yedekleme kaydı yok.')
    for dev in sync.load_remote()['devices'].values():
        other = (dev.get('status') or {}).get('last_scheduled')
        if other:
            text += trf('\n{}: {} {} (eşitleme anındaki bilgi).', dev['name'], _when(other['time']), other['result'])
    return text


def h_capacity(db, pid, name, s):
    acc = capacity.account(db)
    if acc['account_total'] is None:
        return tr('Bulut kapasitesi bilinmiyor: ölçüm yok veya diğer kova boyutu kayıtlı değil.')
    state = tr('koruma sınırında, yükleme engellenir') if acc['account_total'] >= capacity.LIMIT else \
        tr('uyarı sınırının üstünde') if acc['account_total'] >= capacity.WARN else tr('sınırların altında')
    return (trf('Hesap toplamı {} (ölçüm {}); {}. Uyarı {}, koruma {}; korumaya kalan {}.', _gb(acc['account_total']), _when(acc['bucket_measured']), state, capacity.gb(capacity.WARN), capacity.gb(capacity.LIMIT), _gb(acc['remaining_to_limit']))
            + (tr(' Diğer kova değerleri doğrulanmamış tahmindir.') if acc['others_unverified'] else ''))


def h_devices(db, pid, name, s):
    state, remote = sync.load_state(), sync.load_remote()['devices']
    lines = [trf('Bu cihaz: {}. Son eşitleme: {}.', device.name(db), _when(state.get("last_sync")))]
    if not remote:
        lines.append(tr('Eşitlenmiş başka cihaz kaydı yok.'))
    for dev in remote.values():
        status = dev.get('status') or {}
        lines.append(trf('{}: son görülme {}; açık oturum {}.', dev['name'], _when(dev.get('last_seen')), len(status.get('open_sessions') or [])))
        if ('yedek' in s or 'backup' in s):
            names = {p['project_id']: p['name'] for p in db.projects()}
            for b in dev.get('backups', [])[:5]:
                lines.append(f"  • {names.get(b.get('project_id'), b.get('project_id'))}: {_when(b.get('time'))}")
    return '\n'.join(lines)


def _running(db):
    status = sync.device_status(db)
    rows = [(status['name'], x) for x in status['open_sessions']]
    for dev in sync.load_remote()['devices'].values():
        rows += [(trf('{} ({} itibarıyla)', dev['name'], _when(dev.get('last_seen'))), x) for x in (dev.get('status') or {}).get('open_sessions') or []]
    return rows, status


def h_running(db, pid, name, s):
    rows, status = _running(db)
    lines = [trf('{}: {} — {}, başlangıç {}', where, x['project'], x['agent'], _when(x['started'])) + (trf('; görev: {}', x['goal']) if x.get('goal') else '')
             for where, x in rows]
    center = status['agent_center']
    for t in center.get('tasks', []):
        lines.append(trf('Ajan Merkezi: {} — {} ({} beri)', t['session'], t['status'], _when(t['since'])))
    if not lines:
        return tr('Kapatılmamış uygulayıcı oturumu veya takip edilen Ajan Merkezi görevi yok.')
    return tr('Kayıtlarda açık görünenler (kapatılmamış oturum yarıda kalmış olabilir):\n') + '\n'.join(lines[:12])


def h_waiting(db, pid, name, s):
    lines = []
    for p in db.projects():
        store = radar.store_for(db, p['project_id'])
        if not store.exists():
            continue
        st = store.state()
        if st['status'] in ('waiting_approval', 'waiting_quota', 'critical'):
            lines.append(f"{p['name']}: {P.PROJECT_STATE_TR[st['status']]}" + (f" — {st['next_task'][:160]}" if st.get('next_task') else ''))
        lines += [trf('{}: engellenen görev {} {}', p['name'], t['task_id'], t['title']) for t in st['tasks'].values() if t['status'] == 'blocked']
    center = ajanmerkezi.summary()
    if center.get('waiting_questions'):
        lines.append(trf('Ajan Merkezi: {} soru yanıt bekliyor.', center['waiting_questions']))
    return tr('Senden beklenenler:\n') + '\n'.join(lines[:15]) if lines else tr('Kayıtlarda kullanıcı müdahalesi bekleyen iş görünmüyor.')


def _state(db, pid):
    store = radar.store_for(db, pid)
    return store.state() if store.exists() else None


def h_open_tasks(db, pid, name, s):
    ids = [pid] if pid else [p['project_id'] for p in db.projects()]
    lines = []
    for i in ids:
        st = _state(db, i)
        if not st:
            continue
        tasks = [t for t in st['tasks'].values() if t['status'] not in ('verified', 'cancelled')]
        if tasks and pid:
            lines += [f"{t['task_id']} {t['title']} — {P.TASK_STATE_TR.get(t['status'], t['status'])}" for t in tasks[:12]]
        elif tasks:
            lines.append(trf('{}: {} görev doğrulanmadı', db.project(i)['name'], len(tasks)))
    if not lines:
        return trf('{}: açık görev kaydı yok (görev planı olmayabilir).', name) if pid else tr('Görev planı olan projelerde açık görev yok.')
    return (trf('{} açık görevleri:\n', name) if pid else tr('Tamamlanmamış görevler:\n')) + '\n'.join(lines[:15])


def h_done(db, pid, name, s):
    if pid:
        st = _state(db, pid)
        done = [t for t in (st or {}).get('tasks', {}).values() if t['status'] == 'verified']
        impl = sum(t['status'] == 'implemented' for t in (st or {}).get('tasks', {}).values())
        return trf('{}: {} görev doğrulanmış, {} görev uygulanmış ama doğrulanmamış.', name, len(done), impl)
    done = [p['name'] for p in db.projects() if p['status'] == 'done']
    return tr('Tamamlandı olarak işaretli projeler: ') + ', '.join(done) if done else tr('Tamamlandı olarak işaretli proje yok.')


def h_resume(db, pid, name, s):
    st = _state(db, pid)
    if not st:
        return trf('{} için proje hafızası kaydı yok.', name)
    ls = st.get('last_session')
    lines = [trf('{} — kaldığımız nokta: {}', name, resume_summary(st) or tr('kayıt yok')),
             trf('Sıradaki görev: {}', st.get('next_task') or next_open_task(st) or 'belirtilmedi')]
    if ls:
        lines.append(trf('Son oturum: {}, {}', ls['agent'], _when(ls['started'])) + ('' if ls.get('ended') else tr(' (kapatılmadı)')))
    return '\n'.join(lines)


def h_progress(db, pid, name, s):
    if not pid:
        rows = []
        for v in _views(db).values():
            prog = v['revision']['progress'] if v['revision'] else v['prog']
            if prog.get('known'):
                rows.append(trf('{}: geliştirme %{:g}, doğrulanmış %{:g}', v['p']['name'], prog['dev'], prog['verified']))
        return tr('Görev planı olan projeler:\n') + '\n'.join(rows[:15]) if rows else tr('Görev planından hesaplanan ilerleme kaydı yok.')
    v = radar.project_view(db, pid)
    if v['revision']:
        text = trf('{}, revizyon {}: {}.', name, v['revision']['title'], progress_text(v['revision']['progress']))
    else:
        text = f"{name}: {progress_text(v['prog'])}."
    if v['manual']:
        text += trf(' Manuel tahmin %{:g} (kanıta dayalı değil).', v['manual']['value'])
    return text


HANDLERS = {'overview': h_overview, 'today': h_today, 'last_backup': h_last_backup, 'auto_backup': h_auto_backup,
            'capacity': h_capacity, 'devices': h_devices, 'running': h_running, 'waiting': h_waiting, 'open_tasks': h_open_tasks,
            'done': h_done, 'resume': h_resume, 'progress': h_progress, 'open_agent': None, 'do_backup': None, 'prompt': None, 'help': None}


# ------------------------------------------------------------ işlemler
def _agent_in(s, default='claude'):
    m = re.search(r'\b(claude|codex|opencode|gpt)\b', s)
    return m[1] if m else default


def _prompt(db, pid, name, s, context, allow_actions):
    target = _agent_in(s)
    try:
        if not allow_actions:
            return _result(actions.prompt_for(db, pid, target)[:3000], context)
        path = actions.write_prompt(db, pid, target)
    except (OSError, ValueError) as e:
        return _result(str(e), context)
    return _result(trf('{} için {} devam promptu hazır: {} (SPV prompts klasöründe).', name, target, path.name), context,
                   action={'type': 'prompt', 'path': str(path)})


def _ask(db, intent, pid, name, s, context, channel, allow_actions):
    if not allow_actions:
        return _result(tr('Bu kanaldan yalnız bilgi sorgulanabilir; işlemi bilgisayarda ARYA veya SPV arayüzüyle başlat.'), context)
    if intent == 'do_backup':
        if not actions.backup_authorization(db, pid):
            return _result(trf('{} için onaylı yedekleme kapsamı yok. SPV arayüzünden bir kez onaylaman gerekiyor.', name), context)
        question = trf('{} projesini onaylı kapsamla buluta yedekleyeyim mi?', name)
        agent = None
    else:
        agent = _agent_in(s)
        if not actions.local_folder(db, pid):
            return _result(trf('{} için bu bilgisayarda proje klasörü tanımlı değil.', name), context)
        question = trf('{} projesini {} ile açayım mı?', name, agent)
    context['pending'] = {'intent': intent, 'project_id': pid, 'name': name, 'agent': agent, 'channel': channel, 'time': time.time()}
    return _result(question, context)


def _execute(db, pending, context):
    pid, name = pending['project_id'], pending['name']
    try:
        if pending['intent'] == 'do_backup':
            actions.start_backup_process(pid)
            return _result(trf('{} yedeklemesi başlatıldı. Sonucu işlem geçmişine yazılacak; bitmeden tamamlandı saymıyorum.', name), context)
        actions.open_agent(db, pid, pending['agent'])
        return _result(trf('{}, {} ile yeni pencerede açılıyor.', name, pending['agent']), context)
    except Exception as e:  # noqa: BLE001
        return _result(trf('İşlem yapılamadı: {}', str(e)[:300]), context)
