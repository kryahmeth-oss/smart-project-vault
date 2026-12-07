"""Akıllı Ajan Merkezi → Smart Project Vault. Yalnız tanımlı SPV köprü komutlarını çalıştırır; Telegram metni
hiçbir zaman komut satırına konmaz (standart girdiyle veri olarak gider). Telegram kanalı salt okunurdur."""
import json, subprocess, threading, time
from pathlib import Path

CONFIG = Path(__file__).with_name('spv_baglanti.json')
ARALIK = 120
_context = {}
_last_check = 0.0
_lock = threading.Lock()


def _config():
    return json.loads(CONFIG.read_text(encoding='utf-8'))


def yanitla(text):
    global _context
    cfg = _config()
    soru = text.strip().lstrip('/')[:500]
    istek = json.dumps({'text': soru, 'channel': 'telegram', 'context': _context}, ensure_ascii=False)
    p = subprocess.run([cfg['python'], cfg['bridge'], 'ask'], input=istek.encode('utf-8'), capture_output=True, timeout=45,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if p.returncode:
        return 'SPV sorgusu yanıt veremedi.'
    r = json.loads(p.stdout.decode('utf-8'))
    _context = r.get('context') or {}
    return (r.get('text') or 'Kayıt yok.')[:3500]


def bildirim_kontrol(store_path):
    """En çok iki dakikada bir bildirim denetimini arka planda başlatır; yalnız gerçek merkez veritabanı için."""
    global _last_check
    with _lock:
        if time.time() - _last_check < ARALIK:
            return
        cfg = _config()
        if Path(store_path).resolve() != Path(cfg['merkez_db']).resolve():
            return
        _last_check = time.time()
    subprocess.Popen([cfg['python'], cfg['bridge'], 'notify'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
