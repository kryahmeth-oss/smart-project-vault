"""Önemli değişiklikleri bir kez bildirir (Akıllı Ajan Merkezi'nin Telegram kuyruğu üzerinden).

İlk çalıştırma yalnız başlangıç noktasını kaydeder, geçmişi göndermez. Aynı durum tekrar tekrar bildirilmez.
"""
import json

from . import paths, radar, capacity, sync, ajanmerkezi, protocol as P, device
from .i18n import tr, trf


def _state_file():
    return paths.STATE / 'integration' / 'notify.json'


def _project_messages(db, seen):
    messages, ids = [], set()
    me = device.current_id()
    for p in db.projects():
        store = radar.store_for(db, p['project_id'])
        if not store.exists():
            continue
        for ev in store.events():
            ids.add(ev['event_id'])
            if seen is None or ev['event_id'] in seen:
                continue
            d, kind, name = ev.get('data') or {}, ev['type'], p['name']
            where = '' if ev.get('origin') in (None, me) else tr(' (diğer cihaz)')
            task = ev.get('task_id') or d.get('task_id') or ''
            if kind == 'task_status' and d.get('status') == 'implemented':
                messages.append(trf('✅ Görev uygulandı (doğrulanmadı): {} • {}{}', name, task, where))
            elif kind == 'user_verification' and d.get('result') == 'pass':
                messages.append(trf('✅ Görev doğrulandı: {} • {}{}', name, task, where))
            elif kind == 'session_end' and d.get('reason') == 'quota':
                messages.append(trf('⏸ Kota nedeniyle durdu: {} • {}{}', ev.get('agent'), name, where))
            elif kind == 'status_change' and d.get('status') == 'waiting_quota':
                messages.append(trf('⏸ Proje kota bekliyor: {}{}', name, where))
            elif kind == 'session_end' and d.get('outcome') == 'failed':
                messages.append(trf('❌ Uygulayıcı hata ile bitti: {} • {}{}', ev.get('agent'), name, where))
            if d.get('user_action'):
                messages.append(trf('✋ Senden beklenen: {} • {}{}', name, str(d['user_action'])[:200], where))
    return list(dict.fromkeys(messages)), ids


def check(db, send=None):
    """Yeni bildirimleri üretip gönderir; dönüş: gönderilen metin veya None."""
    send = send or ajanmerkezi.queue_telegram
    _state_file().parent.mkdir(parents=True, exist_ok=True)
    with P.file_lock(_state_file().parent, timeout=5):
        try:
            old = json.loads(_state_file().read_text(encoding='utf-8'))
        except (OSError, ValueError):
            old = None
        first = old is None
        messages, ids = _project_messages(db, None if first else set(old.get('events', [])))
        row = db.one("SELECT max(id) AS m FROM history")
        last_history = row['m'] or 0
        flags = set() if first else set(old.get('flags', []))
        current = set()
        if not first:
            for h in db.q("SELECT time,name,result,detail FROM history WHERE id>? AND (name LIKE 'Otomatik yedekleme%' OR name LIKE 'Uzaktan yedek%') ORDER BY id",
                          (old.get('history', last_history),)):
                if h['result'] != 'Başarılı':
                    messages.append(trf('❌ Yedekleme sorunu ({}): {} — {}', h['time'][:16], h['name'], h['result']))
                elif h['name'].startswith('Uzaktan yedek'):
                    messages.append(trf('✅ {} tamamlandı ({})', h['name'], h['time'][:16]))
        acc = capacity.account(db)
        if acc['account_total'] is not None and acc['account_total'] >= capacity.WARN:
            level = 'limit' if acc['account_total'] >= capacity.LIMIT else 'warn'
            current.add('capacity-' + level)
            if 'capacity-' + level not in flags and not first:
                messages.append(trf('⚠️ Bulut kapasitesi {:.2f} GB — ', acc['account_total'] / 1e9) + (trf('{} koruma sınırı, yükleme engellenir', capacity.gb(capacity.LIMIT)) if level == 'limit' else trf('{} uyarı sınırı', capacity.gb(capacity.WARN))))
        state = sync.load_state()
        if state.get('result') == 'error':
            current.add('sync-error')
            if 'sync-error' not in flags and not first:
                messages.append(tr('⚠️ Proje eşitlemesinde sorun var; SPV → Cihazlar ve eşitleme ekranına bakın.'))
        for c in state.get('conflicts') or []:
            key = f"conflict-{c.get('project_id')}-{c.get('target')}-{c.get('found')}"
            current.add(key)
            if key not in flags and not first:
                messages.append(trf('⚠️ Çelişen değişiklik: {} • {} (iki kayıt da korundu)', c.get('project'), c.get('target')))
        text = None
        if messages:
            shown = messages[:10] + ([trf('… ve {} bildirim daha', len(messages) - 10)] if len(messages) > 10 else [])
            text = P.redact(trf('SMART PROJECT VAULT • {}\n', device.name(db)) + '\n'.join(shown))
            if not send(text):
                text = None          # bildirimler kapalı: biriktirmeden ilerle
        P.atomic_json(_state_file(), {'events': sorted(ids), 'history': last_history, 'flags': sorted(current)})
        return text
