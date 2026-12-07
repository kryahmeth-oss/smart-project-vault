# Kurulum ve kullanım

Arayüz ve kurulum sihirbazı ilk açılışta İngilizcedir. Türkçe için **Settings → Language / Dil → Türkçe → Save**,
sonra uygulamayı kapatıp açın. Aşağıdaki ekran ve düğme adları Türkçe arayüze göredir.

## Kurulum

1. Python yoksa: `winget install Python.Python.3.12`
2. Paketi kalıcı bir klasöre açın (sonradan taşırsanız kısayol, Windows görevi ve MCP kaydı yeniden oluşturulmalı).
3. `KURULUM.bat` çalıştırın.
   - Restic indirilemezse (vekil sunucu/çevrimdışı) <https://github.com/restic/restic/releases/tag/v0.20.0> adresinden
     `restic_0.20.0_windows_amd64.zip` indirip `.exe` dosyasını `spv_app.py` yanındaki `restic` klasörüne koyun.
4. İsteğe bağlı: `MASAUSTU_KISAYOLU.bat`.

## Kurulum sihirbazı

1. Bilgisayar adı.
2. Proje ana klasörü (her alt klasör bir proje) ve/veya kurgusal örnek projeler.
3. Restic yolu (kendiliğinden dolar).
4. Bulut: "Şimdi değil" (Not now), "YENİ arşiv" (Create a NEW encrypted archive; boş kovada, ilk bilgisayar) veya
   "MEVCUT arşivime bağlan" (Connect to my EXISTING archive; ek bilgisayar).

### Cloudflare R2

Bir kova ve o kovada nesne okuma/yazma yetkili R2 API anahtarı oluşturun. S3 adresi
(`https://<hesap-kimliği>.r2.cloudflarestorage.com`, sonunda `/` olmadan), kova adı, iki anahtar ve en az 12 karakterli
arşiv parolası girilir. Parolayı bilgisayarın dışında da saklayın.

## Günlük kullanım

| Ekran | Ne için |
|---|---|
| Ana ekran | Genel durum, öneriler, teslim tarihleri |
| Proje Radarı / Öncelikler | Tüm projeler ve sıralama gerekçesi |
| Proje Hafızası | Kaldığım yerden devam et, devam promptu |
| Uygulayıcılar | Claude Code / Codex CLI / OpenCode açma |
| Ayarlar | Klasörü yeniden tarama, örnekler, bağlantı bilgisi |

Projeye çift tıklayarak önem, aciliyet, teslim tarihi, görev, sorun ve kaynakları düzenlersiniz.

## Yedekleme

1. **Yedekleme planı**: "Öneriden yeni taslak" → projeleri seçip A (asgari), B (önerilen), C (tam) veya D (dışarıda).
2. **Seçim önizleme**: hangi dosyanın neden dahil olduğunu kontrol edin.
3. "Taslağı onayla".
4. **Yedekle / Geri yükle**: "R2 kullanımını ölç", sonra "Şifreli yedekle (R2)".
5. **Zamanlama**: sıklık (günlük / iş günleri / haftalık) ve saat → etkinleştir → "Windows görevini kur / güncelle".
   Sıklık veya saat değişince son adımı yineleyin.

Bağımlılık klasörleri (`node_modules`, `.venv` …) tüm profillerde hariçtir.

## Kapasite

**Kapasite** ekranında uyarı, koruma sınırı ve ücretsiz kota işaretini GB olarak belirleyin (varsayılan 8 / 9 / 10).
Hesabınızda başka kovalar varsa ekleyin. Güvenli üst tahmin koruma sınırına ulaşırsa yükleme başlamaz.

## Geri yükleme ve ikinci bilgisayar

- Aynı bilgisayar: **Yedekle / Geri yükle** → "Snapshotları listele" → **boş** klasöre geri yükle.
- Yeni bilgisayar: kurun, "MEVCUT arşivime bağlan" ile aynı bilgileri girin; **Cihazlar ve eşitleme** → "Arşivi listele" →
  geri yükle → "Yerel klasör seç".

Proje hafızası diğer bilgisayara "Şimdi eşitle" (veya uygulama açıkken otomatik eşitleme) ile ulaşır.

## Uygulayıcılar, MCP ve komut satırı

- `SPV_MCP_BAGLA.bat`: `mcp` paketini kurar ve `smart_project_vault_community` adıyla Claude Code / Codex CLI'ye kaydeder.
- `python spv_cli.py --help`: görev, ara kayıt ve oturum kaydı. Protokol: `SPV_PROJECT_PROTOCOL_V1.md`.
  `SPV_KAYIT_TALIMATI_SABLONU.md` uygulayıcı talimatlarına eklenecek şablondur.

## İsteğe bağlı entegrasyonlar

`ARYA_BAGLA.bat` ve `AJAN_BAGLA.bat`, bu projeye **dahil olmayan** iki ayrı uygulamayı (sesli asistan ve Telegram botlu
ajan merkezi) yamalar; beklenen yapı yoksa dosya değiştirmez. Kendi entegrasyonunuz için giriş noktası
`spv_bridge.py ask` komutudur (standart girdiden JSON).

## Kaldırma

1. **Zamanlama** → "Windows görevini kaldır".
2. `claude mcp remove --scope user smart_project_vault_community` / `codex mcp remove smart_project_vault_community`
3. Masaüstü kısayolunu ve program klasörünü silin.
4. `%LOCALAPPDATA%\SmartProjectVaultCommunity` klasörünü yalnız yerel hafıza ve kayıtlı bağlantıya ihtiyacınız
   kalmadıysa silin. Bulut arşivine dokunulmaz.
