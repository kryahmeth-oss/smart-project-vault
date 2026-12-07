"""SMART PROJECT VAULT ana penceresi."""
import os, queue, threading, time, traceback, tkinter as tk
from tkinter import ttk, messagebox
from .. import paths, radar, sync, APP_TITLE, VERSION
from .theme import C, F, style, lbl
from . import pages_projects as PP, pages_backup as PB, pages_misc as PM, pages_devices as PD
from ..i18n import tr, trf, pct, patch_dialogs, msg as loc

NAV = [
    (tr('GENEL'), [('home', tr('Ana ekran'), PP.Dashboard)]),
    (tr('PROJELER'), [('radar', tr('Proje Radarı'), PP.Radar), ('prio', tr('Öncelikler'), PP.Priority), ('memory', tr('Proje Hafızası'), PP.Memory),
                  ('agents', tr('Uygulayıcılar'), PP.Agents)]),
    (tr('YEDEKLEME'), [('plan', tr('Yedekleme planı (onay)'), PB.Plan), ('manifest', tr('Seçim önizleme'), PB.ManifestPage), ('backup', tr('Yedekle / Geri yükle'), PB.BackupRestore),
                   ('schedule', tr('Zamanlama'), PB.Schedule), ('capacity', tr('Kapasite'), PB.Capacity)]),
    (tr('CİHAZLAR'), [('devices', tr('Cihazlar ve eşitleme'), PD.Devices)]),
    (tr('ANALİZ'), [('insights', tr('İstatistikler'), PM.Insights), ('settings', tr('Ayarlar'), PM.Settings), ('history', tr('İşlem geçmişi'), PM.History)]),
]


