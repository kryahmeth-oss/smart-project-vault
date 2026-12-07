# SPV kayıt talimatı (görev metninin sonuna ekleyin; <...> alanlarını doldurun)

Bu çalışma SPV Protocol 1.0 ile kaydedilir.
Proje: "<PROJE ADI>" · Klasör: <PROJE KLASÖRÜ> · Uygulayıcı: <claude|codex|opencode>
Araç: `python "<SPV KLASÖRÜ>\spv_cli.py"` (veya SPV MCP araçları)

1. Başlamadan: `show --project "<PROJE ADI>"` ile durumu oku. Kayıt yoksa bir kez:
   `init --name "<PROJE ADI>" --dir "<PROJE KLASÖRÜ>"`
2. Oturum: `SPV_SESSION` verilmişse onu kullan; yoksa `session-start --project ... --agent ... --goal "..."`
3. Yeni görev: `task-add --project ... --id T1 --title "..." --weight 1 --acceptance "..."`
   Mevcut görevlerin kimliğini ve ağırlığını değiştirme.
4. Durum: `task --project ... --id T1 --status in_progress|implemented|blocked|failed`
5. Test: `run-test --project ... --task T1 -- <komut>`. Çalıştırmadığın testi geçmiş sayma;
   kullanıcı adına doğrulama verme.
6. Her önemli aşamada ve kota azalırken:
   `checkpoint --project ... --session ... --summary "..." --files ... --next "..."`
7. Başarısız yöntemi `fail --project ... --attempt "..." --why "..."` ile,
   teknik kararı `decision --project ... --text "..." --reason "..."` ile yaz.
8. Bitirirken: `session-end --project ... --session ... --summary "..." --outcome completed|interrupted|failed --next "..."`
9. Parola, anahtar, token kaydetme.
10. Sonuç raporu: Yapılan / Doğrulanan / Doğrulanmayan / Açık sorun / Sıradaki adım.
