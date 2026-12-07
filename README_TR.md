# Smart Project Vault — Community Edition

Projelerinizi tek yerde takip eden, nerede kaldığınızı hatırlayan ve **kendi** Cloudflare R2 hesabınıza **şifreli**
yedekleyen ücretsiz, yerel çalışan bir Windows uygulaması.

[English README](README.md)

> Arayüz **İngilizce** (varsayılan) ve **Türkçe** kullanılabilir. Türkçe için: **Settings → Language / Dil → Türkçe →
> Save**, ardından uygulamayı kapatıp yeniden açın.

## Ne işe yarar

- **Tüm projeler tek ekranda.** Bir ana klasör seçin; her alt klasör boyut ve dosya bilgisiyle bir proje olur.
- **Kaldığınız yerden devam.** Görevler, oturumlar, kararlar, başarısız denemeler ve sıradaki adım saklanır.
- **Dürüst ilerleme.** Geliştirme, doğrulanmış ve hazırlık yüzdeleri ayrıdır. Yapay zekâ uygulayıcısının "doğruladım"
  demesi doğrulama sayılmaz.
- **Uygulayıcı değiştirme.** Claude Code, Codex CLI veya OpenCode'u proje klasöründe hazır devam promptuyla açar
  (uygulayıcılar ayrıca kurulur).
- **Bulut ve anahtarlar sizin.** Yedekler yüklenmeden önce Restic ile şifrelenir. Aracı sunucu ve telemetri yoktur.
- **Güvenlik sınırları.** Hangi dosyanın neden dahil olduğunu görürsünüz, yedek bu listeyle karşılaştırılır, belirlediğiniz
  kapasite sınırında yükleme durur.

## Özellikler

Klasör tarama ve envanter · Proje Radarı · akıllı önceliklendirme · proje hafızası · görev ve sorun takibi · komut satırı
kayıt aracı (`spv_cli.py`) · 8 MCP aracı · A/B/C/D seçim profilleri ve önizleme · onaylı plan · günlük / iş günleri /
haftalık otomatik yedek · boş klasöre geri yükleme · kullanıcı tanımlı kapasite sınırları · cihazlar arası şifreli proje
hafızası eşitlemesi.

## Gereksinimler

Windows 10/11 · Python 3.10+ (Tkinter ile; 3.12 ile denendi) · bulut yedeği için kendi Cloudflare R2 kovanız ve API
anahtarınız (ücretlendirme Cloudflare'e aittir). Bulut hesabı olmadan proje takibi çalışır.

## Hızlı başlangıç

1. ZIP'i bir klasöre açın.
2. `KURULUM.bat` — sanal ortam, bağımlılıklar, resmî Restic 0.20.0 indirmesi (SHA-256 kontrollü) ve kurulum sihirbazı.
3. Sihirbazda proje ana klasörünüzü seçin veya kurgusal örnek projeleri yükleyin. Bulut ayarı isteğe bağlıdır.
4. `BASLAT.bat` ile açın, `KAPAT.bat` ile kapatın.

Ayrıntı: [docs/KURULUM_VE_KULLANIM.md](docs/KURULUM_VE_KULLANIM.md)

## Bilinen sınırlar

- Yalnız Windows.
- Dil değişikliği uygulama yeniden açılınca geçerli olur. Daha önce yazılmış kayıtlar (hafıza, notlar, örnek görevler)
  yazıldıkları dilde kalır; proje adlarınız ve kayıtlarınız hiçbir zaman çevrilmez.
- Proje protokolü belgesi, uygulayıcı talimat şablonu ve isteğe bağlı entegrasyon parçalarındaki birkaç ileti yalnız
  Türkçedir.
- Bulut olarak yalnız Cloudflare R2.
- Arşivden hiçbir şey silinmez (saklama süresi/budama yok); kapasite yönetimi uyarır ve engeller.
- Otomatik yedek onaylı plan ve Windows görevi ister; yalnız oturumunuz açıkken çalışır.
- Otomatik eşitleme yalnız uygulama açıkken çalışır. Proje **dosyaları** eşitlenmez.
- Telegram ve ARYA parçaları **pakete dahil olmayan ayrı uygulamalar için isteğe bağlı bağlantı altyapısıdır**; tek
  başlarına bir şey yapmaz.
- Gizli dosyalar yalnız ad desenine göre dışlanır; ilk yedekten önce önizlemeyi kontrol edin ([SECURITY.md](SECURITY.md)).
- Kod imzası ve otomatik güncelleme yoktur.

## Verileriniz

Ayarlar ve proje hafızası `%LOCALAPPDATA%\SmartProjectVaultCommunity` klasöründedir. Bulut bilgileri Windows DPAPI ile
kullanıcınıza şifrelenir. **Arşiv parolasını kaybederseniz yedekler açılamaz.**

## Lisans

Lisans MIT'dir ([LICENSE](LICENSE)). Üçüncü taraf bileşenler kendi lisanslarını korur: boto3 (Apache-2.0),
pywin32 (PSF benzeri), truststore (MIT), MCP Python SDK (MIT, isteğe bağlı), Restic (BSD-2-Clause, ayrıca indirilir).
