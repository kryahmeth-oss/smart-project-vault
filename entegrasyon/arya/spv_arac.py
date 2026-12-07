"""ARYA ↔ Smart Project Vault araç paketi. ARYA'nın asistan/ klasörüne kurulur.

SPV ayrı süreçte çalışır (spv_bridge.py). Yalnız proje/SPV ile ilgili cümleler yakalanır; diğer her şey ARYA'nın kendi
akışına gider. Yanıtlar 'kisisel' kategorisindedir (yerel kadın sesiyle okunur, bulut sesine gitmez) ve yakalanan
cümle bulut anlama motoruna gönderilmez.
"""
import json
import logging
import re
import subprocess
from pathlib import Path

log = logging.getLogger("arya.spv")
AYAR = Path(__file__).with_name("spv_arac.json")
_SADE = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})
ILGILI = re.compile(r"proje|\bspv\b|devam prompt|bulut.*(kapasite|alan)|yedek(len|le\b|ler)|gorev\w* ?tamamlanma|"
                    r"tamamlanma\w* gorev|nerede kalmistik|(claude|codex|opencode) (ile|icin)")


def _sade(metin):
    return (metin or "").replace("İ", "i").replace("I", "ı").lower().translate(_SADE)


def sor(metin, kanal, baglam):
    """SPV köprüsüne sorar. Döner: yanıt sözlüğü ya da None (SPV'ye ulaşılamadı)."""
    try:
        ayar = json.loads(AYAR.read_text("utf-8"))
        istek = json.dumps({"text": metin, "channel": kanal, "context": baglam}, ensure_ascii=False)
        p = subprocess.run([ayar["python"], ayar["bridge"], "ask"], input=istek.encode("utf-8"), capture_output=True,
                           timeout=45, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if p.returncode:
            log.warning("SPV köprüsü hata kodu %s", p.returncode)
            return None
        return json.loads(p.stdout.decode("utf-8"))
    except Exception:
        log.warning("SPV köprüsüne ulaşılamadı", exc_info=True)
        return None


def bagla(Yonetici, Yanit):
    """Yonetici.metni_isle önüne SPV katmanını ekler (bir kez)."""
    if getattr(Yonetici, "_spv_bagli", False):
        return
    asil = Yonetici.metni_isle

    def metni_isle(self, metin, kanal="ses"):
        baglam = getattr(self, "_spv_baglam", {})
        onay = (baglam.get("pending") or {}).get("channel") == kanal
        diyalog = getattr(self, "diyalog", None)
        arya_bekliyor = bool(getattr(self, "bekleyen", None) or getattr(diyalog, "bekleyen", None))
        if onay or (not arya_bekliyor and ILGILI.search(_sade(metin))):
            r = sor(metin, kanal, baglam)
            if r is not None:
                self._spv_baglam = r.get("context") or {}
                if r.get("handled"):
                    return Yanit(r.get("text") or "", takip=bool(self._spv_baglam.get("pending")), kategori="kisisel",
                                 motor="Smart Project Vault")
        return asil(self, metin, kanal)

    Yonetici.metni_isle = metni_isle
    Yonetici._spv_bagli = True
