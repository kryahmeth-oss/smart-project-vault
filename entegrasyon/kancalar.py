"""ARYA ve Akıllı Ajan Merkezi bağlantılarını kurar / kaldırır. Değiştirilen dosya önce yedeklenir, eklenen bölümler
işaretlidir ve --kaldir ile yalnız o bölümler geri alınır. Derleme hatası olursa dosya eski haline döner.

  python kancalar.py arya "D:\\...\\ARYA klasörü" [--kaldir]
  python kancalar.py ajan "D:\\...\\AJAN_MERKEZI_KLASORU" --merkez-db "...\\merkez.sqlite3" [--kaldir]
"""
import argparse, datetime, json, os, py_compile, re, shutil, sys, tempfile
from pathlib import Path
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spv.i18n import tr, trf  # noqa: E402

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
from spv import ajanmerkezi  # noqa: E402
BEGIN, END = '# >>> SPV-BAGLANTI', '# <<< SPV-BAGLANTI'
BLOCK_RE = re.compile(r'^[ \t]*' + re.escape(BEGIN) + r'.*?^[ \t]*' + re.escape(END) + r'[^\n]*\n', re.M | re.S)


def python_exe():
    exe = APP / '.venv' / 'Scripts' / 'python.exe'
    return str(exe if exe.is_file() else Path(sys.executable).with_name('python.exe'))


def block(lines, indent=''):
    return ''.join(indent + line + '\n' for line in [BEGIN, *lines, END])


def backup(root, files):
    folder = root / f'YEDEK_SPV_{datetime.datetime.now():%Y%m%d_%H%M%S}'
    folder.mkdir()
    for f in files:
        shutil.copy2(f, folder / f.name)
    return folder


def write_checked(path, text):
    """Yeni metni yalnız derlenebiliyorsa yazar (satır sonu biçimi korunur)."""
    raw = path.read_bytes()
    if b'\r\n' in raw:
        text = text.replace('\n', '\r\n')
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / path.name
        probe.write_bytes(text.encode('utf-8'))
        py_compile.compile(str(probe), cfile=str(probe) + 'c', doraise=True)
    temp = path.with_suffix('.spvtmp')
    temp.write_bytes(text.encode('utf-8'))
    os.replace(temp, path)


def read(path):
    return path.read_bytes().decode('utf-8-sig').replace('\r\n', '\n')


def insert_before(text, anchor, addition):
    if text.count(anchor) != 1:
        raise RuntimeError(trf('Beklenen satır bulunamadı veya birden fazla: {!r}. Dosya değiştirilmedi.', anchor.strip()))
    return text.replace(anchor, addition + anchor)


def arya(root, remove=False):
    target = root / 'asistan' / 'yonetici.py'
    if not target.is_file():
        raise RuntimeError(trf('ARYA bulunamadı: {}', target))
    text = read(target)
    module, config = target.with_name('spv_arac.py'), target.with_name('spv_arac.json')
    if remove:
        if BLOCK_RE.search(text):
            backup(root, [target])
            write_checked(target, BLOCK_RE.sub('', text))
        module.unlink(missing_ok=True)
        config.unlink(missing_ok=True)
        return tr('ARYA SPV bağlantısı kaldırıldı.')
    if not re.search(r'^class Yonetici\b', text, re.M) or 'def metni_isle(' not in text or not re.search(r'^class Yanit\b', text, re.M):
        raise RuntimeError(tr('Bu ARYA sürümünde beklenen Yonetici.metni_isle / Yanit yapısı yok; dosya değiştirilmedi.'))
    saved = backup(root, [target])
    shutil.copy2(HERE / 'arya' / 'spv_arac.py', module)
    config.write_text(json.dumps({'python': python_exe(), 'bridge': str(APP / 'spv_bridge.py')}, ensure_ascii=False), encoding='utf-8')
    if BEGIN not in text:
        if not text.endswith('\n'):
            text += '\n'
        text += block(['try:', '    from .spv_arac import bagla as _spv_bagla', '    _spv_bagla(Yonetici, Yanit)',
                       'except Exception:', '    logging.getLogger("arya.spv").exception("SPV bağlantısı yüklenemedi")'])
        write_checked(target, text)
    return trf('ARYA SPV bağlantısı kuruldu. Yedek: {}\nARYA yeniden başlatılınca etkin olur.', saved)


def ajan(root, remove=False, merkez_db=None):
    target = root / 'telegram_notify.py'
    if not target.is_file():
        raise RuntimeError(trf('Akıllı Ajan Merkezi bulunamadı: {}', target))
    text = read(target)
    module, config = root / 'spv_baglanti.py', root / 'spv_baglanti.json'
    if remove:
        if BLOCK_RE.search(text):
            backup(root, [target])
            write_checked(target, BLOCK_RE.sub('', text))
        module.unlink(missing_ok=True)
        config.unlink(missing_ok=True)
        ajanmerkezi.config_file().unlink(missing_ok=True)
        return tr('Ajan Merkezi SPV bağlantısı kaldırıldı. Panel yeniden başlatılmalı.')
    if not merkez_db or not Path(merkez_db).is_file():
        raise RuntimeError(tr('Ajan Merkezi veritabanı dosyasını --merkez-db ile belirtin; dosya değiştirilmedi.'))
    new = text
    if BEGIN not in text:
        new = insert_before(new, "        self._task_updates(bridge); self.flush_outbox()\n", block([
            'try:', '    from spv_baglanti import bildirim_kontrol', '    bildirim_kontrol(self.store.path)',
            'except Exception: pass'], ' ' * 8))
        # /spv dalı, düz metin yanıtı dalından önce
        anchor = "            elif text and not text.startswith('/'):\n"
        if new.count(anchor) != 1:
            raise RuntimeError(tr('Telegram komut dalı bulunamadı; dosya değiştirilmedi.'))
        branch = (f"            {BEGIN}\n"
                  "            elif command=='spv':\n"
                  "                try:\n"
                  "                    from spv_baglanti import yanitla\n"
                  "                    body=yanitla(text)\n"
                  "                except Exception: body='SPV bağlantısı şu anda kullanılamıyor.'\n"
                  f"            {END}\n")
        new = new.replace(anchor, branch + anchor)
    saved = backup(root, [target])
    shutil.copy2(HERE / 'ajan_merkezi' / 'spv_baglanti.py', module)
    db = Path(merkez_db).resolve()
    ajanmerkezi.config_file().parent.mkdir(parents=True, exist_ok=True)
    ajanmerkezi.config_file().write_text(json.dumps({'db': str(db)}, ensure_ascii=False), encoding='utf-8')
    config.write_text(json.dumps({'python': python_exe(), 'bridge': str(APP / 'spv_bridge.py'), 'merkez_db': str(db)}, ensure_ascii=False), encoding='utf-8')
    if new != text:
        write_checked(target, new)
    return trf('Ajan Merkezi SPV bağlantısı kuruldu. Yedek: {}\nPanel yeniden başlatılınca etkin olur. Telefondan: /spv yardım', saved)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('hedef', choices=['arya', 'ajan'])
    p.add_argument('klasor', type=Path)
    p.add_argument('--kaldir', action='store_true')
    p.add_argument('--merkez-db', type=Path)
    a = p.parse_args()
    try:
        extra = {'merkez_db': a.merkez_db} if a.hedef == 'ajan' else {}
        print({'arya': arya, 'ajan': ajan}[a.hedef](a.klasor.resolve(), a.kaldir, **extra))
    except (RuntimeError, OSError, py_compile.PyCompileError) as e:
        sys.exit('HATA: ' + str(e))


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    main()
