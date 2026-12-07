"""İstatistikler, Ayarlar, İşlem geçmişi."""
import os, json, socket, datetime, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog, simpledialog
from .. import radar, paths, protocol, scan, sample
from .theme import C, F, Scroll, card, lbl, tree, human, autowrap
from .pages_projects import Page
from .. import i18n
from ..i18n import tr, trf, msg as loc


class Insights(Page):
    title = tr('Project Insights — çalışma istatistikleri')

    def build(self, f):
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=22)
        self.proj = tk.StringVar()
        self.cb = ttk.Combobox(bar, textvariable=self.proj, state='readonly', width=60)
        self.cb.pack(side='left')
        self.cb.bind('<<ComboboxSelected>>', lambda e: self.render())
        ttk.Button(bar, text=tr('Kota olayı kaydet…'), command=self.quota).pack(side='left', padx=6)
        self.sc = Scroll(f)
        self.sc.pack(fill='both', expand=True, padx=14, pady=6)
        self.map = {}

    def refresh(self, **kw):
        self.map = {p['name']: p['project_id'] for p in self.db.projects()}
        self.cb.configure(values=list(self.map))
        if not self.proj.get():
            last = self.db.one('SELECT p.name FROM events e JOIN projects p USING(project_id) ORDER BY e.time DESC LIMIT 1')
            self.proj.set(last['name'] if last else (list(self.map) or [''])[0])
        self.render()

    def render(self):
        b = self.sc.body
        for w in b.winfo_children():
            w.destroy()
        pid = self.map.get(self.proj.get())
        if not pid:
            return
        i = radar.insights(self.db, pid)
        k = card(b, bg=C['em2'])
        k.pack(fill='x', padx=6, pady=6)
        rows = [(tr('Projenin yaşı'), trf('{} gün', i['age_days']) if i['age_days'] is not None else tr('bilinmiyor')), (tr('Son çalışma'), i['last_work'] or tr('bilinmiyor')),
                (tr('Geliştirme oturumu'), trf('{} ({} kapatılmamış)', i['sessions'], i['sessions_open'])),
                (tr('Ölçülebilen aktif çalışma süresi'), f"{i['active_time_h']} saat" if i['active_time_h'] is not None else i['active_time_note']),
                (tr('Oturum açık kalma süresi'), (trf('{} saat — ', i['wall_time_h']) if i['wall_time_h'] is not None else tr('bilinmiyor — ')) + i['wall_note']),
                (tr('Uygulayıcı dağılımı (oturum)'), ', '.join(f'{a}: {n}' for a, n in i['agents'].items()) or tr('kayıt yok')),
                (tr('Doğrulanmış / doğrulanmamış görev'), f"{i['tasks_verified']} / {i['tasks_implemented']}"), (tr('Yeniden açılan görev olayı'), i['tasks_reopened']),
                (tr('Çözülmüş / açık hata'), f"{i['issues_resolved']} / {i['issues_open']}")]
        for r, (a, v) in enumerate(rows):
            lbl(k, a, F['small'], C['ink2'], C['em2']).grid(row=r, column=0, sticky='w')
            lbl(k, str(v), F['bold'], bg=C['em2']).grid(row=r, column=1, sticky='w', padx=14)
        c = card(b)
        c.pack(fill='x', padx=6, pady=6)
        lbl(c, tr('İlerleme değişimi (geliştirme / doğrulanmış / hazırlık)'), F['h3'], bg=C['white']).pack(anchor='w')
        cv = tk.Canvas(c, height=228, bg='white', highlightthickness=0)
        cv.pack(fill='x')
        hist = i['progress_history']

        def draw(e=None):
            cv.delete('all')
            w = max(cv.winfo_width(), 300)
            L, R, T, B = 50, w - 20, 15, 175
            for p in (0, 25, 50, 75, 100):
                y = B - (B - T) * p / 100
                cv.create_line(L, y, R, y, fill=C['gr2'])
                cv.create_text(L - 6, y, text=i18n.pct(str(p)), anchor='e', font=F['small'], fill=C['muted'])
            if not hist:
                cv.create_text(w / 2, 95, text=tr('İlerleme geçmişi yok (görev planı tanımlanınca oluşur).'), fill=C['muted'], font=F['base'])
                return
            for idx, (key, col, nm) in enumerate((('dev', C['dev'], tr('Geliştirme')), ('verified', C['ver'], tr('Doğrulanmış')), ('readiness', C['ready'], tr('Hazırlık')))):
                pts = [(L + (R - L) * (j / max(1, len(hist) - 1)), B - (B - T) * (h[key] or 0) / 100) for j, h in enumerate(hist)]
                if len(pts) > 1:
                    cv.create_line(*[v for p in pts for v in p], fill=col, width=2)
                for x, y in pts:
                    cv.create_oval(x - 4, y - 4, x + 4, y + 4, fill=col, outline='white', width=2)
                cv.create_text(L + idx * (R-L)/3, 205, text=f'{nm} {i18n.pct(hist[-1][key])}', anchor='w', font=F['small'], fill=col)
        cv.bind('<Configure>', draw)
        for title, data, cols in ((tr('Sürüm gelişimi'), [(v['recorded'] or '', v['kind'], v['label']) for v in i['versions']], (tr('Kayıt'), tr('Tür'), tr('Sürüm'))),
                                  (tr('Yedekleme geçmişi / gerçek bulut değişimi'), [(str(x['time'])[:16], x['profile'], str(x['snapshot_id'])[:10], human(x['added_bytes']), tr('evet') if x['verified'] else '—') for x in i['backups']],
                                   (tr('Zaman'), tr('Profil'), tr('Snapshot'), tr('Eklenen'), tr('Doğrulandı'))),
                                  (tr('Kota kayıtları (manuel)'), [(q['time'], q['agent'], q['note']) for q in i['quota_log']], (tr('Zaman'), tr('Uygulayıcı'), tr('Not')))):
            cc = card(b)
            cc.pack(fill='x', padx=6, pady=4)
            lbl(cc, title, F['h3'], bg=C['white']).pack(anchor='w')
            fr, t = tree(cc, [(f'c{j}', n) for j, n in enumerate(cols)], {'c0': 160, 'c1': 140, 'c2': 360}, height=min(8, max(2, len(data))))
            fr.pack(fill='x')
            for r in data:
                t.insert('', 'end', values=r)

    def quota(self):
        pid = self.map.get(self.proj.get())
        if not pid:
            return
        ag = simpledialog.askstring(tr('Kota'), tr('Uygulayıcı (claude/codex/opencode):'))
        note = ag and simpledialog.askstring(tr('Kota'), tr('Not (ör. "haftalık limit doldu, 5 Aralık açılır"):'))
        if note:
            log = self.db.setting('quota_log_' + pid, []) or []
            log.append({'time': datetime.datetime.now().isoformat(timespec='minutes'), 'agent': ag, 'note': note})
            self.db.set_setting('quota_log_' + pid, log)
            self.db.x("UPDATE projects SET agent_quota_state='blocked' WHERE project_id=?", (pid,))
            self.render()


