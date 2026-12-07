"""Cihaz kimliği. Kimlik durum klasöründeki device.json'da tutulur; cihaz adı DB 'device' ayarıdır."""
import json, os, uuid, socket
from . import paths


def _file():
    return paths.STATE / 'device.json'


def current_id():
    """Kayıtlı kimlik; yoksa None (okuma sırasında dosya oluşturmaz)."""
    try:
        return json.loads(_file().read_text(encoding='utf-8'))['device_id']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def ensure_id():
    did = current_id()
    if did:
        return did
    paths.STATE.mkdir(parents=True, exist_ok=True)
    did = 'dev-' + uuid.uuid4().hex[:12]
    try:
        fd = os.open(_file(), os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    except FileExistsError:
        did2 = current_id()
        if did2:
            return did2
        fd = os.open(_file(), os.O_WRONLY | os.O_TRUNC)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump({'device_id': did}, f)
    return did


def name(db):
    return db.setting('device') or socket.gethostname()