class App:
    def __init__(self, root, service):
        self.root, self.svc, self.db = root, service, service.db
        self.jobs = queue.Queue()
        self.busy = False
        self.pages, self.navbtn, self.current = {}, {}, None
        self.syncing, self.last_auto_sync = False, 0.0
        patch_dialogs()
        style(root)
        root.title(APP_TITLE)
        try:
            root.iconbitmap(str(paths.ASSETS / 'vault.ico'))
        except tk.TclError:
            pass
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(1440, int(sw * 0.9)), min(900, int(sh * 0.88))
        root.geometry(f'{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 3)}')
        root.minsize(min(1000, sw - 40), min(640, sh - 80))
        self.build()
        root.protocol('WM_DELETE_WINDOW', self.on_close)
        root.after(150, self.poll)
        root.after(30000, self.periodic)

    def build(self):
        nav = tk.Frame(self.root, bg=C['nav'], width=236)
        nav.pack(side='left', fill='y')
        nav.pack_propagate(False)
        try:
            self.logo = tk.PhotoImage(file=str(paths.ASSETS / 'logo.png'))
            self.root.iconphoto(True, self.logo)
            tk.Label(nav, image=self.logo, bg=C['nav']).pack(pady=(14, 2))
        except tk.TclError:
            pass
        tk.Label(nav, text='SMART PROJECT\nVAULT', font=('Segoe UI', 12, 'bold'), bg=C['nav'], fg=C['green'], wraplength=220, justify='center').pack()
        tk.Label(nav, text=f'Community Edition {VERSION}', font=F['small'], bg=C['nav'], fg=C['muted']).pack(pady=(0, 8))
        for group, items in NAV:
            tk.Label(nav, text=group, font=('Segoe UI', 8, 'bold'), bg=C['nav'], fg=C['muted'], anchor='w').pack(fill='x', padx=18, pady=(10, 2))
            for key, title, cls in items:
                b = tk.Label(nav, text='  ' + title, font=F['base'], bg=C['nav'], fg=C['ink'], anchor='w', padx=14, pady=5, cursor='hand2')
                b.pack(fill='x', padx=8)
                b.bind('<Button-1>', lambda e, k=key: self.show(k))
                b.bind('<Enter>', lambda e, b=b, k=key: b.configure(bg=C['nav_sel'] if self.current == k else C['nav_hover']))
                b.bind('<Leave>', lambda e, b=b, k=key: b.configure(bg=C['nav_sel'] if self.current == k else C['nav']))
                self.navbtn[key] = (b, cls)
        self.status = tk.StringVar(value=tr('Hazır'))
        bottom = tk.Frame(nav, bg=C['nav'])
        bottom.pack(side='bottom', fill='x', padx=10, pady=10)
        self.prog = ttk.Progressbar(bottom, mode='determinate', maximum=100)
        self.prog.pack(fill='x')
        tk.Label(bottom, textvariable=self.status, bg=C['nav'], fg=C['ink2'], font=F['small'], wraplength=210, justify='left', anchor='w').pack(fill='x', pady=(4, 0))
        self.main = tk.Frame(self.root, bg=C['bg'])
        self.main.pack(side='left', fill='both', expand=True)
        self.show('home')

    def show(self, key, **kw):
        for k, (b, _) in self.navbtn.items():
            b.configure(bg=C['nav_sel'] if k == key else C['nav'])
        if self.current and self.current in self.pages:
            self.pages[self.current].frame.pack_forget()
        self.current = key
        if key not in self.pages:
            cls = self.navbtn[key][1]
            frame = tk.Frame(self.main, bg=C['bg'])
            page = cls(self, frame)
            page.frame = frame
            self.pages[key] = page
        page = self.pages[key]
        page.frame.pack(fill='both', expand=True)
        try:
            page.refresh(**kw)
        except Exception as e:  # noqa: BLE001
            self.error(tr('Sayfa yenilenemedi'), e)

    # ---- arka plan işleri
    def run(self, name, fn, done=None, progress=False):
        if self.busy:
            messagebox.showinfo(APP_TITLE, tr('Devam eden işlemin bitmesini bekleyin.'), parent=self.root)
            return
        self.busy = True
        self.status.set(name + ' …')
        self.prog.configure(mode='indeterminate')
        self.prog.start(12)

        def setp(v):
            self.jobs.put(('progress', name, v, None))

        def work():
            try:
                res = fn(setp) if progress else fn()
                self.jobs.put(('done', name, res, done))
            except Exception as e:  # noqa: BLE001
                self.jobs.put(('error', name, e, traceback.format_exc()))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, name, val, extra = self.jobs.get_nowait()
                if kind == 'progress':
                    self.prog.stop()
                    self.prog.configure(mode='determinate', value=val)
                    self.status.set(f'{name} • {pct(val)}')
                    continue
                self.prog.stop()
                self.prog.configure(mode='determinate', value=0)
                self.busy = False
                if kind == 'done':
                    self.status.set(tr('Tamamlandı — ') + name)
                    if extra:
                        try:
                            extra(val)
                        except Exception as e:  # noqa: BLE001
                            self.error(name, e)
                else:
                    self.status.set(tr('Hata — ') + name)
                    self.db.record(name, 'Hata', str(val))
                    self.error(name, val)
        except queue.Empty:
            pass
        self.root.after(150, self.poll)

    def periodic(self):
        """Kontrollü periyodik tarama: uygulayıcıların protokol kayıtlarını algılar."""
        if not self.busy:
            try:
                n = radar.sync(self.db)
                if n and self.current in ('home', 'radar', 'memory'):
                    self.pages[self.current].refresh()
                    self.status.set(trf('{} yeni proje kaydı algılandı', n))
            except Exception as e:  # noqa: BLE001
                self.status.set(tr('Kayıt taraması hatası: ') + loc(str(e))[:80])
            self.auto_sync()
        self.root.after(30000, self.periodic)

    def auto_sync(self):
        """Açık seçildiyse 30 dakikada bir sessiz eşitleme; hata pencere açmaz, eşitleme ekranında görünür."""
        if self.syncing or not self.db.setting('auto_sync') or time.monotonic() - self.last_auto_sync < 1800:
            return
        self.syncing, self.last_auto_sync = True, time.monotonic()

        def work():
            try:
                sync.sync_now(self.svc)
            except Exception:  # noqa: BLE001 — sonuç sync/state.json ve işlem geçmişine yazılır
                pass
            finally:
                self.syncing = False
        threading.Thread(target=work, daemon=True).start()

    def on_close(self):
        if self.busy:
            messagebox.showwarning(APP_TITLE, tr('Devam eden işlem var (yedekleme/geri yükleme olabilir). Bitince kapatın.'), parent=self.root)
            return
        self.root.destroy()

    def error(self, title, e):
        messagebox.showerror(title, str(e)[:1500], parent=self.root)

    def open_project(self, pid):
        PP.ProjectWindow(self, pid)