class Settings(Page):
    title = tr('Ayarlar ve geçiş')

    def build(self, f):
        sc = Scroll(f)
        sc.pack(fill='both', expand=True, padx=14)
        b = sc.body
        c = card(b)
        c.pack(fill='x', padx=6, pady=6)
        lbl(c, tr('Genel'), F['h3'], bg=C['white']).grid(row=0, column=0, sticky='w')
        self.dev, self.exe, self.ana = tk.StringVar(), tk.StringVar(), tk.StringVar()
        for r, (t, v, btn) in enumerate(((tr('Cihaz adı (snapshot host)'), self.dev, None), (tr('Restic EXE'), self.exe, 'file'), (tr('Proje ana klasörü'), self.ana, 'dir')), 1):
            lbl(c, t, F['small'], bg=C['white']).grid(row=r, column=0, sticky='w', pady=2)
            ttk.Entry(c, textvariable=v, width=80).grid(row=r, column=1, sticky='w', padx=6)
            if btn:
                ttk.Button(c, text='…', width=3, command=lambda v=v, btn=btn: v.set((filedialog.askopenfilename() if btn == 'file' else filedialog.askdirectory()) or v.get())).grid(row=r, column=2)
        self.lang = tk.StringVar()
        lbl(c, 'Language / Dil', F['small'], bg=C['white']).grid(row=4, column=0, sticky='w', pady=2)
        ttk.Combobox(c, textvariable=self.lang, state='readonly', width=20, values=list(i18n.LANGUAGES.values())).grid(row=4, column=1, sticky='w', padx=6)
        ttk.Button(c, text=tr('Kaydet'), style='Accent.TButton', command=self.save).grid(row=5, column=1, sticky='w', pady=6)
        c2 = card(b, bg=C['bl2'])
        c2.pack(fill='x', padx=6, pady=6)
        lbl(c2, tr('Şifreli bağlantı ayarları (Cloudflare R2 + arşiv parolası)'), F['h3'], bg=C['bl2']).pack(anchor='w')
        self.cred = lbl(c2, '', F['small'], bg=C['bl2'])
        self.cred.pack(anchor='w', fill='x')
        autowrap(self.cred)
        ttk.Button(c2, text=tr('Bağlantı bilgilerini gir / değiştir…'), command=self.enter_creds).pack(anchor='w', pady=4)
        warn = lbl(c2, tr(('ÖNEMLİ: Arşiv parolası ve R2 anahtarları yalnız bu Windows kullanıcısında DPAPI ile saklanır. Bilgisayar kaybında buluttaki yedek bu parola '
                       'olmadan açılamaz. Parolayı DPAPI dışında, kurtarmak istediğiniz arşivin İÇİNDE OLMAYAN bağımsız bir yerde saklayın '
                       '(ör. ayrı cihazdaki parola yöneticisi + kâğıt kopya). Parolayı yalnız yedeklediğiniz dosyaların içinde tutmayın (döngüsel bağımlılık).')),
                   F['small'], C['crit'], C['bl2'])
        warn.pack(anchor='w', fill='x')
        autowrap(warn)
        self.pwok = tk.IntVar()
        ttk.Checkbutton(c2, text=tr('Arşiv parolasını bağımsız bir yerde sakladığımı onaylıyorum'), variable=self.pwok,
                        command=lambda: self.db.set_setting('password_escrow_confirmed', bool(self.pwok.get()))).pack(anchor='w')
        c3 = card(b, bg=C['em2'])
        c3.pack(fill='x', padx=6, pady=6)
        lbl(c3, tr('Proje tarama'), F['h3'], bg=C['em2']).pack(anchor='w')
        note = lbl(c3, tr(('Proje ana klasörünün her alt klasörü bir proje olur. Tarama dosyalarınızı değiştirmez; yeniden tarama yalnız yeni '
                       'klasörleri ekler ve ölçümleri günceller.')), F['small'], bg=C['em2'])
        note.pack(anchor='w', fill='x')
        autowrap(note)
        bb = tk.Frame(c3, bg=C['em2'])
        bb.pack(anchor='w', pady=4)
        ttk.Button(bb, text=tr('Proje ana klasörünü tara'), style='Accent.TButton', command=self.scan_projects).pack(side='left')
        ttk.Button(bb, text=tr('Örnek projeleri yükle'), command=self.load_samples).pack(side='left', padx=6)
        ttk.Button(bb, text=tr('Protokol kayıtlarını şimdi tara'), command=lambda: self.app.run(tr('Kayıt taraması'), lambda: radar.sync(self.db), lambda n: messagebox.showinfo(tr('Tarama'), trf('{} yeni olay', n)))).pack(side='left')

    def refresh(self, **kw):
        self.lang.set(i18n.LANGUAGES[i18n.saved()])
        self.dev.set(self.db.setting('device') or socket.gethostname())
        self.exe.set(self.db.setting('restic_exe') or paths.find_restic())
        self.ana.set(self.db.setting('project_root') or '')
        self.pwok.set(1 if self.db.setting('password_escrow_confirmed') else 0)
        has = (paths.STATE / 'settings.dpapi').exists()
        self.cred.configure(text=trf('Durum: {} • Konum: {}', tr('DPAPI ile şifreli ayar mevcut') if has else tr('ayar yok'), paths.STATE / 'settings.dpapi'))

    def save(self):
        self.db.set_setting('device', self.dev.get().strip())
        self.db.set_setting('restic_exe', self.exe.get().strip())
        self.db.set_setting('project_root', self.ana.get().strip())
        code = next((k for k, v in i18n.LANGUAGES.items() if v == self.lang.get()), i18n.saved())
        if code != i18n.saved():
            i18n.save(code)
            return messagebox.showinfo('Language / Dil', {'en': 'Saved. Close and reopen the application to switch to English.',
                                                          'tr': 'Kaydedildi. Türkçeye geçmek için uygulamayı kapatıp yeniden açın.'}[code])
        messagebox.showinfo(tr('Ayarlar'), tr('Kaydedildi.'))

    def enter_creds(self):
        import sys
        sys.path.insert(0, str(paths.APP_DIR))
        from vault_core import Credentials
        old = None
        try:
            old = self.svc.store.load()
        except Exception:  # noqa: BLE001
            pass
        ep = simpledialog.askstring('R2', tr('R2 S3 adresi (https://<hesap>.r2.cloudflarestorage.com):'), initialvalue=old.endpoint if old else '')
        if not ep:
            return
        bk = simpledialog.askstring('R2', tr('Bucket adı:'), initialvalue=old.bucket if old else '')
        ak = simpledialog.askstring('R2', tr('Access Key ID:'), show='•')
        sk = simpledialog.askstring('R2', tr('Secret Access Key:'), show='•')
        pw = simpledialog.askstring('R2', tr('Arşiv parolası (en az 12 karakter):'), show='•')
        try:
            c = Credentials(ep.strip(), (bk or '').strip(), (ak or '').strip(), (sk or '').strip(), pw or '')
            c.validate()
            self.svc.store.save(c)
            messagebox.showinfo('R2', tr('DPAPI ile kaydedildi. Yeni bir arşiv oluşturmak için kurulum sihirbazını kullanın.'))
        except Exception as e:  # noqa: BLE001
            self.app.error('R2', e)
        self.refresh()

    def scan_projects(self):
        root = self.ana.get().strip()
        if not root:
            return messagebox.showwarning(tr('Tarama'), tr('Önce proje ana klasörünü seçin.'))
        self.app.run(tr('Proje taraması'), lambda: scan.scan_root(self.svc, root),
                     lambda r: messagebox.showinfo(tr('Tarama'), trf('{} yeni proje, {} güncellendi, {} atlandı.', r['created'], r['updated'], len(r['skipped']))
                                                   + ''.join('\n' + x for x in r['skipped'][:8])))

    def load_samples(self):
        if messagebox.askyesno(tr('Örnek veriler'), tr('Tamamen kurgusal üç örnek proje bu uygulamanın veri klasörüne eklensin mi?')):
            self.app.run(tr('Örnek projeler'), lambda: sample.load(self.svc),
                         lambda n: messagebox.showinfo(tr('Örnek veriler'), trf('{} örnek proje eklendi.', n)))


