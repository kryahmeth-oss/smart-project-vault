"""İsteğe bağlı Akıllı Ajan Merkezi bağlantısı (merkez uygulaması pakete dahil değildir). Merkez veritabanı salt okunur açılır; anahtar/token alanları okunmaz.
Tek yazma işlemi: kullanıcının Telegram bildirimleri açıksa merkezin mevcut gönderim kuyruğuna metin eklemek."""
import contextlib, json, os, sqlite3, time, datetime
from pathlib import Path
from . import paths


def config_file():
    return paths.STATE / 'integration' / 'ajan.json'


def db_path():
    """Yalnız kullanıcı açıkça bağladıysa: SPV_AJAN_DB ortam değişkeni veya AJAN_BAGLA.bat kaydı."""
    value = os.environ.get('SPV_AJAN_DB')
    if not value:
        try:
            value = json.loads(config_file().read_text(encoding='utf-8'))['db']
        except (OSError, ValueError, KeyError, TypeError):
            value = None
    return Path(value or config_file().with_name('bagli-degil.sqlite3'))


def _connect(mode='ro'):
    return contextlib.closing(sqlite3.connect(db_path().resolve(strict=True).as_uri() + '?mode=' + mode, uri=True, timeout=10))


def summary():
    """Çalışan/bekleyen OpenCode görevleri, yanıt bekleyen sorular ve son 24 saatin kota/hata sayıları."""
    try:
        with _connect() as c:
            c.row_factory = sqlite3.Row
            tasks = [{'session': r['title'] or r['session_id'], 'status': r['status'],
                      'since': datetime.datetime.fromtimestamp(r['submitted']).isoformat(timespec='minutes')}
                     for r in c.execute("SELECT t.session_id, t.status, t.submitted, s.title FROM telegram_tasks t "
                                        "LEFT JOIN telegram_sessions s ON s.id=t.session_id WHERE t.status IN ('running','waiting')")]
            questions = c.execute("SELECT count(*) FROM telegram_questions WHERE status='waiting'").fetchone()[0]
            states = dict(c.execute('SELECT state, count(*) FROM calls WHERE ts>? GROUP BY state', (time.time() - 86400,)).fetchall())
        return {'available': True, 'tasks': tasks, 'waiting_questions': questions,
                'rate_limited_24h': states.get('RATE_LIMIT', 0) + states.get('LOCAL_BUDGET', 0),
                'errors_24h': sum(n for s, n in states.items() if s not in ('SUCCESS', 'RESERVED', 'RATE_LIMIT', 'LOCAL_BUDGET'))}
    except (OSError, sqlite3.Error):
        return {'available': False}


def telegram_ready():
    try:
        with _connect() as c:
            row = c.execute('SELECT verified, enabled FROM telegram_cfg WHERE id=1').fetchone()
        return bool(row and row[0] and row[1])
    except (OSError, sqlite3.Error):
        return False


def queue_telegram(text):
    """Merkezin mevcut kuyruğuna ekler; gönderimi merkezin kendi Telegram döngüsü yapar."""
    if not telegram_ready():
        return False
    with _connect('rw') as c:
        with c:
            c.execute('INSERT INTO telegram_outbox(text,created,question_id) VALUES(?,?,NULL)', (text[:3500], time.time()))
    return True
