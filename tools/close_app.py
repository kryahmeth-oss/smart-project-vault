"""Yalnız bu uygulamanın penceresine kibar kapatma isteği gönderir (başka süreçlere dokunmaz, süreç sonlandırmaz)."""
import os, sys, ctypes
from ctypes import wintypes
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spv import paths, APP_TITLE
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spv.i18n import tr  # noqa: E402

if os.name != 'nt':
    raise SystemExit(tr('Yalnız Windows'))
try:
    pid = int((paths.STATE / 'window.pid').read_text(encoding='ascii').strip())
except (OSError, ValueError):
    raise SystemExit(tr('SPV Community penceresi bulunamadı.'))
u = ctypes.WinDLL('user32', use_last_error=True)
u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
u.FindWindowW.restype = wintypes.HWND
u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
hwnd = u.FindWindowW(None, APP_TITLE)
actual = wintypes.DWORD()
if hwnd and u.GetWindowThreadProcessId(hwnd, ctypes.byref(actual)) and actual.value == pid:
    u.PostMessageW(hwnd, 0x0010, 0, 0)
    print(tr('Kapatma istendi. Süren yedekleme/geri yükleme varsa pencere kapanmaz.'))
else:
    print(tr('Eşleşen SPV Community penceresi bulunamadı. Hiçbir süreç durdurulmadı.'))
