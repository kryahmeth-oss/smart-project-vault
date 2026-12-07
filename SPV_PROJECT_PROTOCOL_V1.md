# SPV Project Protocol V1.0

Claude, Codex, OpenCode ve gelecekteki uygulayıcıların aynı projede aralıklı çalışırken ortak kullandığı, uygulayıcıdan bağımsız proje kayıt standardı. Ücretli API veya abonelik gerektirmez.

## 1. Konum

| Kayıt | Konum | Ne zaman |
|---|---|---|
| Merkezi kayıt (varsayılan) | `%LOCALAPPDATA%\SmartProjectVaultCommunity\projects\<project_id>\` | Her proje — proje klasörüne hiçbir şey yazılmaz |
| Klasör kaydı (isteğe bağlı) | `<proje kökü>\.project_vault\` | Yalnız kullanıcı etkinleştirirse (`init --enable-folder`) |

İkisi etkinse aynı olay her ikisine aynı `event_id` ile yazılır; tekrarlar otomatik ayıklanır. Mevcut projelere toplu `.project_vault` yazılmaz.

## 2. Dosyalar

| Dosya | Rol | Şema |
|---|---|---|
| `project.json` | Kimlik, amaç, hedefler, neden başlatıldı | `schemas/project.schema.json` |
| `history.jsonl` | **Tek gerçek kaynak.** Yalnız-ekleme olay günlüğü (satır başına bir JSON) | `schemas/event.schema.json` |
| `roadmap.json` | Görevler (kimlik, ağırlık, kabul kriteri, durum, kanıtlar) + kapsam değişiklikleri | `schemas/roadmap.schema.json` |
| `progress.json` | Üç ilerleme göstergesi, manuel tahmin, durum, sıradaki görev, son oturum | `schemas/progress.schema.json` |
| `issues.json` | Açık/çözülmüş sorunlar | `schemas/issues.schema.json` |
| `handover.md` | Otomatik devir teslim özeti | — |

`roadmap/progress/issues/handover` her olaydan sonra `history.jsonl`'dan **yeniden türetilir**; elle düzenlenmez.

## 3. Olay kaydı

Her satır: `schema` (`spv.event/1.0`), `event_id` (içerikten SHA-256 → aynı kayıt iki kez yazılamaz), `project_id`, `time` (ISO 8601, saat dilimli), `type`, `agent`, `session_id`, `task_id`, `data`.

Olay türleri: `project_init, session_start, checkpoint, session_end, task_add, task_update, task_status, test_result, user_verification, issue_open, issue_update, decision, failed_attempt, files_changed, note, version_mark, scope_change, status_change`.

Yazma güvenliği: süreçler arası dosya kilidi (`.lock`, Windows `msvcrt`) + `fsync`; görünümler geçici dosyaya yazılıp `os.replace` ile atomik değiştirilir. Yarım yazılmış satır okunurken atlanır. 4 süreçle eşzamanlı 100 yazma testi bozulmasız geçti.

## 4. Görev durumları

`planned, in_progress, implemented, verified, blocked, failed, reopened, cancelled`

- Uygulayıcının yazdığı `verified` yalnız **iddia** olarak kaydedilir (`claimed_verified`) ve görev `implemented` kalır.
- Görev ancak **bağımsız kanıtla** `verified` olur: `spv_cli.py run-test` (testi SPV çalıştırır, çıkış kodu + çıktı özeti kaydedilir), kullanıcı doğrulaması (arayüz veya etkileşimli `verify`) veya kabul kontrolü.
- Kanıt, görevin son yeniden açılışından **sonra** alınmış olmalıdır.
- `critical`/`high` önemli sorun ilgili görevleri `reopened` yapar → doğrulanmış ilerleme düşer.

## 5. İlerleme göstergeleri

| Gösterge | Hesap |
|---|---|
| Geliştirme | (uygulandı + doğrulandı) ağırlık ÷ toplam ağırlık (iptaller hariç) |
| Doğrulanmış | bağımsız kanıtlı ağırlık ÷ toplam ağırlık |
| Kullanıma hazırlık | min(doğrulanmış, teslim koşulu `gate` görevlerinin doğrulanmış oranı); açık kritik sorun → en fazla %25; açık yüksek sorun → ×0,8 |

Görev planı yoksa üçü de **bilinmiyor**. Manuel yüzde (`progress --manual`) ayrı saklanır ve "kanıta dayalı değil" diye gösterilir. Beklemede olmak ilerlemeyi düşürmez. Yeni görev / ağırlık değişikliği `scope_changes` tarihçesine yazılır.

## 6. Oturumlar ve kesinti

`session-start` → anlamlı her aşamada `checkpoint` → `session-end --outcome completed|interrupted|failed`. Kapatılmamış oturum **tamamlandı sayılmaz**; devam promptu bunu açıkça belirtir. Kota kesintisinde son `checkpoint` korunur.

## 7. Komut satırı (`spv_cli.py`)

```
init --name N [--dir D --enable-folder] [--description --goals --why]
session-start --project N --agent A [--goal]        → session_id
checkpoint --project N --session S --summary "…" [--files …] [--next "…"] [--remaining saat]
session-end --project N --session S --summary "…" --outcome completed|interrupted|failed [--active-minutes m]
task-add --project N --id T --title "…" --weight w --acceptance "…" [--gate] [--phase]
task --project N --id T --status <durum> [--note]
run-test --project N --task T --version V -- <komut …>   (BAĞIMSIZ kanıt)
test --project N --task T --name "…" --result pass|fail   (uygulayıcı beyanı)
verify --project N --task T                               (yalnız etkileşimli terminalde, kullanıcı)
issue --project N --id I --title "…" --severity critical|high|medium|low [--tasks T1 T2]
issue-update --project N --id I --status resolved
decision --text "…" --reason "…"     fail --attempt "…" --why "…"
files --files a b     note --text "…"     version --kind last_working|live|… --label "…" [--path]
status --set planning|active|to_continue|waiting_quota|waiting_approval|testing|critical|on_hold|done|archived
progress --manual 60 --note "…"      handover     show     prompt --target claude|codex|opencode
```
`--project` yerine `SPV_PROJECT`, `--agent` yerine `SPV_AGENT`, `--session` yerine `SPV_SESSION` ortam değişkenleri kullanılabilir (Agent Bridge bunları ayarlar).

## 8. Gizlilik

Devir teslim ve devam promptlarında anahtar/parola/token kalıpları (`api_key=…`, `sk-…`, `ghp_…`, `AKIA…`, uzun hex) otomatik `[GİZLİ]` yapılır. Gizli bilgileri kayda yazmayın.

## 9. MCP

`spv/mcp_adapter.py` aynı işlemleri MCP araçları olarak sunar (`spv_status, spv_checkpoint, spv_task_status, spv_record_failure, spv_continue_prompt`). Hiçbir istemciye otomatik kaydedilmez; Akıllı Ajan Merkezi değiştirilmez.
