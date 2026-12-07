"""Açık zümrüt / açık mavi / açık mor / açık gri / beyaz tema ve ortak bileşenler."""
import tkinter as tk
from tkinter import ttk
from ..i18n import tr, trf, pct, LANG

C = {'bg': '#f5faf8', 'nav': '#e3f1ec', 'nav_hover': '#d3ebe2', 'nav_sel': '#c4e6d8', 'green': '#187f68', 'green_d': '#0f5f4e',
     'em': '#d1fae5', 'em2': '#ecfdf5', 'bl': '#dbeafe', 'bl2': '#eff6ff', 'pu': '#ede9fe', 'pu2': '#f5f3ff', 'gr': '#f1f3f5', 'gr2': '#e2e6ea',
     'white': '#ffffff', 'ink': '#183e39', 'ink2': '#46605c', 'muted': '#6b7f7c', 'line': '#dfe8e5',
     'dev': '#10b981', 'ver': '#3b82f6', 'ready': '#b45fd0', 'track': '#e8eeec',
     'good': '#047857', 'warn': '#b45309', 'crit': '#b91c1c', 'warn_bg': '#fef3c7', 'crit_bg': '#fee2e2'}
F = {}


def init_fonts(root):
    base = ('Segoe UI', 10)
    F.update(base=base, small=('Segoe UI', 9), bold=('Segoe UI', 10, 'bold'), h1=('Segoe UI', 17, 'bold'), h2=('Segoe UI', 13, 'bold'),
             h3=('Segoe UI', 11, 'bold'), kpi=('Segoe UI', 20, 'bold'), mono=('Consolas', 9))


def style(root):
    init_fonts(root)
    s = ttk.Style(root)
    try:
        s.theme_use('clam')
    except tk.TclError:
        pass
    root.configure(bg=C['bg'])
    s.configure('.', background=C['bg'], foreground=C['ink'], font=F['base'])
    s.configure('TFrame', background=C['bg'])
    s.configure('Card.TFrame', background=C['white'], relief='flat')
    s.configure('TLabel', background=C['bg'], foreground=C['ink'])
    s.configure('Card.TLabel', background=C['white'])
    s.configure('Muted.TLabel', foreground=C['muted'])
    s.configure('H1.TLabel', font=F['h1'], foreground=C['ink'])
    s.configure('H2.TLabel', font=F['h2'])
    s.configure('TButton', background=C['white'], foreground=C['ink'], bordercolor=C['gr2'], focusthickness=1, padding=(10, 5))
    s.map('TButton', background=[('active', C['gr']), ('disabled', C['gr'])], foreground=[('disabled', C['muted'])])
    s.configure('Accent.TButton', background=C['green'], foreground='white', bordercolor=C['green'])
    s.map('Accent.TButton', background=[('active', C['green_d']), ('disabled', C['gr2'])])
    s.configure('Treeview', background='white', fieldbackground='white', rowheight=int(root.winfo_fpixels('0.27i')), bordercolor=C['line'])
    s.configure('Treeview.Heading', background=C['gr'], foreground=C['ink2'], font=F['bold'], relief='flat')
    s.map('Treeview', background=[('selected', C['bl'])], foreground=[('selected', C['ink'])])
    s.configure('TNotebook', background=C['bg'], borderwidth=0)
    s.configure('TNotebook.Tab', padding=(12, 5), background=C['gr'])
    s.map('TNotebook.Tab', background=[('selected', C['white'])])
    s.configure('TEntry', fieldbackground='white', bordercolor=C['gr2'])
    s.configure('TCombobox', fieldbackground='white')
    s.configure('Horizontal.TProgressbar', background=C['green'], troughcolor=C['track'])
    return s


