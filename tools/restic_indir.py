"""Resmî Restic 0.20.0 (Windows 64-bit) sürümünü GitHub'dan indirir, SHA-256 doğrular ve restic/ klasörüne çıkarır.

Restic bu pakete dahil edilmez; BSD 2-Clause lisanslıdır: https://github.com/restic/restic/blob/master/LICENSE
"""
import hashlib, io, sys, urllib.request, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spv import paths  # noqa: E402
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spv.i18n import tr  # noqa: E402

NAME = 'restic_0.20.0_windows_amd64'
URL = f'https://github.com/restic/restic/releases/download/v0.20.0/{NAME}.zip'
SHA256 = 'bba9061c3dce081701ab353ec8cb73a78be73b71a538aad560f2d1067602b7fe'   # resmî SHA256SUMS


def main():
    if paths.find_restic():
        print(tr('Restic zaten mevcut:'), paths.find_restic())
        return 0
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass
    print(tr('Restic indiriliyor:'), URL)
    try:
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read(200_000_000)
        if hashlib.sha256(data).hexdigest() != SHA256:
            print(tr('HATA: SHA-256 uyuşmuyor; dosya kullanılmadı.'))
            return 1
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            program = archive.read(NAME + '.exe')
        target = paths.APP_DIR / 'restic'
        target.mkdir(exist_ok=True)
        temp = target / (NAME + '.tmp')
        temp.write_bytes(program)
        temp.replace(target / (NAME + '.exe'))
    except (OSError, KeyError, zipfile.BadZipFile) as e:
        print(tr('HATA: Restic indirilemedi:'), e)
        return 1
    print(tr('Restic hazır:'), target / (NAME + '.exe'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
