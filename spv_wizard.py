"""İlk kurulum sihirbazı: cihaz adı → proje ana klasörü → (isteğe bağlı) şifreli bulut arşivi → örnek veriler."""
import sys, threading, queue, socket, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog
from spv.i18n import tr, trf, patch_dialogs, msg as loc

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
from spv import paths, device, multidevice, sync, scan, sample, APP_TITLE  # noqa: E402
from spv.service import Service  # noqa: E402

FIELDS = (('endpoint', tr('R2 S3 adresi (https://<hesap-kimliği>.r2.cloudflarestorage.com)'), ''), ('bucket', tr('Bucket adı'), ''),
          ('access', tr('Access Key ID'), '•'), ('secret', tr('Secret Access Key'), '•'), ('password', tr('Arşiv parolası (en az 12 karakter)'), '•'),
          ('password2', tr('Arşiv parolası (tekrar; yalnız yeni arşivde)'), '•'))
BOLD = ('Segoe UI', 10, 'bold')


class Wizard:
    def __init__(self, root):
        patch_dialogs()
        self.root, self.svc, self.jobs = root, Service(), queue.Queue()
        self.svc.first_run()
        root.title(APP_TITLE + tr(' • Kurulum sihirbazı'))
        height = min(760, root.winfo_screenheight() - 90)
        root.geometry(f'780x{height}')
        f = ttk.Frame(root, padding=14)
        f.pack(fill='both', expand=True)
        # Alt düğme çubuğu küçük ekranda da görünür kalır.
        bottom = ttk.Frame(f)
        bottom.pack(side='bottom', fill='x')
        self.button = ttk.Button(bottom, text=tr('Kurulumu tamamla'), command=self.run)
        self.button.pack(anchor='w', pady=6)
        self.status = tk.StringVar(value=tr('Hazır'))
        ttk.Label(bottom, textvariable=self.status, wraplength=730, justify='left').pack(anchor='w')

        ttk.Label(f, text=tr('1. Bu bilgisayarın adı'), font=BOLD).pack(anchor='w')
        self.name = tk.StringVar(value=self.svc.db.setting('device') or socket.gethostname())
        ttk.Entry(f, textvariable=self.name, width=40).pack(anchor='w')

        ttk.Label(f, text=tr('2. Proje ana klasörünüz (her alt klasör bir proje; boş bırakılabilir)'), font=BOLD).pack(anchor='w', pady=(8, 0))
        self.projects = tk.StringVar(value=self.svc.db.setting('project_root') or '')
        self._picker(f, self.projects, lambda: filedialog.askdirectory(title=tr('Proje ana klasörü')))
        self.samples = tk.IntVar()
        ttk.Checkbutton(f, text=tr('Denemek için kurgusal örnek projeleri de yükle'), variable=self.samples).pack(anchor='w')

        ttk.Label(f, text=tr('3. Restic (şifreli yedekleme motoru)'), font=BOLD).pack(anchor='w', pady=(8, 0))
        self.exe = tk.StringVar(value=self.svc.db.setting('restic_exe') or paths.find_restic())
        self._picker(f, self.exe, lambda: filedialog.askopenfilename(filetypes=[(tr('Restic'), '*.exe')]))

        ttk.Label(f, text=tr('4. Bulut yedeği (Cloudflare R2, kendi hesabınız)'), font=BOLD).pack(anchor='w', pady=(8, 0))
        has = (paths.STATE / 'settings.dpapi').exists()
        self.mode = tk.StringVar(value='none')
        for value, text in (('none', tr('Şimdi değil') + (tr(' (kayıtlı bağlantı korunur)') if has else '')),
                            ('new', tr('Boş kovada YENİ şifreli arşiv oluştur (ilk bilgisayar)')),
                            ('join', tr('MEVCUT arşivime bağlan (ek bilgisayar)'))):
            ttk.Radiobutton(f, text=text, value=value, variable=self.mode).pack(anchor='w')
        self.values = {}
        for key, label, show in FIELDS:
            ttk.Label(f, text=label).pack(anchor='w')
            self.values[key] = tk.StringVar()
            ttk.Entry(f, textvariable=self.values[key], show=show, width=80).pack(anchor='w')
        ttk.Label(f, text=tr(('Bilgiler yalnız bu Windows kullanıcısı için DPAPI ile şifrelenir. Arşiv parolası kaybolursa yedek AÇILAMAZ; '
                          'parolayı ayrı ve güvenli bir yerde saklayın.')), wraplength=730).pack(anchor='w', pady=(4, 0))
        root.after(200, self.poll)

    def _picker(self, parent, var, ask):
        row = ttk.Frame(parent)
        row.pack(fill='x')
        ttk.Entry(row, textvariable=var, width=80).pack(side='left')
        ttk.Button(row, text='…', width=3, command=lambda: var.set(ask() or var.get())).pack(side='left')

    def run(self):
        mode, data = self.mode.get(), {k: v.get() for k, v in self.values.items()}
        root, exe, samples = self.projects.get().strip(), self.exe.get().strip(), bool(self.samples.get())
        confirm = data.pop('password2')
        if root and not Path(root).is_dir():
            return messagebox.showerror(tr('Projeler'), tr('Proje ana klasörü bulunamadı.'))
        if mode != 'none' and not Path(exe).is_file():
            return messagebox.showerror(tr('Restic'), tr('Restic çalıştırılabilir dosyasını seçin (KURULUM.bat indirir).'))
        if mode == 'new' and data['password'] != confirm:
            return messagebox.showerror(tr('Arşiv parolası'), tr('İki parola alanı aynı değil.'))
        try:
            multidevice.prepare_device(self.svc, self.name.get(), joining=mode == 'join')
        except ValueError as e:
            return messagebox.showerror(tr('Cihaz'), str(e))
        if exe:
            self.svc.db.set_setting('restic_exe', exe)
        self.button.configure(state='disabled')
        self.status.set(tr('Çalışıyor…'))

        def work():
            try:
                lines = []
                if root:
                    self.jobs.put(('status', tr('Projeler taranıyor…')))
                    r = scan.scan_root(self.svc, root)
                    lines.append(trf('{} yeni proje eklendi, {} klasör atlandı.', r['created'], len(r['skipped'])))
                if samples:
                    lines.append(trf('{} örnek proje eklendi.', sample.load(self.svc)))
                if mode != 'none':
                    self.jobs.put(('status', tr('Bulut bağlantısı doğrulanıyor…')))
                    count = multidevice.connect_archive(self.svc, create=mode == 'new', **data)
                    lines.append(trf('Bulut arşivine bağlandı ({} snapshot).', count))
                    if mode == 'join':
                        self.jobs.put(('status', tr('Proje hafızası eşitleniyor…')))
                        r = sync.sync_now(self.svc)
                        lines.append(trf('Gelen olay: {}, yeni proje: {}, diğer cihaz: {}.', r['incoming'], r['projects_new'], r['devices']))
                self.jobs.put(('done', tr('Kurulum tamamlandı.\n') + '\n'.join(lines)))
            except Exception as e:  # noqa: BLE001
                self.jobs.put(('error', loc(str(e))[:700]))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, text = self.jobs.get_nowait()
                self.status.set(text)
                if kind != 'status':
                    self.button.configure(state='normal')
                if kind == 'done':
                    for key in ('secret', 'password', 'password2'):
                        self.values[key].set('')
                    messagebox.showinfo(tr('Kurulum'), text + tr('\n\nUygulamayı BASLAT.bat ile açın.'))
                elif kind == 'error':
                    messagebox.showerror(tr('Kurulum'), text)
        except queue.Empty:
            pass
        self.root.after(200, self.poll)


if __name__ == '__main__':
    paths.ensure()
    device.ensure_id()
    window = tk.Tk()
    Wizard(window)
    window.mainloop()