def history_detail(raw):
    raw = str(raw or '')
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return loc(protocol.redact(raw))
    labels = {'source':tr('Kaynak'), 'snapshot':tr('Snapshot'), 'verify':tr('Doğrulama'), 'ok':tr('Eşleşme'), 'added':tr('Eklenen bayt'), 'target':tr('Hedef'), 'compare':'SHA-256', 'checked':tr('Kontrol edilen dosya'), 'manifest_files':tr('Manifest dosyaları'), 'snapshot_files':tr('Snapshot dosyaları'), 'device':tr('Cihaz'), 'projects':tr('Projeler'), 'history':tr('Geçmiş'), 'backups':tr('Yedekler')}
    def render(value, indent=0):
        if isinstance(value, dict):
            return '\n'.join(' '*indent + labels.get(k,k) + ': ' + (tr('[GİZLİ]') if any(x in k.casefold() for x in ('password','secret','token','access_key','parola','credential')) else str(v) if k in ('snapshot','snapshot_id') and isinstance(v,str) and len(v) <= 64 and all(c in '0123456789abcdefABCDEF' for c in v) else '\n' + render(v, indent+2) if isinstance(v,(list,dict)) else render(v)) for k,v in value.items())
        if isinstance(value, list):
            return '\n'.join(render(v,indent) for v in value)
        if isinstance(value,bool): return tr('Evet') if value else tr('Hayır')
        return loc(protocol.redact(str(value))) if value is not None else '—'
    return render(data)


