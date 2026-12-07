"""Yedekleme sayfaları: Plan (onay), Seçim önizleme, Yedekle/Geri yükle, Zamanlama, Kapasite."""
import os, json, datetime, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog, simpledialog
from .. import plans, capacity, scheduler, paths
from ..profiles import PROFILE_NAMES
from .theme import C, F, Scroll, card, lbl, tree, human, autowrap
from .pages_projects import Page
from ..i18n import tr, trf, msg as loc


# ===================================================================== Plan (onay stüdyosu)
class Plan(Page):
    title = tr('Yedekleme planı — analiz ve onay')

    def build(self, f):
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=22)
        self.which = tk.StringVar()
        self.cb = ttk.Combobox(bar, textvariable=self.which, state='readonly', width=48)
        self.cb.pack(side='left')
        self.cb.bind('<<ComboboxSelected>>', lambda e: self.render())
        actions = ttk.Frame(f)
        actions.pack(fill='x', padx=22, pady=3)
        for t, fn in ((tr('Öneriden yeni taslak'), self.from_rec), (tr('Seçili plandan taslak'), self.from_sel), (tr('Taslağı onayla'), self.approve), (tr('Dışa aktar…'), self.export)):
            ttk.Button(actions, text=t, command=lambda fn=fn: self.safe(fn), style='Accent.TButton' if t == tr('Taslağı onayla') else 'TButton').pack(side='left', padx=3)
        self.info = card(f, bg=C['em2'])
        self.info.pack(fill='x', padx=22, pady=8)
        self.tot = lbl(self.info, '', F['bold'], bg=C['em2'])
        self.tot.pack(anchor='w', fill='x')
        autowrap(self.tot)
        note = lbl(self.info, tr(('D = şimdilik yedekleme dışında — proje silinmez, gereksiz ilan edilmez. Öneri planı salt okunurdur; değişiklikler taslakta yapılır ve '
                              '"Taslağı onayla" ile onaylı plan oluşur (zamanlanmış yedek yalnız onaylı planı kullanır).')), F['small'], C['ink2'], C['em2'])
        note.pack(anchor='w', fill='x')
        autowrap(note)
        sel = tk.Frame(f, bg=C['bg'])
        sel.pack(fill='x', padx=22)
        lbl(sel, tr('Seçili satırlara uygula:')).pack(side='left')
        for o in 'ABCD':
            ttk.Button(sel, text=f'{o} — {loc(PROFILE_NAMES[o])}', command=lambda o=o: self.safe(lambda: self.set(o))).pack(side='left', padx=2)
        searchbar = ttk.Frame(f)
        searchbar.pack(fill='x', padx=22, pady=3)
        self.q = tk.StringVar()
        e = ttk.Entry(searchbar, textvariable=self.q, width=24)
        e.pack(side='right')
        e.bind('<KeyRelease>', lambda ev: self.render())
        lbl(searchbar, tr('Ara:')).pack(side='right')
        fr, self.t = tree(f, [('n', tr('Proje')), ('r', tr('Öneri')), ('o', tr('Plan')), ('l', tr('Yerel (seçenek)')), ('c', tr('Tahmini bulut')), ('v', tr('İnceleme'))],
                          {'n': 300, 'r': 70, 'o': 70, 'l': 120, 'c': 120, 'v': 520}, height=22)
        self.t.configure(selectmode='extended')
        self.t.bind('<Control-a>', self.select_visible)
        self.t.bind('<Control-A>', self.select_visible)
        selectbar = ttk.Frame(f)
        selectbar.pack(fill='x', padx=22)
        ttk.Button(selectbar, text=tr('Görünenlerin tümünü seç'), command=self.select_visible).pack(side='left')
        ttk.Button(selectbar, text=tr('Seçimi temizle'), command=lambda: self.t.selection_remove(self.t.selection())).pack(side='left', padx=4)
        fr.pack(fill='both', expand=True, padx=22, pady=(6, 12))
        self.t.bind('<Double-1>', lambda e: self.t.focus() and self.app.open_project(self.t.focus()))
        self.plans = {}

    def select_visible(self, event=None):
        self.t.selection_set(self.t.get_children())
        return 'break'

    def safe(self, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            self.app.error(tr('Plan'), e)

    def refresh(self, **kw):
        names = {'recommendation': tr('ÖNERİ'), 'draft': tr('Taslak'), 'approved': tr('ONAYLI')}
        self.plans = {f"{names[p['kind']]} #{p['id']} — {loc(p['name'])} ({(p['approved_at'] or p['created'])[:16]})": p for p in self.db.q('SELECT * FROM plans ORDER BY id DESC')}
        self.cb.configure(values=list(self.plans))
        if not self.which.get() or self.which.get() not in self.plans:
            pref = next((k for k, p in self.plans.items() if p['kind'] == 'approved'), None) or next((k for k, p in self.plans.items() if p['kind'] == 'draft'), None) or next((k for k, p in self.plans.items() if p['kind'] == 'recommendation'), '')
            self.which.set(pref)
        self.render()

    def plan(self):
        return self.plans.get(self.which.get())

    def render(self):
        self.t.delete(*self.t.get_children())
        pl = self.plan()
        if not pl:
            return
        it = plans.items(self.db, pl['id'])
        rec = plans.latest(self.db, 'recommendation')
        recit = plans.items(self.db, rec['id']) if rec else {}
        q = self.q.get().casefold()
        for p in self.db.projects():
            r = it.get(p['project_id'])
            if q and q not in p['name'].casefold():
                continue
            o = r['option'] if r else 'D'
            flags = plans.review_flags(self.db, p['project_id'], o) if o != 'D' else []
            self.t.insert('', 'end', iid=p['project_id'], values=(p['name'], (recit.get(p['project_id']) or {}).get('option', '—'), o,
                                                                 human(r['est_local']) if r and o != 'D' else '—', human(r['est_cloud']) if r and o != 'D' else '—',
                                                                 (tr('İNCELEME BEKLİYOR: ') + '; '.join(map(loc, flags))) if flags else ''))
        tt = plans.totals(self.db, pl['id'])
        base = self.db.one("SELECT value FROM baseline WHERE key='recommended_cloud_est'")
        extra = trf(' • analizdeki tekrar-farkında öneri tahmini: {}', human(json.loads(base['value']))) if base and pl['kind'] == 'recommendation' else ''
        self.tot.configure(text=trf('{} • {} proje • yerel {} • tahmini bulut (onaylıysa canlı, aksi halde envanter) {}{}', tr('ÖNERİ (salt okunur)') if pl['kind'] == 'recommendation' else tr('ONAYLI PLAN') if pl['kind'] == 'approved' else tr('TASLAK (düzenlenebilir)'), tt['projects'], human(tt['local']), human(tt['cloud_est']), extra))

    def set(self, o):
        pl = self.plan()
        if not pl or pl['kind'] != 'draft':
            raise ValueError(tr('Yalnız TASLAK planlar düzenlenebilir. "Öneriden yeni taslak" veya "Seçili plandan taslak" kullanın.'))
        for pid in self.t.selection():
            plans.set_option(self.db, pl['id'], pid, o)
        self.render()

    def from_rec(self):
        rec = plans.latest(self.db, 'recommendation')
        pid = plans.new_draft(self.db, rec['id'] if rec else None, tr('Öneriden taslak'))
        self.refresh()
        self.which.set(next(k for k, p in self.plans.items() if p['id'] == pid))
        self.render()

    def from_sel(self):
        pl = self.plan()
        pid = plans.new_draft(self.db, pl['id'] if pl else None, trf('#{} kopyası', pl['id']) if pl else tr('Taslak'))
        self.refresh()
        self.which.set(next(k for k, p in self.plans.items() if p['id'] == pid))
        self.render()

    def approve(self):
        pl = self.plan()
        if not pl or pl['kind'] != 'draft':
            raise ValueError(tr('Onaylamak için bir TASLAK seçin.'))
        if not messagebox.askyesno(tr('Onay'), tr('Bu taslak ONAYLI yedekleme planı olsun mu? Zamanlanmış yedekler bu planı kullanır. Gerçek yükleme yine ayrı başlatılır.')):
            return
        def done(aid):
            self.refresh()
            self.which.set(next(k for k, p in self.plans.items() if p['id'] == aid))
            self.render()
        self.app.run(tr('Canlı kapsam hesaplama ve plan onayı'), lambda: plans.approve(self.db, pl['id'], service=self.svc), done)

    def export(self):
        pl = self.plan()
        path = filedialog.asksaveasfilename(defaultextension='.json', initialfile=f"spv_plan_{pl['id']}_{datetime.datetime.now():%Y%m%d%H%M}.json")
        if path:
            plans.export(self.db, pl['id'], path)


# ===================================================================== Seçim önizleme
class ManifestPage(Page):
    title = tr('Seçim önizleme — hangi dosya neden dahil / hariç')

    def build(self, f):
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=22)
        self.proj, self.prof = tk.StringVar(), tk.StringVar(value='B')
        self.cb = ttk.Combobox(bar, textvariable=self.proj, state='readonly', width=50)
        self.cb.pack(side='left')
        for o in 'ABCD':
            ttk.Radiobutton(bar, text=o, value=o, variable=self.prof).pack(side='left', padx=3)
        ttk.Button(bar, text=tr('Kesin seçimi hesapla'), style='Accent.TButton', command=self.compute).pack(side='left', padx=6)
        ttk.Button(bar, text=tr('Profil kurallarını doğrula'), command=self.validate).pack(side='left')
        ttk.Button(bar, text=tr('Manifesti kaydet…'), command=self.save).pack(side='left', padx=4)
        self.sum = card(f, bg=C['bl2'])
        self.sum.pack(fill='x', padx=22, pady=8)
        self.sumlbl = lbl(self.sum, tr('Bir proje ve profil seçip "Kesin seçimi hesapla"ya basın. Bu ekran ile yedeklemede Restic\'e verilen liste aynı kodla üretilir.'), bg=C['bl2'])
        self.sumlbl.pack(anchor='w', fill='x')
        autowrap(self.sumlbl)
        pan = ttk.PanedWindow(f, orient='vertical')
        pan.pack(fill='both', expand=True, padx=22, pady=(0, 12))
        f1 = ttk.Frame(pan)
        f2 = ttk.Frame(pan)
        pan.add(f1, weight=1)
        pan.add(f2, weight=3)
        fr, self.rt = tree(f1, [('k', tr('Gerekçe')), ('n', tr('Dosya')), ('b', tr('Boyut'))], {'k': 760, 'n': 80, 'b': 110}, height=6)
        fr.pack(fill='both', expand=True)
        fb = tk.Frame(f2, bg=C['bg'])
        fb.pack(fill='x', pady=4)
        self.flt, self.q = tk.StringVar(value=tr('Hepsi')), tk.StringVar()
        ttk.Combobox(fb, textvariable=self.flt, values=[tr('Hepsi'), tr('Dahil'), tr('Hariç'), tr('Kararsız'), tr('Önemli hariç')], state='readonly', width=16).pack(side='left')
        e = ttk.Entry(fb, textvariable=self.q, width=40)
        e.pack(side='left', padx=6)
        self.flt.trace_add('write', lambda *a: self.files())
        e.bind('<KeyRelease>', lambda ev: self.files())
        self.cnt = lbl(fb, '', F['small'], C['muted'])
        self.cnt.pack(side='left')
        fr2, self.ft = tree(f2, [('i', tr('Durum')), ('p', tr('Dosya (göreli yol)')), ('s', tr('Boyut')), ('r', tr('Gerekçe'))], {'i': 70, 'p': 560, 's': 90, 'r': 420}, height=14)
        fr2.pack(fill='both', expand=True)
        self.ft.configure(selectmode='extended')
        controls = ttk.Frame(f2)
        controls.pack(fill='x', pady=4)
        for idx, (title, incl, folder) in enumerate([(tr('Dosya dahil'), True, False), (tr('Dosya hariç'), False, False), (tr('Klasör dahil'), True, True), (tr('Klasör hariç'), False, True), (tr('Dosya varsayılan'), None, False), (tr('Klasör varsayılan'), None, True)]):
            ttk.Button(controls, text=title, command=lambda i=incl, d=folder: self.change_override(i, d)).grid(row=idx//3, column=idx%3, sticky='w', padx=2, pady=1)
        self.map, self.ms, self.rowmap, self.computed = {}, [], {}, None
        self.generation = 0
        self.proj.trace_add('write', self.invalidate)
        self.prof.trace_add('write', self.invalidate)

    def invalidate(self, *args):
        self.generation += 1
        self.ms, self.rowmap, self.computed = [], {}, None
        self.rt.delete(*self.rt.get_children())
        self.ft.delete(*self.ft.get_children())
        self.cnt.configure(text=tr('0 satır'))
        self.sumlbl.configure(text=tr('Seçim değişti. Güncel proje ve profil için Kesin seçimi hesapla butonuna basın.'))

    def change_override(self, include, folder):
        pid, prof = self.map.get(self.proj.get()), self.prof.get()
        if self.computed != (pid, prof):
            return messagebox.showwarning(tr('Seçim'), tr('Önce güncel seçim hesaplayın.'))
        picked = [self.rowmap[k] for k in self.ft.selection() if k in self.rowmap]
        if not picked or any(m.kind not in ('project', 'top_files_only') for m,r in picked):
            return messagebox.showwarning(tr('Seçim'), tr('Birincil proje dosyalarını seçin; dış kaynaklar proje ayrıntısından yönetilir.'))
        rels = set()
        for m,r in picked:
            rel = r['rel']
            if folder:
                if '\\' not in rel:
                    return messagebox.showwarning(tr('Seçim'), tr('Kök dosyanın üst klasörü seçilemez.'))
                rel = rel.rsplit('\\', 1)[0]
            rels.add(rel)
        reason = '' if include is None else simpledialog.askstring(tr('Manuel seçim'), tr('Değişiklik gerekçesi:'))
        if reason is None:
            return
        if not messagebox.askyesno(tr('Seçim'), trf('{} öğe için kalıcı profil kuralı değişsin mi? Onaylı plan varsa yeniden onay gerekir.', len(rels))):
            return
        try:
            for rel in sorted(rels):
                self.svc.set_override(pid, prof, rel, folder, include, reason)
            self.compute()
        except Exception as e:
            self.app.error(tr('Manuel seçim'), e)


    def refresh(self, pid=None, profile=None, **kw):
        self.map = {p['name']: p['project_id'] for p in self.db.projects() if p.get('inventory_json') or self.svc.primary(p['project_id'])}
        self.cb.configure(values=list(self.map))
        if pid and self.db.project(pid):
            self.proj.set(self.db.project(pid)['name'])
            ap = self.db.one("SELECT pi.option FROM plan_items pi JOIN plans pl ON pl.id=pi.plan_id WHERE pi.project_id=? ORDER BY pl.kind='approved' DESC, pl.id DESC LIMIT 1", (pid,))
            if profile in ('A', 'B', 'C', 'D'):
                self.prof.set(profile)
            elif ap and ap['option'] in 'ABCD':
                self.prof.set(ap['option'])

    def compute(self):
        pid = self.map.get(self.proj.get())
        if not pid:
            return messagebox.showwarning(tr('Önizleme'), tr('Proje seçin.'))
        prof = self.prof.get()
        if self.app.busy:
            return messagebox.showinfo(tr('Önizleme'), tr('Devam eden işlem bitince tekrar hesaplayın.'))
        self.invalidate()
        generation = self.generation

        def work():
            return self.svc.manifests(pid, prof)

        def done(ms):
            if generation != self.generation or (pid, prof) != (self.map.get(self.proj.get()), self.prof.get()):
                return
            self.ms = ms
            self.computed = (pid, prof)
            agg, parts = {}, []
            for m in ms:
                t = m.totals()
                e = capacity.estimate_rows(m.rows)
                parts.append(trf('{}: {:,} dosya dahil ({}), {:,} hariç ({}); SQLite {}, okunamayan {}, bağlantı {} • tahmini bulut {} • güvenli üst tahmin {} • özet {}', m.root, t['files'], human(t['bytes']), t['excluded_files'], human(t['excluded_bytes']), t['sqlite'], t['errors'], t['links'], human(e['cloud_est']), human(e['upper']), m.digest()[:12]))
                for k, n, b in m.reasons_summary():
                    a = agg.setdefault(k, [0, 0])
                    a[0] += n
                    a[1] += b
            if not ms:
                parts = [tr('D profili: yedekleme dışında (proje silinmez).')]
            self.sumlbl.configure(text='\n'.join(parts) + tr('\nBağımlılık klasörleri (node_modules, .venv…) tüm profillerde — C dahil — hariçtir; yeniden kurulabilirlik kontrolü proje penceresi → Envanter.'))
            self.rt.delete(*self.rt.get_children())
            for k, (n, b) in sorted(agg.items(), key=lambda x: -x[1][1]):
                self.rt.insert('', 'end', values=(loc(k), f'{n:,}', human(b)))
            self.files()
        self.app.run(tr('Kesin seçim hesaplama'), work, done)

    def files(self):
        self.ft.delete(*self.ft.get_children())
        self.rowmap = {}
        q, flt = self.q.get().casefold(), self.flt.get()
        n = shown = 0
        for m in self.ms:
            for r in m.rows:
                if flt == tr('Dahil') and not r['included'] or flt == tr('Hariç') and r['included']:
                    continue
                if flt == tr('Kararsız') and (r['included'] or 'Hiçbir dahil' not in r['reason']):
                    continue
                if flt == tr('Önemli hariç') and (r['included'] or Path(r['rel']).suffix.lower() not in ('.ai','.psd','.indd','.pdf','.db','.sqlite','.sqlite3','.kdbx','.dmarka','.zip','.rar','.7z')):
                    continue
                if q and q not in r['rel'].casefold() and q not in loc(r['reason']).casefold():
                    continue
                n += 1
                if shown < 5000:
                    key = self.ft.insert('', 'end', values=(tr('DAHİL') if r['included'] else tr('hariç'), r['rel'] if m.kind in ('project','top_files_only') else f'{m.project_name}: {r["rel"]}', human(r['size']), loc(r['reason'])))
                    self.rowmap[key] = (m, r)
                    shown += 1
        self.cnt.configure(text=trf('{:,} satır', n) + (tr(' (ilk 5.000 gösteriliyor; filtreleyin)') if n > shown else ''))

    def validate(self):
        if not self.svc.profiles:
            return messagebox.showerror(tr('Doğrulayıcı'), tr('YEDEKLEME_PROFILLERI.json bulunamadı.'))
        errs, warns = self.svc.profiles.validate()
        messagebox.showinfo(tr('Profil doğrulayıcı'), trf('{} proje profili • hata {} • uyarı {}\n\n', len(self.svc.profiles.data['projects']), len(errs), len(warns)) +
                            '\n'.join(map(loc, (errs + warns)[:30])) if (errs or warns) else trf('{} proje profili denetlendi: HATA YOK.', len(self.svc.profiles.data['projects'])))

    def save(self):
        if not self.ms or self.computed != (self.map.get(self.proj.get()), self.prof.get()):
            return messagebox.showwarning(tr('Manifest'), tr('Önce güncel seçimi hesaplayın.'))
        path = filedialog.asksaveasfilename(defaultextension='.json', initialfile=f'manifest_{self.prof.get()}_{datetime.datetime.now():%Y%m%d%H%M}.json')
        if path:
            Path(path).write_text(json.dumps([m.to_json() for m in self.ms], ensure_ascii=False, indent=1), encoding='utf-8')


# ===================================================================== Yedekle / Geri yükle
class BackupRestore(Page):
    title = tr('Yedekle / Geri yükle')

    def build(self, f):
        sc = Scroll(f)
        sc.pack(fill='both', expand=True, padx=14)
        b = sc.body
        c1 = card(b, bg=C['bl2'])
        c1.pack(fill='x', padx=6, pady=6)
        lbl(c1, tr('Bağlantı'), F['h3'], bg=C['bl2']).pack(anchor='w')
        self.conn = lbl(c1, '', F['small'], bg=C['bl2'])
        self.conn.pack(anchor='w', fill='x')
        autowrap(self.conn)
        bb = tk.Frame(c1, bg=C['bl2'])
        bb.pack(anchor='w', pady=4)
        ttk.Button(bb, text=tr('R2 kullanımını ölç (salt okunur)'), command=self.measure).pack(side='left')
        ttk.Button(bb, text=tr('Snapshotları listele'), command=self.list_snaps).pack(side='left', padx=6)
        c2 = card(b)
        c2.pack(fill='x', padx=6, pady=6)
        lbl(c2, tr('Profil tabanlı yedekleme'), F['h3'], bg=C['white']).pack(anchor='w')
        row = tk.Frame(c2, bg=C['white'])
        row.pack(fill='x', pady=4)
        self.proj, self.prof = tk.StringVar(), tk.StringVar(value='B')
        self.cb = ttk.Combobox(row, textvariable=self.proj, state='readonly', width=52)
        self.cb.pack(side='left')
        for o in 'ABC':
            ttk.Radiobutton(row, text=o, value=o, variable=self.prof).pack(side='left', padx=3)
        ttk.Button(row, text=tr('Önizle'), command=lambda: self.app.show('manifest', pid=self.map.get(self.proj.get()), profile=self.prof.get())).pack(side='left', padx=6)
        ttk.Button(row, text=tr('Şifreli yedekle (R2)'), style='Accent.TButton', command=self.backup).pack(side='left')
        warn = lbl(c2, tr(('Her yedekten önce kesin dosya seçimi yeniden hesaplanır, Restic\'e yalnız bu liste verilir ve snapshot içeriği manifestle birebir karşılaştırılır. '
                       'Kapasite ölçümü belirsizse veya güvenli üst tahmin koruma sınırını aşarsa yükleme başlatılmaz (sınır: Kapasite ekranı).')),
                   F['small'], C['ink2'], C['white'])
        warn.pack(anchor='w', fill='x')
        autowrap(warn)
        c3 = card(b, bg=C['pu2'])
        c3.pack(fill='both', expand=True, padx=6, pady=6)
        lbl(c3, tr('Geri yükleme'), F['h3'], bg=C['pu2']).pack(anchor='w')
        fr, self.st = tree(c3, [('i', tr('Snapshot')), ('t', tr('Zaman')), ('h', tr('Cihaz')), ('g', tr('Etiketler')), ('p', tr('Kaynak'))],
                           {'i': 100, 't': 150, 'h': 130, 'g': 260, 'p': 420}, height=10)
        fr.pack(fill='both', expand=True, pady=4)
        rb = tk.Frame(c3, bg=C['pu2'])
        rb.pack(anchor='w')
        ttk.Button(rb, text=tr('Seçili snapshotı BOŞ klasöre geri yükle ve doğrula…'), command=self.restore).pack(side='left')
        self.rres = lbl(c3, '', F['small'], bg=C['pu2'])
        self.rres.pack(anchor='w', fill='x')
        autowrap(self.rres)
        self.map, self.snaps = {}, []

    def refresh(self, **kw):
        self.map = {p['name']: p['project_id'] for p in self.db.projects() if p.get('inventory_json') or self.svc.primary(p['project_id'])}
        self.cb.configure(values=list(self.map))
        has = (paths.STATE / 'settings.dpapi').exists()
        try:
            exe = self.svc.restic_exe()
        except RuntimeError as e:
            exe = loc(str(e))
        self.conn.configure(text=trf('Şifreli bağlantı ayarı: {} • Restic: {} • Cihaz adı: {}', tr('mevcut (DPAPI)') if has else tr('YOK — Ayarlar ekranından girin'), exe, self.db.setting('device')))

    def measure(self):
        def done(v):
            u, n, cfg = v
            messagebox.showinfo('R2', trf('Kova kullanımı: {} • {} nesne • arşiv yapılandırması: {}', human(u), n, tr("var") if cfg else tr("YOK")))
            self.app.status.set(trf('R2 ölçüldü: {}', human(u)))
        self.app.run(tr('R2 ölçümü'), self.svc.measure, done)

    def list_snaps(self):
        def done(sn):
            self.snaps = sn
            self.st.delete(*self.st.get_children())
            for i, s in sorted(enumerate(sn), key=lambda x: x[1].get('time', ''), reverse=True):
                self.st.insert('', 'end', iid=str(i), values=(s.get('short_id') or s.get('id', '')[:10], s.get('time', '')[:19], s.get('hostname', ''), ', '.join(s.get('tags') or []), '; '.join(s.get('paths', []))))
        # Hafıza eşitleme paketleri proje yedeği değildir; geri yükleme listesine alınmaz.
        self.app.run(tr('Snapshot listeleme'), lambda: [s for s in self.svc.engine().snapshots() if 'spv-sync' not in (s.get('tags') or [])], done)

    def backup(self):
        pid = self.map.get(self.proj.get())
        if not pid:
            return messagebox.showwarning(tr('Yedek'), tr('Proje seçin.'))
        prof = self.prof.get()
        try:
            ms = self.svc.manifests(pid, prof)
            scope = self.svc.scope_hash(pid, prof)
        except Exception as e:  # noqa: BLE001
            return self.app.error(tr('Yedek'), e)
        files = sum(len(m.included) for m in ms)
        size = sum(m.totals()['bytes'] for m in ms)
        upper = sum(capacity.estimate_rows(m.rows)['upper'] for m in ms)
        ap = self.db.one("SELECT pi.option FROM plan_items pi JOIN plans pl ON pl.id=pi.plan_id WHERE pl.kind='approved' AND pi.project_id=? ORDER BY pl.id DESC LIMIT 1", (pid,))
        msg = (trf('{} • profil {}\n{:,} dosya, {} (güvenli üst tahmin {}) Cloudflare R2 şifreli arşivine gönderilecek.\n', self.proj.get(), prof, files, human(size), human(upper))
               + ('' if ap and ap['option'] == prof else tr('\nUYARI: Bu seçim onaylı planda yok (onaylı plan: ') + (ap['option'] if ap else tr('yok')) + ').\n')
               + tr('\nBu dosyaları yedekleme yetkiniz var ve devam etmek istiyor musunuz?'))
        if not messagebox.askyesno(tr('Gerçek bulut yedeği'), msg):
            return
        self.app.run(tr('Profil yedekleme'), lambda setp: self.svc.backup_project(pid, prof, progress=setp, approved_hash=scope), lambda r: messagebox.showinfo(
            tr('Yedek'), '\n'.join(trf('{}\nsnapshot {} • manifest eşleşmesi: {} • eklenen {}', loc(x['source']), x['snapshot'][:10], tr('DOĞRULANDI') if x['verify']['ok'] else tr('HATA'), human(x['added'])) for x in r)), progress=True)

    def restore(self):
        sel = self.st.selection()
        if len(sel) != 1:
            return messagebox.showwarning(tr('Geri yükleme'), tr('Bir snapshot seçin.'))
        s = self.snaps[int(sel[0])]
        target = filedialog.askdirectory(title=tr('BOŞ hedef klasör seçin (mevcut dosyaların üzerine yazılmaz)'))
        if not target:
            return
        if any(Path(target).iterdir()):
            return messagebox.showerror(tr('Geri yükleme'), tr('Hedef klasör boş olmalı.'))

        def done(r):
            c = r.get('compare')
            self.rres.configure(text=trf('Geri yüklendi: {} • ', r['target']) + (trf('SHA-256 karşılaştırma: {} ({} dosya)', tr('TÜM DOSYALAR EŞLEŞTİ') if c['ok'] else tr('UYUŞMAZLIK'), c['checked'])
                                                                         if c else tr('Snapshot zamanına ait SHA-256 kaydı yok — yalnız Restic --verify ile doğrulandı.')))
        self.app.run(tr('Geri yükleme'), lambda: self.svc.restore(s['id'], target), done)


# ===================================================================== Zamanlama
class Schedule(Page):
    title = tr('Zamanlama')
    FREQ = {tr('Günlük'): 'daily', tr('İş günleri'): 'weekdays', tr('Haftalık'): 'weekly'}
    FREQ_TEXT = {'daily': tr('her gün'), 'weekdays': tr('iş günleri'), 'weekly': tr('haftalık (Pazartesi)')}

    def build(self, f):
        c = card(f, bg=C['em2'])
        c.pack(fill='x', padx=22, pady=6)
        self.info = lbl(c, '', bg=C['em2'])
        self.info.pack(anchor='w', fill='x')
        autowrap(self.info)
        row = tk.Frame(c, bg=C['em2'])
        row.pack(anchor='w', pady=6)
        self.freq, self.clock = tk.StringVar(value=tr('Günlük')), tk.StringVar(value='18:00')
        ttk.Combobox(row, textvariable=self.freq, values=list(self.FREQ), state='readonly', width=12).pack(side='left')
        ttk.Entry(row, textvariable=self.clock, width=7).pack(side='left', padx=6)
        ttk.Button(row, text=tr('Planı etkinleştir / saati kaydet'), style='Accent.TButton', command=self.enable).pack(side='left')
        ttk.Button(row, text=tr('Kapat'), command=self.disable).pack(side='left', padx=6)
        row2 = tk.Frame(c, bg=C['em2'])
        row2.pack(anchor='w')
        ttk.Button(row2, text=tr('Windows görevini kur / güncelle'), command=self.task).pack(side='left')
        ttk.Button(row2, text=tr('Windows görevini kaldır'), command=lambda: self.app.run(tr('Görev kaldırma'), scheduler.remove, lambda r: self.refresh())).pack(side='left', padx=6)
        ttk.Button(row2, text=tr('Görev durumunu sorgula'), command=self.query).pack(side='left')
        self.q = lbl(f, '', F['small'], C['ink2'])
        self.q.pack(anchor='w', padx=22)

    def refresh(self, **kw):
        s = self.db.setting('schedule', {}) or {}
        interval = s.get('interval', 'daily')
        ap = plans.latest(self.db, 'approved')
        n = len([1 for r in plans.items(self.db, ap['id']).values() if r['option'] in 'ABC']) if ap else 0
        self.freq.set(next((k for k, v in self.FREQ.items() if v == interval), tr('Günlük')))
        self.clock.set(s.get('clock', '18:00'))
        nxt = datetime.datetime.fromtimestamp(s['next']).strftime('%d.%m.%Y %H:%M') if s.get('enabled') and s.get('next') else '—'
        self.info.configure(text=trf('Durum: {} • {} {} • sonraki: {}\nOnaylı plan: {}\nOtomatik yedek için ayrıca Windows görevini kurun. Kapsam onaydan sonra değişirse yedek alınmaz ve bildirim üretilir.', tr('ETKİN') if s.get('enabled') else tr('KAPALI'), self.FREQ_TEXT.get(interval, interval), s.get('clock', ''), nxt, ('#' + str(ap['id']) + trf(' — {} proje', n)) if ap else tr('YOK (zamanlanmış yedek çalışmaz)')))

    def enable(self):
        try:
            datetime.datetime.strptime(self.clock.get(), '%H:%M')
        except ValueError:
            return messagebox.showerror(tr('Zamanlama'), tr('Saat SS:DD biçiminde olmalı.'))
        if not plans.latest(self.db, 'approved'):
            return messagebox.showerror(tr('Zamanlama'), tr('Önce Yedekleme planı ekranında bir taslağı onaylayın.'))
        freq = self.FREQ[self.freq.get()]
        self.db.set_setting('schedule', {'enabled': True, 'interval': freq, 'clock': self.clock.get(),
                                         'next': scheduler.next_due(freq, self.clock.get())})
        self.refresh()
        messagebox.showinfo(tr('Zamanlama'), tr('Plan kaydedildi. Saat veya sıklık değiştiyse "Windows görevini kur / güncelle" düğmesine basın.'))

    def disable(self):
        s = self.db.setting('schedule', {}) or {}
        s['enabled'] = False
        s['next'] = None
        self.db.set_setting('schedule', s)
        self.refresh()

    def task(self):
        s = self.db.setting('schedule', {}) or {}
        if not s.get('enabled'):
            return messagebox.showerror(tr('Zamanlama'), tr('Önce planı etkinleştirin.'))
        if messagebox.askyesno(tr('Windows görevi'), tr('Bu kullanıcı için Windows görevi (SmartProjectVaultCommunity-…) kaydedilsin mi? Yönetici yetkisi istenmez.')):
            self.app.run(tr('Windows görev kaydı'), lambda: scheduler.register(s['interval'], s['clock']), lambda r: messagebox.showinfo(tr('Görev'), r))

    def query(self):
        self.app.run(tr('Görev sorgusu'), scheduler.query,
                     lambda r: self.q.configure(text=trf('Windows görevi: {}', r or tr("kayıtlı değil"))))


# ===================================================================== Kapasite
class Capacity(Page):
    title = tr('Kapasite ve kota')

    def build(self, f):
        sc = Scroll(f)
        sc.pack(fill='both', expand=True, padx=14)
        b = sc.body
        self.vals = card(b, bg=C['bl2'])
        self.vals.pack(fill='x', padx=6, pady=6)
        c = card(b)
        c.pack(fill='x', padx=6, pady=6)
        self.scale_title = lbl(c, '', F['h3'], bg=C['white'])
        self.scale_title.pack(anchor='w')
        lim = tk.Frame(c, bg=C['white'])
        lim.pack(anchor='w', pady=4)
        self.lim = [tk.StringVar(value=f'{v / capacity.GB:g}') for v in (capacity.WARN, capacity.LIMIT, capacity.FREE)]
        for text, var in zip((tr('Uyarı (GB)'), tr('Koruma sınırı (GB)'), tr('Ücretsiz kota işareti (GB)')), self.lim):
            lbl(lim, text, F['small'], bg=C['white']).pack(side='left', padx=(0, 4))
            ttk.Entry(lim, textvariable=var, width=8).pack(side='left', padx=(0, 10))
        ttk.Button(lim, text=tr('Sınırları kaydet'), command=self.save_limits).pack(side='left')
        self.big = tk.Canvas(c, height=110, bg='white', highlightthickness=0)
        self.big.pack(fill='x', pady=6)
        c2 = card(b)
        c2.pack(fill='x', padx=6, pady=6)
        lbl(c2, tr('Yakın görünüm — yedek kovası ölçüm geçmişi (otomatik KB/MB/GB ölçeği)'), F['h3'], bg=C['white']).pack(anchor='w')
        self.zoom = tk.Canvas(c2, height=220, bg='white', highlightthickness=0)
        self.zoom.pack(fill='x', pady=6)
        c3 = card(b, bg=C['pu2'])
        c3.pack(fill='x', padx=6, pady=6)
        lbl(c3, tr('Aynı Cloudflare hesabındaki diğer kovalar'), F['h3'], bg=C['pu2']).pack(anchor='w')
        fr, self.ot = tree(c3, [('n', tr('Kova')), ('b', tr('Boyut')), ('s', tr('Kaynak')), ('a', tr('Aynı hesap mı?'))], {'n': 240, 'b': 120, 's': 420, 'a': 140}, height=4)
        fr.pack(fill='x', pady=4)
        bb = tk.Frame(c3, bg=C['pu2'])
        bb.pack(anchor='w')
        ttk.Button(bb, text=tr('Ekle / düzenle…'), command=self.edit_other).pack(side='left')
        ttk.Button(bb, text=tr('Sil'), command=self.del_other).pack(side='left', padx=4)
        ttk.Button(bb, text=tr('Salt okunur ölçmeyi dene'), command=self.try_measure).pack(side='left')
        n = lbl(c3, tr(('Güvenli üst tahmin: her dolu kaynak için ham bayt × 1,15 + 64.000.000 bayt emniyet payı; gerçek kullanım değildir. '
                    'R2 ücretsiz kotası GB-ay ortalamasıyla hesaplanır (anlık kova boyutu değil); işlem (Class A/B) ücretleri ayrıdır. '
                    'Bu ekrandaki bulut değerleri restic sıkıştırma/tekrar giderme TAHMİNİDİR; kesin değer yalnız ölçümdür. Yerel tekrarlar bulut tasarrufu olarak gösterilmez.')),
                F['small'], C['ink2'], C['pu2'])
        n.pack(anchor='w', fill='x', pady=4)
        autowrap(n)
        self.big.bind('<Configure>', lambda e: self.draw())
        self.zoom.bind('<Configure>', lambda e: self.draw())

    def refresh(self, **kw):
        self.acc = capacity.account(self.db)
        ap = plans.latest(self.db, 'approved') or plans.latest(self.db, 'recommendation')
        self.plan_t = plans.totals(self.db, ap['id']) if ap else {'local': 0, 'cloud_est': 0}
        base = self.db.one("SELECT value FROM baseline WHERE key='recommended_cloud_est'")
        self.rec_cloud = json.loads(base['value']) if base else None
        for w in self.vals.winfo_children():
            w.destroy()
        a = self.acc
        plan_data = json.loads(ap.get('data_json') or '{}') if ap else {}
        upper = plan_data.get('upper')
        projected = a['account_total'] + self.plan_t['cloud_est'] if a['account_total'] is not None else None
        safe_total = a['account_total'] + upper if a['account_total'] is not None and upper is not None else None
        rows = [(tr('Yerel kaynak boyutu (son tarama)'), human(json.loads((self.db.one("SELECT value FROM baseline WHERE key='total_bytes'") or {'value': 'null'})['value']))),
                (tr('Seçili profil boyutu (') + (tr('onaylı') if ap and ap['kind'] == 'approved' else tr('öneri')) + tr(' plan, yerel)'), human(self.plan_t['local'])),
                (tr('Benzersiz içerik / tahmini bulut (analiz, tekrar-farkında)'), human(self.rec_cloud)),
                (tr('Plan tahmini (onaylıysa canlı, aksi halde envanter)'), human(self.plan_t['cloud_est'])), (tr('Plan güvenli üst tahmini (onay anındaki hesap)'), human(upper)), (tr('Plan sonrası tahmini toplam (yeni yedek eklenirse)'), human(projected)), (tr('Plan sonrası güvenli üst toplam'), human(safe_total)), (capacity.gb(capacity.WARN) + tr(' uyarıya tahmini kalan'), human(max(0, capacity.WARN-projected)) if projected is not None else tr('bilinmiyor')), (capacity.gb(capacity.LIMIT) + tr(' sınıra tahmini kalan'), human(max(0, capacity.LIMIT-projected)) if projected is not None else tr('bilinmiyor')), (tr('Boyutu bilinmeyen kovalar'), ', '.join(map(loc, a['unknown_buckets'])) or tr('yok')),
                (tr('Gerçek R2 yedek kovası kullanımı'), human(a['bucket']) + (trf(' ({} nesne, {})', a['bucket_objects'], a['bucket_measured'][:16]) if a['bucket_measured'] else tr(' (ölçülmedi)'))),
                (tr('Son yedeklemenin eklediği gerçek depolama'), human(a['last_backup_added']) + (f" ({a['last_backup_time'][:16]})" if a['last_backup_time'] else tr(' (yedek yok)'))),
                (tr('Diğer kova kullanımları') + (tr(' — DOĞRULANMAMIŞ') if a['others_unverified'] else ''), human(a['other_bytes'])),
                (tr('Hesap toplamı (tahmini)'), human(a['account_total'])), (tr('Koruma sınırına tahmini kalan'), human(a['remaining_to_limit']))]
        for i, (k, v) in enumerate(rows):
            lbl(self.vals, k, F['small'], C['ink2'], C['bl2']).grid(row=i, column=0, sticky='w', pady=1)
            lbl(self.vals, v, F['bold'], bg=C['bl2']).grid(row=i, column=1, sticky='w', padx=16)
        self.ot.delete(*self.ot.get_children())
        for i, o in enumerate(a['others']):
            self.ot.insert('', 'end', iid=str(i), values=(loc(o['name']), human(o['bytes']), loc(o.get('source', '')), {True: tr('evet'), False: tr('hayır'), None: tr('bilinmiyor (hesaba katılıyor)')}[o.get('same_account')]))
        self.scale_title.configure(text=trf('Sınırlar: {} uyarı • {} koruma • {} ücretsiz kota işareti', capacity.gb(capacity.WARN), capacity.gb(capacity.LIMIT), capacity.gb(capacity.FREE)))
        self.draw()

    def draw(self):
        if not hasattr(self, 'acc'):
            return
        c, a = self.big, self.acc
        c.delete('all')
        w = max(c.winfo_width(), 300)
        x0, x1, y0, y1 = 10, w - 10, 30, 60
        full = max(capacity.FREE, capacity.LIMIT, 1)
        sc = lambda v: x0 + (x1 - x0) * min(v, full) / full
        c.create_rectangle(x0, y0, x1, y1, fill=C['track'], outline='')
        segs = [(tr('Yedek kovası'), a['bucket'] or 0, C['dev']), (tr('Diğer kovalar'), a['other_bytes'], C['ready']), (tr('Plan (tahmini)'), self.plan_t['cloud_est'], C['ver'])]
        x = 0
        for name, v, col in segs:
            if v:
                c.create_rectangle(sc(x), y0, max(sc(x) + 2, sc(x + v) - 2), y1, fill=col, outline='')
                x += v
        for v, t in ((capacity.WARN, capacity.gb(capacity.WARN) + tr(' uyarı')), (capacity.LIMIT, capacity.gb(capacity.LIMIT) + tr(' sınır')),
                     (capacity.FREE, capacity.gb(capacity.FREE))):
            c.create_line(sc(v), y0 - 8, sc(v), y1 + 8, fill=C['ink2'], width=2)
            c.create_text(sc(v), y0 - 16, text=t, font=F['small'], fill=C['ink2'], anchor='e' if v >= full else 'center')
        lx = x0
        for name, v, col in segs:
            c.create_rectangle(lx, 80, lx + 12, 92, fill=col, outline='')
            t = c.create_text(lx + 16, 86, text=f'{name}: {human(v)}', anchor='w', font=F['small'], fill=C['ink'])
            lx = c.bbox(t)[2] + 18
        # yakın görünüm
        z = self.zoom
        z.delete('all')
        hist = self.db.q('SELECT time,bucket_bytes FROM capacity WHERE bucket_bytes IS NOT NULL ORDER BY time')
        w = max(z.winfo_width(), 300)
        if len(hist) < 1:
            z.create_text(w / 2, 100, text=tr('Henüz ölçüm yok — "R2 kullanımını ölç" ile ilk ölçümü alın.'), font=F['base'], fill=C['muted'])
            return
        mx = max(h['bucket_bytes'] for h in hist) or 1
        unit, div = capacity.nice_scale(mx)
        top = mx * 1.15
        L, R, T, B = 70, w - 20, 20, 190
        for i in range(5):
            yv = top * i / 4
            y = B - (B - T) * i / 4
            z.create_line(L, y, R, y, fill=C['gr2'])
            z.create_text(L - 6, y, text=f'{yv / div:,.1f} {unit}', anchor='e', font=F['small'], fill=C['muted'])
        pts = []
        for i, h in enumerate(hist):
            x = L + (R - L) * (i / max(1, len(hist) - 1))
            y = B - (B - T) * h['bucket_bytes'] / top
            pts.append((x, y))
        if len(pts) > 1:
            z.create_line(*[v for p in pts for v in p], fill=C['dev'], width=2)
        for (x, y), h in zip(pts, hist):
            z.create_oval(x - 4, y - 4, x + 4, y + 4, fill=C['dev'], outline='white', width=2)
        z.create_text(L, B + 16, text=hist[0]['time'][:16], anchor='w', font=F['small'], fill=C['muted'])
        z.create_text(R, B + 16, text=hist[-1]['time'][:16] + trf('  •  son: {}', human(hist[-1]["bucket_bytes"])), anchor='e', font=F['small'], fill=C['ink'])

    def save_limits(self):
        try:
            capacity.save_limits(*(v.get().strip().replace(',', '.') for v in self.lim))
        except ValueError as e:
            return messagebox.showerror(tr('Kapasite'), str(e))
        self.refresh()

    def edit_other(self):
        sel = self.ot.selection()
        old = self.acc['others'][int(sel[0])] if len(sel) == 1 else {}
        w = tk.Toplevel(self.app.root)
        w.title(tr('Kova ekle / düzenle'))
        w.transient(self.app.root)
        w.grab_set()
        name = tk.StringVar(value=old.get('name', ''))
        size = tk.StringVar(value=str(old['bytes'] / capacity.GB) if old.get('bytes') is not None else '')
        account = tk.StringVar(value={True: tr('Evet'), False: tr('Hayır'), None: tr('Bilinmiyor')}[old.get('same_account')])
        for i, (label, var) in enumerate(((tr('Kova adı'), name), (tr('Boyut (GB, ondalık)'), size))):
            ttk.Label(w, text=label).grid(row=i, column=0, padx=12, pady=8, sticky='w')
            ttk.Entry(w, textvariable=var, width=42).grid(row=i, column=1, padx=12, pady=8)
        ttk.Label(w, text=tr('Aynı Cloudflare hesabı mı?')).grid(row=2, column=0, padx=12, sticky='w')
        ttk.Combobox(w, textvariable=account, values=[tr('Evet'),tr('Hayır'),tr('Bilinmiyor')], state='readonly').grid(row=2, column=1, padx=12, sticky='ew')
        ttk.Label(w, text=tr('Bilinmiyorsa kapasite hesabına dahil edilir. Boş boyut = bilinmiyor.')).grid(row=3, column=0, columnspan=2, padx=12, pady=8)
        def save():
            from decimal import Decimal, InvalidOperation
            try:
                nm = name.get().strip()
                if not nm: raise ValueError(tr('Kova adı boş olamaz.'))
                v = Decimal(size.get().strip().replace(',', '.')) if size.get().strip() else None
                if v is not None and (not v.is_finite() or v < 0): raise ValueError(tr('Geçerli bir boyut girin.'))
                bs = int(v * capacity.GB) if v is not None else None
                if any(o['name'] == nm and o['name'] != old.get('name') for o in self.acc['others']):
                    raise ValueError(tr('Bu kova zaten kayıtlı; mevcut satırı düzenleyin.'))
                others = [o for o in self.acc['others'] if o['name'] != old.get('name')]
                same = {tr('Evet'): True, tr('Hayır'): False, tr('Bilinmiyor'): None}[account.get()]
                others.append({'name': nm, 'bytes': bs, 'source': 'kullanıcı girişi ' + datetime.date.today().isoformat(), 'same_account': same})
                self.db.set_setting('other_buckets', others)
            except (ValueError, InvalidOperation, OverflowError) as e:
                return messagebox.showerror(tr('Kova'), str(e), parent=w)
            w.destroy()
            self.refresh()
        ttk.Button(w, text=tr('Kaydet'), command=save, style='Accent.TButton').grid(row=4, column=0, padx=12, pady=10)
        ttk.Button(w, text=tr('İptal'), command=w.destroy).grid(row=4, column=1, padx=12, pady=10, sticky='e')

    def del_other(self):
        sel = self.ot.selection()
        if sel:
            others = [o for i, o in enumerate(self.acc['others']) if str(i) not in sel]
            self.db.set_setting('other_buckets', others)
            self.refresh()

    def try_measure(self):
        def work():
            c = self.svc.creds()
            return capacity.measure_other_buckets(c, c.bucket)

        def done(r):
            res, msg = r
            if res is None:
                return messagebox.showinfo(tr('Diğer kovalar'), msg)
            self.db.set_setting('other_buckets', res)
            self.refresh()
        self.app.run(tr('Diğer kovaları ölçme'), work, done)
