"""Cihazlar ve eşitleme sayfası."""
import subprocess, sys, tkinter as tk
from tkinter import ttk, messagebox, filedialog

from .. import sync, multidevice, device, paths
from .theme import C, F, Scroll, card, lbl, tree, autowrap
from .pages_projects import Page
from ..i18n import tr, trf, msg as loc


def _short(value):
    return str(value or '—')[:16].replace('T', ' ')


class Devices(Page):
    title = tr('Cihazlar ve eşitleme')

    def build(self, f):
        sc = Scroll(f)
        sc.pack(fill='both', expand=True, padx=14)
        b = sc.body
        c = card(b, bg=C['em2'])
        c.pack(fill='x', padx=6, pady=6)
        lbl(c, tr('Proje hafızası eşitlemesi'), F['h3'], bg=C['em2']).pack(anchor='w')
        self.info = lbl(c, '', F['small'], bg=C['em2'])
        self.info.pack(anchor='w', fill='x')
        autowrap(self.info)
        row = tk.Frame(c, bg=C['em2'])
        row.pack(anchor='w', pady=4)
        ttk.Button(row, text=tr('Şimdi eşitle'), style='Accent.TButton', command=self.sync_now).pack(side='left')
        self.auto = tk.IntVar()
        ttk.Checkbutton(row, text=tr('Otomatik eşitle (uygulama açıkken, 30 dk)'), variable=self.auto,
                        command=lambda: self.db.set_setting('auto_sync', bool(self.auto.get()))).pack(side='left', padx=10)
        ttk.Button(row, text=tr('Kurulum sihirbazı…'), command=self.wizard).pack(side='left')
        note = lbl(c, tr(('Yalnız proje hafızası eşitlenir (görevler, oturumlar, kararlar, yedek geçmişi). Proje dosyaları indirilmez; '
                      'dosyalar aşağıdaki geri yükleme ile ayrıca ve yalnız seçtiğiniz projeler için alınır.')), F['small'], C['ink2'], C['em2'])
        note.pack(anchor='w', fill='x')
        autowrap(note)

        c2 = card(b)
        c2.pack(fill='x', padx=6, pady=6)
        lbl(c2, tr('Bağlı cihazlar'), F['h3'], bg=C['white']).pack(anchor='w')
        fr, self.devs = tree(c2, [('n', tr('Cihaz')), ('s', tr('Son görülme')), ('b', tr('Son otomatik yedek')), ('o', tr('Açık oturumlar'))],
                             {'n': 200, 's': 150, 'b': 260, 'o': 420}, height=3)
        fr.pack(fill='x')

        c3 = card(b, bg=C['bl2'])
        c3.pack(fill='x', padx=6, pady=6)
        lbl(c3, tr('Projeler — bu bilgisayardaki klasör'), F['h3'], bg=C['bl2']).pack(anchor='w')
        fr, self.proj = tree(c3, [('n', tr('Proje')), ('f', tr('Bu cihazdaki klasör')), ('o', tr('Diğer cihazdaki klasör')), ('s', tr('Eşitleme')), ('q', tr('ARYA yedek onayı'))],
                             {'n': 230, 'f': 330, 'o': 330, 's': 90, 'q': 110}, height=10)
        fr.pack(fill='x', pady=4)
        row = tk.Frame(c3, bg=C['bl2'])
        row.pack(anchor='w')
        ttk.Button(row, text=tr('Yerel klasör seç…'), command=self.folder).pack(side='left')
        ttk.Button(row, text=tr('Eşitlemeye dahil / hariç'), command=self.toggle_sync).pack(side='left', padx=6)
        ttk.Button(row, text=tr('Sesli/uzaktan yedek kapsamını onayla (B)'), command=self.approve).pack(side='left')

        c4 = card(b, bg=C['pu2'])
        c4.pack(fill='x', padx=6, pady=6)
        lbl(c4, tr('Arşivdeki yedekler — cihaz bazında'), F['h3'], bg=C['pu2']).pack(anchor='w')
        fr, self.arch = tree(c4, [('d', tr('Cihaz')), ('p', tr('Proje')), ('t', tr('Zaman')), ('k', tr('Profil')), ('c', tr('Parça'))],
                             {'d': 190, 'p': 330, 't': 150, 'k': 70, 'c': 120}, height=10)
        fr.pack(fill='x', pady=4)
        row = tk.Frame(c4, bg=C['pu2'])
        row.pack(anchor='w')
        ttk.Button(row, text=tr('Arşivi listele'), command=self.list_archive).pack(side='left')
        ttk.Button(row, text=tr('Seçili yedeği BOŞ klasöre geri yükle…'), command=self.restore).pack(side='left', padx=6)

        c5 = card(b)
        c5.pack(fill='x', padx=6, pady=6)
        lbl(c5, tr('Çelişen değişiklikler (iki kayıt da korunur)'), F['h3'], bg=C['white']).pack(anchor='w')
        fr, self.conf = tree(c5, [('t', tr('Bulunma')), ('p', tr('Proje')), ('h', tr('Hedef')), ('a', tr('Bu cihaz')), ('b', tr('Diğer cihaz')), ('u', tr('Geçerli olan'))],
                             {'t': 140, 'p': 200, 'h': 150, 'a': 230, 'b': 230, 'u': 110}, height=4)
        fr.pack(fill='x')
        self.groups = []

    def refresh(self, **kw):
        state, remote = sync.load_state(), sync.load_remote()['devices']
        last = state.get('last') or {}
        status = {None: tr('Henüz eşitlenmedi'), 'ok': tr('Başarılı'), 'error': tr('HATA: ') + loc(str(state.get('error')))}[state.get('result')]
        self.info.configure(text=trf('Bu cihaz: {} ({})\nSon başarılı eşitleme: {} • Durum: {}\nSon eşitlemede gelen olay: {} • yeni proje: {} • giden olay: {} • yeni çelişki: {}', device.name(self.db), device.ensure_id(), _short(state.get('last_sync')), status, last.get('incoming', '—'), last.get('projects_new', '—'), last.get('outgoing', '—'), last.get('conflicts', '—')))
        self.auto.set(1 if self.db.setting('auto_sync') else 0)
        self.devs.delete(*self.devs.get_children())
        for d in remote.values():
            st = d.get('status') or {}
            job = st.get('last_scheduled')
            self.devs.insert('', 'end', values=(d['name'], _short(d.get('last_seen')), f"{_short(job['time'])} {loc(job['result'])}" if job else tr('kayıt yok'),
                                                ', '.join(f"{x['project']} ({x['agent']})" for x in st.get('open_sessions') or []) or '—'))
        skip = sync.excluded(self.db)
        selected = self.proj.selection()
        self.proj.delete(*self.proj.get_children())
        for p in self.db.projects():
            pid = p['project_id']
            other = '; '.join(f"{d['name']}: {d['paths'][pid]}" for d in remote.values() if pid in (d.get('paths') or {}))
            self.proj.insert('', 'end', iid=pid, values=(p['name'], self.svc.primary(pid) or tr('tanımlı değil'), other or '—',
                                                         tr('hariç') if pid in skip else tr('dahil'), tr('var') if self.db.setting(f'quick_backup:{pid}') else '—'))
        if selected and self.proj.exists(selected[0]):
            self.proj.selection_set(selected[0])
        self.conf.delete(*self.conf.get_children())
        for x in reversed(state.get('conflicts') or []):
            self.conf.insert('', 'end', values=(_short(x.get('found')), x.get('project'), loc(x.get('target')), x.get('local'), x.get('remote'), loc(x.get('applied'))))

    def _selected(self):
        sel = self.proj.selection()
        if len(sel) != 1:
            messagebox.showwarning(tr('Cihazlar'), tr('Listeden bir proje seçin.'))
            return None
        return sel[0]

    def sync_now(self):
        if not messagebox.askyesno(tr('Eşitleme'), tr('Proje hafızası (eşitlemeye dahil projeler) şifreli ortak arşive yazılacak ve diğer cihazın güncellemeleri alınacak. Devam edilsin mi?')):
            return
        self.app.run(tr('Hafıza eşitleme'), lambda: sync.sync_now(self.svc),
                     lambda r: (self.refresh(), messagebox.showinfo(tr('Eşitleme'), trf('Gelen olay: {} • yeni proje: {} • giden olay: {} • çelişki: {}', r['incoming'], r['projects_new'], r['outgoing'], r['conflicts']))))

    def wizard(self):
        exe = sys.executable
        subprocess.Popen([exe, str(paths.APP_DIR / 'spv_wizard.py')], cwd=str(paths.APP_DIR), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def folder(self):
        pid = self._selected()
        if not pid:
            return
        chosen = filedialog.askdirectory(title=tr('Bu projenin BU bilgisayardaki klasörü'))
        if not chosen:
            return
        try:
            multidevice.assign_folder(self.svc, pid, chosen)
        except (OSError, ValueError) as e:
            return self.app.error(tr('Klasör'), e)
        self.refresh()

    def toggle_sync(self):
        pid = self._selected()
        if pid:
            skip = sync.excluded(self.db)
            skip ^= {pid}
            self.db.set_setting('sync_excluded', sorted(skip))
            self.refresh()

    def approve(self):
        pid = self._selected()
        if not pid:
            return
        try:
            files = [m for m in self.svc.manifests(pid, 'B')]
            count = sum(len(m.included) for m in files)
            size = sum(m.totals()['bytes'] for m in files)
            if not messagebox.askyesno(tr('Yedek onayı'), trf('{}: B profili, {:,} dosya, {:,.1f} MB.\n\nARYA "bu projeyi yedekle" dediğinde (sizden sözlü onay alarak) bu kapsam yedeklensin mi? Kapsam değişirse yeniden onay istenir.', self.db.project(pid)['name'], count, size / 1e6)):
                return
            multidevice.approve_quick_backup(self.svc, pid, 'B')
        except Exception as e:  # noqa: BLE001
            return self.app.error(tr('Yedek onayı'), e)
        self.refresh()

    def list_archive(self):
        def done(groups):
            self.groups = groups
            self.arch.delete(*self.arch.get_children())
            for i, g in enumerate(groups):
                self.arch.insert('', 'end', iid=str(i), values=(g['host'], g['project'], _short(g['time']), g['profile'],
                                                                f"{len(g['parts'])}/{g['total']}" + ('' if g['complete'] else tr(' EKSİK'))))
        self.app.run(tr('Arşiv listeleme'), lambda: multidevice.archive_backups(self.svc), done)

    def restore(self):
        sel = self.arch.selection()
        if len(sel) != 1:
            return messagebox.showwarning(tr('Geri yükleme'), tr('Arşiv listesinden bir yedek seçin.'))
        g = self.groups[int(sel[0])]
        if not g['project_id']:
            return messagebox.showerror(tr('Geri yükleme'), tr('Bu snapshot proje kimliği taşımıyor.'))
        if g['project_id'] not in multidevice.restore_authorized(self.db):
            if not messagebox.askyesno(tr('Yetki'), trf('"{}" dosyalarını bu bilgisayara aktarmaya yetkiniz var mı ve bu projeye bu cihazda izin verilsin mi?', g['project'])):
                return
            multidevice.authorize_restore(self.db, g['project_id'])
        target = filedialog.askdirectory(title=tr('BOŞ hedef klasör seçin (mevcut dosyaların üzerine yazılmaz)'))
        if not target:
            return
        self.app.run(tr('Geri yükleme'), lambda: multidevice.restore_group(self.svc, g, target),
                     lambda r: messagebox.showinfo(tr('Geri yükleme'), trf('{} parça geri yüklendi (restic --verify):\n{}\n\nProjeyle çalışacaksanız "Yerel klasör seç" ile içindeki proje klasörünü atayın.', r['parts'], r['target'])))