class History(Page):
    title = tr('İşlem geçmişi')

    def build(self, f):
        ttk.Button(f, text=tr('Seçili işlemin ayrıntısı…'), command=self.detail).pack(anchor='w', padx=22, pady=4)
        fr, self.t = tree(f, [('t', tr('Zaman')), ('o', tr('Kaynak')), ('n', tr('İşlem')), ('r', tr('Sonuç')), ('d', tr('Ayrıntı'))], {'t': 150, 'o': 60, 'n': 260, 'r': 90, 'd': 700}, height=28)
        fr.pack(fill='both', expand=True, padx=22, pady=(0, 12))
        self.t.bind('<Double-1>', lambda e: self.detail())
        self.rows = {}

    def refresh(self, **kw):
        self.t.delete(*self.t.get_children())
        self.rows = {}
        for r in self.db.q('SELECT * FROM history ORDER BY time DESC LIMIT 2000'):
            detail = history_detail(r['detail'])
            key = self.t.insert('', 'end', values=(r['time'][:19], r['origin'], loc(r['name']), loc(r['result']), ' • '.join(detail.splitlines())[:400]))
            self.rows[key] = (r, detail)

    def detail(self):
        sel = self.t.selection()
        if not sel or sel[0] not in self.rows: return
        r, detail = self.rows[sel[0]]
        w = tk.Toplevel(self.app.root)
        w.title(tr('İşlem ayrıntısı'))
        w.geometry('800x500')
        text = tk.Text(w, wrap='word', font=F['base'])
        text.pack(fill='both', expand=True, padx=12, pady=12)
        text.insert('1.0', f"{r['time']} • {loc(r['name'])} • {loc(r['result'])}\n\n{detail}")
        text.configure(state='disabled')
