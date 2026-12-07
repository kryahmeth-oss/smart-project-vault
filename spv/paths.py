"""Konumlar. Kişisel yollar koda gömülmez; ortam değişkenlerinden ve uygulama klasöründen türetilir."""
import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
LOCAL = Path(os.environ.get('LOCALAPPDATA', str(Path.home())))
STATE = Path(os.environ.get('SPV_COMMUNITY_STATE_DIR') or (LOCAL / 'SmartProjectVaultCommunity'))
DB_PATH = STATE / 'spv.sqlite3'
CENTRAL = STATE / 'projects'          # merkezi SPV protokol kayıtları (proje klasörüne yazılmaz)
STAGING = STATE / 'staging'           # SQLite tutarlı kopyaları, files-from listeleri
LOGS = STATE / 'logs'
ASSETS = APP_DIR / 'assets'
SCHEMAS = APP_DIR / 'schemas'


def ensure():
    for p in (STATE, CENTRAL, STAGING, LOGS):
        p.mkdir(parents=True, exist_ok=True)
    return STATE


def long_path(p):
    """Windows uzun yol öneki (\\\\?\\) — 260+ karakterli yollar için."""
    s = str(Path(p).resolve()) if not str(p).startswith('\\\\?\\') else str(p)
    if os.name == 'nt' and not s.startswith('\\\\?\\'):
        s = '\\\\?\\UNC\\' + s[2:] if s.startswith('\\\\') else '\\\\?\\' + s
    return s


def find_restic():
    """Uygulama klasöründeki restic/ alt klasörü (KURULUM.bat buraya indirir)."""
    base = APP_DIR / 'restic'
    if base.is_dir():
        for f in sorted(base.glob('restic*.exe'), reverse=True):
            return str(f)
    return ''
