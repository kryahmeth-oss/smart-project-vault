"""Adlandırılmış Windows mutex'leri: tek uygulama penceresi ve aynı anda tek yedekleme/geri yükleme."""
import os, ctypes, contextlib

BACKUP_LOCK = r'Local\SmartProjectVaultCommunity'
APP_LOCK = r'Local\SmartProjectVaultCommunityApp'


class BackupBusy(RuntimeError):
    pass


def acquire(name):
    if os.name != 'nt':
        return 'posix'
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    k.CreateMutexW.restype = wintypes.HANDLE
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    ctypes.set_last_error(0)
    h = k.CreateMutexW(None, False, name)
    err = ctypes.get_last_error()
    if not h:
        raise ctypes.WinError(err)
    if err == 183:          # ERROR_ALREADY_EXISTS → başka süreç tutuyor
        k.CloseHandle(h)
        return None
    return h


def release(h):
    if h and h != 'posix' and os.name == 'nt':
        from ctypes import wintypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle(h)


@contextlib.contextmanager
def exclusive_backup():
    h = acquire(BACKUP_LOCK)
    if h is None:
        raise BackupBusy('Başka bir Smart Project Vault örneği yedekleme kilidini tutuyor.')
    try:
        yield
    finally:
        release(h)