class Scroll(ttk.Frame):
    """Dikey kaydırılabilir çerçeve; içerik genişliği pencereye uyar (yatay kesilme olmaz)."""

    def __init__(self, parent, bg=None, **kw):
        super().__init__(parent, **kw)
        self.canvas = tk.Canvas(self, bg=bg or C['bg'], highlightthickness=0, bd=0)
        self.vs = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.body = tk.Frame(self.canvas, bg=bg or C['bg'])
        self.win = self.canvas.create_window((0, 0), window=self.body, anchor='nw')
        self.canvas.configure(yscrollcommand=self.vs.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.vs.pack(side='right', fill='y')
        self.body.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.canvas.bind('<Enter>', lambda e: self.canvas.bind_all('<MouseWheel>', self._wheel))
        self.canvas.bind('<Leave>', lambda e: self.canvas.unbind_all('<MouseWheel>'))

    def _wheel(self, e):
        if self.canvas.winfo_exists():
            self.canvas.yview_scroll(int(-e.delta / 120), 'units')


def card(parent, bg=None, pad=12):
    f = tk.Frame(parent, bg=bg or C['white'], highlightbackground=C['line'], highlightthickness=1, padx=pad, pady=pad)
    return f


def lbl(parent, text='', font=None, fg=None, bg=None, wrap=None, **kw):
    bgc = bg or parent.cget('bg') if isinstance(parent, tk.Frame) or isinstance(parent, tk.Canvas) else (bg or C['bg'])
    l = tk.Label(parent, text=text, font=font or F['base'], fg=fg or C['ink'], bg=bgc, justify='left', anchor='w', **kw)
    if wrap:
        l.configure(wraplength=wrap)
    return l


def autowrap(label, margin=24):
    """Etiketi kapsayıcı genişliğine göre sarar (kesilmeyi önler)."""
    def f(e):
        label.configure(wraplength=max(120, e.width - margin))
    label.master.bind('<Configure>', f, add='+')


class Triple(tk.Canvas):
    """Üç ilerleme çubuğu: geliştirme / doğrulanmış / kullanıma hazırlık. Bilinmiyorsa açıkça yazar."""
    LABELS = (('dev', tr('Geliştirme'), 'dev'), ('verified', tr('Doğrulanmış'), 'ver'), ('readiness', tr('Kullanıma hazırlık'), 'ready'))

    def __init__(self, parent, prog, manual=None, bg=None, **kw):
        self.bgc = bg or parent.cget('bg')
        super().__init__(parent, height=87 if manual else 78, bg=self.bgc, highlightthickness=0, **kw)
        self.prog, self.manual = prog, manual
        self.bind('<Configure>', lambda e: self.draw())

    def draw(self):
        self.delete('all')
        w = max(self.winfo_width(), 160)
        lw = 132
        for i, (k, name, col) in enumerate(self.LABELS):
            y = 6 + i * 24
            self.create_text(0, y + 7, text=name, anchor='w', font=F['small'], fill=C['ink2'])
            x0, x1 = lw, w - 52
            self.create_rectangle(x0, y + 2, x1, y + 15, fill=C['track'], outline='')
            v = self.prog.get(k) if self.prog and self.prog.get('known') else None
            if v is None:
                self.create_text(w - 2, y + 7, text=tr('bilinmiyor'), anchor='e', font=F['small'], fill=C['muted'])
            else:
                if v > 0:
                    self.create_rectangle(x0, y + 2, x0 + (x1 - x0) * v / 100, y + 15, fill=C[col], outline='')
                self.create_text(w - 2, y + 7, text=pct(v), anchor='e', font=F['bold'], fill=C['ink'])
        if self.manual:
            self.create_text(lw, 74, text=trf('Manuel tahmin: %{:.0f} (kanıta dayalı değil)', self.manual['value']), anchor='w', font=F['small'], fill=C['warn'])


def badge(parent, text, kind='gr'):
    colors = {'em': (C['em'], C['good']), 'bl': (C['bl'], '#1e40af'), 'pu': (C['pu'], '#6d28d9'), 'warn': (C['warn_bg'], C['warn']),
              'crit': (C['crit_bg'], C['crit']), 'gr': (C['gr'], C['ink2'])}
    bgc, fg = colors.get(kind, colors['gr'])
    return tk.Label(parent, text=' ' + text + ' ', bg=bgc, fg=fg, font=F['small'], padx=4, pady=1)


def tree(parent, cols, widths=None, height=12, stretch_last=True):
    fr = ttk.Frame(parent)
    t = ttk.Treeview(fr, columns=[c for c, _ in cols], show='headings', height=height)
    for i, (c, title) in enumerate(cols):
        t.heading(c, text=title)
        t.column(c, width=(widths or {}).get(c, 120), stretch=True if (stretch_last and i == len(cols) - 1) or (widths or {}).get(c, 0) > 250 else False,
                 anchor='e' if title.startswith((tr('Boyut'), tr('Dosya'), tr('Puan'), '%', tr('Yerel'), tr('Bulut'), tr('Tahmin'))) else 'w')
    ys = ttk.Scrollbar(fr, orient='vertical', command=t.yview)
    xs = ttk.Scrollbar(fr, orient='horizontal', command=t.xview)
    t.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
    t.grid(row=0, column=0, sticky='nsew')
    ys.grid(row=0, column=1, sticky='ns')
    xs.grid(row=1, column=0, sticky='ew')
    fr.rowconfigure(0, weight=1)
    fr.columnconfigure(0, weight=1)
    return fr, t


def human(b):
    if b is None:
        return '—'
    b = float(b)
    for unit, d in (('GB', 1e9), ('MB', 1e6), ('KB', 1e3)):
        if abs(b) >= d:
            text = f'{b / d:,.2f} {unit}'
            return text.replace(',', 'X').replace('.', ',').replace('X', '.') if LANG == 'tr' else text
    return f'{int(b)} B'
