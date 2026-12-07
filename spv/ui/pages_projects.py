"""Proje sayfaları: Ana ekran, Radar, Öncelikler, Hafıza, Uygulayıcılar, Proje penceresi."""
import os, json, subprocess, datetime, math, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog, simpledialog
from .. import radar, protocol as P, agents, capacity, plans
from ..memory import memory_answers, build_prompt, combine_prompt, progress_text
from .theme import C, F, Scroll, card, lbl, Triple, badge, tree, human, autowrap
from ..i18n import tr, trf, pct, msg as loc

STATUS_KIND = {'active': 'em', 'testing': 'bl', 'critical': 'crit', 'waiting_quota': 'warn', 'waiting_approval': 'pu', 'done': 'em',
               'archived': 'gr', 'on_hold': 'gr', 'to_continue': 'bl', 'planning': 'pu'}
VERSION_KIND = {'last_working': tr('Son çalışan'), 'last_dev': tr('Son geliştirilen'), 'live': tr('Canlı yayınlanan'), 'last_verified': tr('Son doğrulanmış'),
                'old': tr('Eski'), 'candidate': tr('Aday / ilişkili sürüm'), 'current': tr('Güncel')}


def st_label(s):
    return P.PROJECT_STATE_TR.get(s, tr('Belirlenmedi')) if s else tr('Belirlenmedi')


def show_progress(parent, view, bg):
    revision = view['revision']
    if not view['continuous']:
        Triple(parent, view['prog'], view['manual'], bg=bg).pack(fill='x', pady=(6, 2))
        return
    if revision:
        lbl(parent, trf('Mevcut revizyon · {}', revision['title']), F['small'], bg=bg, wrap=350).pack(anchor='w', pady=(5, 0))
        Triple(parent, revision['progress'], bg=bg).pack(fill='x', pady=(4, 2))
    if view['manual']:
        lbl(parent, trf('Manuel genel tahmin %{:g}', view['manual']['value']), F['small'], C['warn'], bg).pack(anchor='w')


def open_path(p):
    p = os.path.expandvars(str(p))
    if os.path.isdir(p):
        os.startfile(p)
    elif os.path.exists(p):
        subprocess.Popen(['explorer', '/select,', p])
    else:
        raise FileNotFoundError(p)


class Page:
    title = ''

    def __init__(self, app, frame):
        self.app, self.db, self.svc = app, app.db, app.svc
        self.frame = frame
        head = tk.Frame(frame, bg=C['bg'])
        head.pack(fill='x', padx=22, pady=(16, 6))
        tk.Label(head, text=self.title, font=F['h1'], bg=C['bg'], fg=C['ink']).pack(side='left')
        self.head = head
        self.build(frame)

    def build(self, f):
        pass

    def refresh(self, **kw):
        pass


# ===================================================================== Ana ekran
class Dashboard(Page):
    title = tr('Ana ekran')

    def build(self, f):
        self.sc = Scroll(f)
        self.sc.pack(fill='both', expand=True, padx=14)
        ttk.Button(self.head, text=tr('Yenile'), command=self.refresh).pack(side='right')

    def refresh(self, **kw):
        b = self.sc.body
        for w in b.winfo_children():
            w.destroy()
        views = {p['project_id']: radar.project_view(self.db, p['project_id']) for p in self.db.projects()}
        prio = radar.priority(self.db)
        if not views:
            lbl(b, tr('Henüz proje yok. Ayarlar → "Proje ana klasörünü tara" ile kendi projelerinizi ekleyin veya örnek projeleri yükleyin.'),
                F['bold'], C['green']).pack(anchor='w', padx=4, pady=6)
        def cnt(fn):
            return sum(1 for v in views.values() if fn(v))
        act = cnt(lambda v: v['p']['status'] in ('active', 'testing', 'to_continue'))
        near = cnt(lambda v: v['prog']['known'] and v['prog']['dev'] >= 70 and not any(i['severity'] == 'critical' for i in v['open_issues']) and v['p']['status'] != 'done')
        done = cnt(lambda v: v['p']['status'] == 'done')
        wait = cnt(lambda v: v['p']['status'] in ('on_hold', 'waiting_quota', 'waiting_approval'))
        crit = cnt(lambda v: v['p']['status'] == 'critical' or any(i['severity'] == 'critical' for i in v['open_issues']))
        approved = self.db.one("SELECT id FROM plans WHERE kind='approved' ORDER BY id DESC LIMIT 1")
        archived = {r['project_id'] for r in self.db.q("SELECT DISTINCT project_id FROM backups WHERE verified=1 AND repo_scope='r2'")}
        waiting = self.db.q("SELECT project_id, option FROM plan_items WHERE plan_id=? AND option IN ('A','B','C')",
                            (approved['id'],)) if approved else []
        archived_profiles = {(r['project_id'], r['profile']) for r in self.db.q(
            "SELECT DISTINCT project_id, profile FROM backups WHERE verified=1 AND repo_scope='r2'")}
        bneed = sum((r['project_id'], r['option']) not in archived_profiles for r in waiting)
        inventory_missing = len(set(views) - archived)
        unknown = cnt(lambda v: not v['continuous'] and not v['prog']['known'])
        kp = tk.Frame(b, bg=C['bg'])
        kp.pack(fill='x', pady=(4, 10))
        tiles = [(tr('Aktif proje'), act, tr('Aktif / test / devam edilecek'), C['em2']), (tr('Bitmeye yakın'), near, tr('geliştirme ≥ %70, kritik sorun yok'), C['bl2']),
                 (tr('Tamamlanan'), done, '', C['white']), (tr('Bekleyen'), wait, tr('beklemede / kota / onay'), C['pu2']),
                 (tr('Kritik sorunlu'), crit, '', C['crit_bg'] if crit else C['white']),
                 (tr('Onaylı planda bekleyen'), bneed if approved else '—', tr('seçili profilde R2 kaydı yok'), C['warn_bg'] if bneed else C['white']),
                 (tr('Envanterde yedeği yok'), inventory_missing, tr('doğrulanmış R2 kaydı yok'), C['warn_bg'] if inventory_missing else C['white']),
                 (tr('İlerlemesi bilinmiyor'), unknown, tr('görev planı tanımlanmamış'), C['gr'])]
        for i, (t, v, h, bg) in enumerate(tiles):
            c = card(kp, bg=bg)
            c.grid(row=i // 4, column=i % 4, sticky='nsew', padx=4, pady=3)
            kp.columnconfigure(i % 4, weight=1, uniform='radar')
            lbl(c, t, F['small'], C['muted'], bg).pack(anchor='w')
            lbl(c, str(v), F['kpi'], C['ink'], bg).pack(anchor='w')
            if h:
                lbl(c, h, F['small'], C['muted'], bg, wrap=170).pack(anchor='w')
        row = tk.Frame(b, bg=C['bg'])
        row.pack(fill='both', expand=True)
        row.columnconfigure(0, weight=3)
        row.columnconfigure(1, weight=2)
        # bugünün önerileri
        c1 = card(row)
        c1.grid(row=0, column=0, sticky='nsew', padx=4, pady=4)
        lbl(c1, tr('Bugünün çalışma önerileri'), F['h3'], bg=C['white']).pack(anchor='w')
        shown = [r for r in prio if r['score'] is not None][:6]
        if not shown:
            lbl(c1, tr('Öneri için önem/aciliyet/teslim tarihi veya görev planı girin (Öncelikler). Bilinmeyen değerler uydurulmaz.'), F['small'], C['muted'], C['white'], wrap=560).pack(anchor='w')
        for r in shown:
            fr = tk.Frame(c1, bg=C['white'])
            fr.pack(fill='x', pady=3)
            lk = lbl(fr, f"{r['name']}", F['bold'], C['green'], C['white'], cursor='hand2')
            lk.pack(anchor='w')
            lk.bind('<Button-1>', lambda e, pid=r['project_id']: self.app.open_project(pid))
            lbl(fr, trf('puan {} • ', r['score']) + ('; '.join(r['reasons']) or tr('gerekçe yok')) + (trf('  • bilinmeyen: {}', ', '.join(r['unknown'][:4])) if r['unknown'] else ''),
                F['small'], C['ink2'], C['white'], wrap=600).pack(anchor='w')
        # R2 durumu
        c2 = card(row, bg=C['bl2'])
        c2.grid(row=0, column=1, sticky='nsew', padx=4, pady=4)
        acc = capacity.account(self.db)
        lbl(c2, tr('R2 kullanım durumu'), F['h3'], bg=C['bl2']).pack(anchor='w')
        for k, v in ((tr('Yedek kovası (son ölçüm)'), human(acc['bucket']) + (f" • {acc['bucket_measured'][:16]}" if acc['bucket_measured'] else '')),
                     (tr('Diğer kovalar') + (tr(' (doğrulanmamış)') if acc['others_unverified'] else ''), human(acc['other_bytes'])),
                     (tr('Hesap toplamı (tahmini)'), human(acc['account_total'])), (capacity.gb(capacity.LIMIT) + tr(' sınıra kalan'), human(acc['remaining_to_limit']))):
            fr = tk.Frame(c2, bg=C['bl2'])
            fr.pack(fill='x')
            lbl(fr, k, F['small'], C['ink2'], C['bl2']).pack(side='left')
            lbl(fr, v, F['bold'], bg=C['bl2']).pack(side='right')
        ttk.Button(c2, text=tr('Kapasite ekranı'), command=lambda: self.app.show('capacity')).pack(anchor='w', pady=(8, 0))
        # son oturumlar
        c3 = card(row)
        c3.grid(row=1, column=0, sticky='nsew', padx=4, pady=4)
        lbl(c3, tr('Son geliştirme oturumları'), F['h3'], bg=C['white']).pack(anchor='w')
        evs = self.db.q("SELECT e.time,e.type,e.agent,p.name,e.payload_json FROM events e JOIN projects p USING(project_id) WHERE e.type IN ('session_start','session_end','checkpoint') ORDER BY e.time DESC LIMIT 8")
        if not evs:
            lbl(c3, tr('Henüz oturum kaydı yok.'), F['small'], C['muted'], C['white']).pack(anchor='w')
        for e in evs:
            d = json.loads(e['payload_json'] or '{}')
            lbl(c3, f"{e['time'][:16]}  {e['name']} • {e['agent']} • {({'session_start': tr('başladı'), 'session_end': tr('bitti'), 'checkpoint': tr('ara kayıt')})[e['type']]}"
                    + (f" — {P.redact(d.get('summary') or d.get('goal') or '')[:110]}"), F['small'], C['ink2'], C['white'], wrap=620).pack(anchor='w')
        # teslim tarihleri + bildirimler
        c4 = card(row, bg=C['pu2'])
        c4.grid(row=1, column=1, sticky='nsew', padx=4, pady=4)
        lbl(c4, tr('Yaklaşan teslim tarihleri'), F['h3'], bg=C['pu2']).pack(anchor='w')
        dl = self.db.q("SELECT name,deadline FROM projects WHERE deadline IS NOT NULL AND deadline<>'' ORDER BY deadline LIMIT 6")
        if not dl:
            lbl(c4, tr('Teslim tarihi girilmemiş (proje penceresi → Genel).'), F['small'], C['muted'], C['pu2'], wrap=380).pack(anchor='w')
        for d in dl:
            lbl(c4, f"{d['deadline']}  {d['name']}", F['small'], bg=C['pu2']).pack(anchor='w')
        nots = self.db.q('SELECT * FROM notifications WHERE seen=0 ORDER BY id DESC LIMIT 5')
        if nots:
            lbl(c4, tr('Bildirimler'), F['h3'], bg=C['pu2']).pack(anchor='w', pady=(10, 0))
            for n in nots:
                lbl(c4, f"[{n['level']}] {loc(n['text'])}", F['small'], C['crit'] if n['level'] == 'error' else C['ink2'], C['pu2'], wrap=380).pack(anchor='w')
            ttk.Button(c4, text=tr('Okundu'), command=lambda: (self.db.x('UPDATE notifications SET seen=1'), self.refresh())).pack(anchor='w', pady=4)
        row.rowconfigure(0, weight=1)
        row.rowconfigure(1, weight=1)


# ===================================================================== Radar
class Radar(Page):
    title = tr('Proje Radarı')

    def build(self, f):
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=22, pady=(0, 8))
        self.q = tk.StringVar()
        e = ttk.Entry(bar, textvariable=self.q, width=28)
        e.pack(side='left')
        e.bind('<KeyRelease>', lambda ev: self.render())
        self.fst = tk.StringVar(value=tr('Tümü'))
        ttk.Combobox(bar, textvariable=self.fst, state='readonly', width=20, values=[tr('Tümü'), tr('Belirlenmedi')] + list(P.PROJECT_STATE_TR.values())).pack(side='left', padx=6)
        self.sort = tk.StringVar(value=tr('Öncelik'))
        ttk.Combobox(bar, textvariable=self.sort, state='readonly', width=18, values=[tr('Öncelik'), tr('İlerleme (doğrulanmış)'), tr('Boyut'), tr('Son çalışma'), tr('Ad')]).pack(side='left')
        self.fst.trace_add('write', lambda *a: self.render())
        self.sort.trace_add('write', lambda *a: self.render())
        self.mode = tk.StringVar(value='kart')
        ttk.Radiobutton(bar, text=tr('Kart'), value='kart', variable=self.mode, command=self.render).pack(side='right')
        ttk.Radiobutton(bar, text=tr('Tablo'), value='tablo', variable=self.mode, command=self.render).pack(side='right', padx=6)
        self.area = tk.Frame(f, bg=C['bg'])
        self.area.pack(fill='both', expand=True, padx=14, pady=(0, 10))
        self.views = []

    def refresh(self, **kw):
        prio = {r['project_id']: r for r in radar.priority(self.db)}
        self.views = []
        for p in self.db.projects():
            v = radar.project_view(self.db, p['project_id'])
            v['prio'] = prio.get(p['project_id'], {}).get('score')
            self.views.append(v)
        self.render()

    def filtered(self):
        q = self.q.get().casefold()
        fs = self.fst.get()
        out = []
        for v in self.views:
            p = v['p']
            if q and q not in (p['name'] + ' ' + (p['group_name'] or '') + ' ' + (p['kind'] or '')).casefold():
                continue
            if fs != tr('Tümü') and st_label(p['status']) != fs:
                continue
            out.append(v)
        key = self.sort.get()
        if key == tr('Ad'):
            out.sort(key=lambda v: v['p']['name'].casefold())
        elif key == tr('Boyut'):
            out.sort(key=lambda v: -(v['inv'].get('total') or 0))
        elif key == tr('Son çalışma'):
            out.sort(key=lambda v: v['p']['last_work'] or '', reverse=True)
        elif key.startswith(tr('İlerleme')):
            out.sort(key=lambda v: -(v['prog']['verified'] if v['prog']['known'] else -1))
        else:
            out.sort(key=lambda v: (v['prio'] is None, -(v['prio'] or 0), -(v['inv'].get('total') or 0)))
        return out

    def render(self):
        for w in self.area.winfo_children():
            w.destroy()
        vs = self.filtered()
        if self.mode.get() == 'tablo':
            fr, t = tree(self.area, [('n', tr('Proje')), ('s', tr('Genel durum')), ('d', tr('% Geliştirme')), ('v', tr('% Doğrulanmış')), ('r', tr('% Hazırlık')),
                                     ('m', tr('% Manuel')), ('rev', tr('Mevcut revizyon')),
                                     ('ver', tr('Güncel sürüm')), ('a', tr('Son uygulayıcı')), ('nx', tr('Sıradaki görev')), ('b', tr('Son yedek')), ('sz', tr('Boyut'))],
                         {'n': 230, 's': 175, 'd': 90, 'v': 100, 'r': 90, 'm': 85, 'rev': 320, 'ver': 260, 'a': 100, 'nx': 220, 'b': 130, 'sz': 90}, height=24)
            fr.pack(fill='both', expand=True)
            for v in vs:
                pr = v['prog']
                f = (lambda k: f"{pr[k]:.0f}" if pr['known'] else '—' if v['continuous'] else tr('bilinmiyor'))
                status = st_label(v['p']['status']) + (tr(' · Sürekli geliştirme') if v['continuous'] else '')
                rev = progress_text(v['revision']['progress']) if v['revision'] else '—'
                t.insert('', 'end', iid=v['p']['project_id'], values=(v['p']['name'], status, f('dev'), f('verified'), f('readiness'),
                                                                     f"{v['manual']['value']:g}" if v['manual'] else '—',
                                                                     rev,
                                                                     (v['last_working'] or {}).get('label', '—'), v['last_agent'] or '—', v['next_task'] or '—',
                                                                     (v['last_backup'] or {}).get('time', '—')[:16] if v['last_backup'] else tr('yok'), human(v['inv'].get('total'))))
            t.bind('<Double-1>', lambda e: t.focus() and self.app.open_project(t.focus()))
            return
        sc = Scroll(self.area)
        sc.pack(fill='both', expand=True)
        grid = sc.body
        cards = []
        for v in vs:
            c = card(grid)
            p = v['p']
            top = tk.Frame(c, bg=C['white'])
            top.pack(fill='x')
            nm = lbl(top, p['name'], F['h3'], C['green'], C['white'], cursor='hand2')
            nm.pack(side='left')
            nm.bind('<Button-1>', lambda e, pid=p['project_id']: self.app.open_project(pid))
            badge(top, st_label(p['status']), STATUS_KIND.get(p['status'], 'gr')).pack(side='right')
            if v['continuous']:
                lbl(c, tr('Sürekli geliştirme'), F['small'], C['green'], C['white']).pack(anchor='w')
            sub = f"{p['group_name'] or '—'} • {human(v['inv'].get('total'))}" + (trf(' • öncelik puanı {}', v['prio']) if v['prio'] is not None else '')
            lbl(c, sub, F['small'], C['muted'], C['white']).pack(anchor='w')
            show_progress(c, v, C['white'])
            info = [(tr('Güncel sürüm'), (v['last_working'] or {}).get('label') or '—'), (tr('Son uygulayıcı'), v['last_agent'] or '—'),
                    (tr('Sıradaki görev'), v['next_task'] or '—'),
                    (tr('Son yedek'), (f"{v['last_backup']['time'][:16]} • {v['last_backup']['profile']}" + (' ✔' if v['last_backup']['verified'] else '')) if v['last_backup'] else
                     tr('yok') + (trf(' (öneri: {})', v['recommended_option']) if v['recommended_option'] and v['recommended_option'] != 'D' else ''))]
            imported = (v['st'] or {}).get('imported_memory', {})
            if imported.get('why_started'):
                info.append((tr('Proje amacı'), p.get('why_started') or imported['why_started']))
            version = imported.get('version_context', {})
            reported = version.get('reported_latest') or version.get('reported_latest_or_candidate')
            if reported:
                info.append((tr('Bildirilen sürüm'), reported))
            for k, val in info:
                r = tk.Frame(c, bg=C['white'])
                r.pack(fill='x')
                lbl(r, k + ':', F['small'], C['muted'], C['white'], width=14).pack(side='left', anchor='n')
                l = lbl(r, val, F['small'], C['ink'], C['white'])
                l.pack(side='left', fill='x', expand=True)
                autowrap(l, 110)
            btn = tk.Frame(c, bg=C['white'])
            btn.pack(fill='x', pady=(6, 0))
            ttk.Button(btn, text=tr('Ayrıntı'), command=lambda pid=p['project_id']: self.app.open_project(pid)).pack(side='left')
            ttk.Button(btn, text=tr('Hafıza'), command=lambda pid=p['project_id']: self.app.show('memory', pid=pid)).pack(side='left', padx=4)
            ttk.Button(btn, text=tr('Devam et'), command=lambda pid=p['project_id']: self.app.show('agents', pid=pid)).pack(side='left')
            cards.append(c)

        def layout(e=None):
            w = sc.canvas.winfo_width()
            cols = max(1, min(4, w // 420))
            for i, c in enumerate(cards):
                c.grid(row=i // cols, column=i % cols, sticky='nsew', padx=6, pady=6)
            for i in range(4):
                grid.columnconfigure(i, weight=1 if i < cols else 0, uniform='c' if i < cols else '')
        sc.canvas.bind('<Configure>', lambda e: (sc.canvas.itemconfigure(sc.win, width=e.width), layout()), add='+')
        self.app.root.after(50, layout)


# ===================================================================== Öncelikler
class Priority(Page):
    title = tr('Öncelikler — bugün hangi projeye devam etmeliyim?')

    def build(self, f):
        top = tk.Frame(f, bg=C['bg'])
        top.pack(fill='x', padx=22)
        self.mode = tk.StringVar(value=tr('Tümü'))
        ttk.Combobox(top, textvariable=self.mode, state='readonly', width=34, values=[tr('Tümü')] + list(radar.MODES.values())).pack(side='left')
        self.mode.trace_add('write', lambda *a: self.refresh())
        ttk.Button(top, text=tr('Ağırlıkları kaydet'), command=self.save_w).pack(side='right')
        wf = card(f, bg=C['em2'])
        wf.pack(fill='x', padx=22, pady=8)
        lbl(wf, tr('Ölçüt ağırlıkları (0–5). Sabit acil projeler diğer projelerin önüne geçer. Kalan saat bilinmiyorsa açık görev sayısı kullanılır.'),
            F['small'], C['ink2'], C['em2'], wrap=1000).grid(row=0, column=0, columnspan=10, sticky='w')
        self.w = {}
        names = {'urgency': tr('Aciliyet'), 'importance': tr('Önem'), 'deadline': tr('Teslim tarihi'), 'verified': tr('Doğrulanmış tamamlanma'), 'readiness': tr('Kullanıma hazırlık'),
                 'remaining': tr('Kalan iş'), 'waiting': tr('Bekleme süresi'), 'critical': tr('Kritik sorun cezası'), 'dependency': tr('Bağımlılık'), 'quota': tr('Kota cezası')}
        cur = dict(radar.DEFAULT_WEIGHTS, **(self.db.setting('priority_weights', {}) or {}))
        for i, (k, n) in enumerate(names.items()):
            self.w[k] = tk.DoubleVar(value=cur[k])
            lbl(wf, n, F['small'], bg=C['em2']).grid(row=1 + i // 5, column=(i % 5) * 2, sticky='e', padx=(8, 2), pady=2)
            ttk.Spinbox(wf, from_=0, to=5, increment=0.5, width=5, textvariable=self.w[k]).grid(row=1 + i // 5, column=(i % 5) * 2 + 1, sticky='w')
        fr, self.t = tree(f, [('n', tr('Proje')), ('s', tr('Puan')), ('cf', tr('Veri kapsamı')), ('st', tr('Durum')), ('r', tr('Neden')), ('u', tr('Bilinmeyen ölçütler'))],
                          {'n': 240, 's': 70, 'cf': 95, 'st': 120, 'r': 520, 'u': 260}, height=20)
        fr.pack(fill='both', expand=True, padx=22, pady=(0, 12))
        self.t.bind('<Double-1>', lambda e: self.t.focus() and self.app.open_project(self.t.focus()))

    def save_w(self):
        self.db.set_setting('priority_weights', {k: float(v.get()) for k, v in self.w.items()})
        self.refresh()

    def refresh(self, **kw):
        inv = {v: k for k, v in radar.MODES.items()}
        mode = inv.get(self.mode.get())
        self.t.delete(*self.t.get_children())
        for r in radar.priority(self.db, {k: float(v.get()) for k, v in self.w.items()}, mode):
            self.t.insert('', 'end', iid=r['project_id'], values=(r['name'], '—' if r['score'] is None else r['score'], pct(r['coverage']), st_label(r['status']),
                                                                  '; '.join(r['reasons']) or '—', ', '.join(r['unknown']) or '—'))


# ===================================================================== Hafıza
class Memory(Page):
    title = tr('Proje Hafızası — kaldığım yerden devam et')

    def build(self, f):
        top = tk.Frame(f, bg=C['bg'])
        top.pack(fill='x', padx=22)
        self.sel = tk.StringVar()
        self.cb = ttk.Combobox(top, textvariable=self.sel, state='readonly', width=60)
        self.cb.pack(side='left')
        self.cb.bind('<<ComboboxSelected>>', lambda e: self.render())
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=22, pady=6)
        for t, fn in ((tr('Proje klasörünü aç'), self.open_folder), (tr('Son çalışma raporunu aç'), self.open_report), (tr('Son çalışan sürümü göster'), self.show_working),
                      (tr('Kaldığım yerden devam et'), lambda: self.app.show('agents', pid=self.pid()))):
            ttk.Button(bar, text=t, command=lambda fn=fn: self.safe(fn)).pack(side='left', padx=2, pady=2)
        prompts = ttk.Menubutton(bar, text=tr('Devam promptu'))
        menu = tk.Menu(prompts, tearoff=False)
        menu.add_command(label=tr('Genel promptu kopyala'), command=lambda: self.safe(lambda: self.copy('generic')))
        for title, target in (('GPT', 'gpt'), ('Claude', 'claude'), ('Codex', 'codex'), ('OpenCode', 'opencode')):
            menu.add_command(label=trf('{} için hazırla', title), command=lambda target=target: self.safe(lambda: self.prompt(target)))
        prompts.configure(menu=menu)
        prompts.pack(side='left', padx=2, pady=2)
        self.sc = Scroll(f)
        self.sc.pack(fill='both', expand=True, padx=14)
        self.map = {}

    def safe(self, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            self.app.error(tr('Proje Hafızası'), e)

    def refresh(self, pid=None, **kw):
        ps = self.db.projects()
        self.map = {p['name']: p['project_id'] for p in ps}
        self.cb.configure(values=list(self.map))
        if pid:
            self.sel.set(self.db.project(pid)['name'])
        elif self.sel.get() not in self.map and ps:
            last = self.db.one('SELECT p.name FROM events e JOIN projects p USING(project_id) ORDER BY e.time DESC LIMIT 1')
            self.sel.set(last['name'] if last else ps[0]['name'])
        self.render()

    def pid(self):
        return self.map.get(self.sel.get())

    def state(self):
        pid = self.pid()
        s = radar.ensure_store(self.db, pid)
        st = s.state()
        return pid, s, st

    def extra(self, pid):
        return radar.memory_context(self.db, pid)

    def render(self):
        b = self.sc.body
        for w in b.winfo_children():
            w.destroy()
        if not self.pid():
            return
        pid, s, st = self.state()
        ans = memory_answers(st, self.extra(pid))
        b.columnconfigure(0, weight=1)
        b.columnconfigure(1, weight=1)
        for i, (q, a) in enumerate(ans):
            bg = (C['em2'], C['bl2'], C['pu2'], C['white'])[i % 4]
            c = card(b, bg=bg)
            c.grid(row=i // 2, column=i % 2, sticky='nsew', padx=5, pady=5)
            lbl(c, q, F['bold'], C['green'], bg).pack(anchor='w')
            l = lbl(c, P.redact(a), F['base'], C['ink'], bg)
            l.pack(anchor='w', fill='x')
            autowrap(l)

    def prompt_text(self, target):
        pid, s, st = self.state()
        return build_prompt(st, target, self.extra(pid))

    def copy(self, target):
        agents.copy_to_clipboard(self.app.root, self.prompt_text(target))
        self.app.status.set(tr('Devam promptu panoya kopyalandı (gizli bilgiler maskeli).'))

    def prompt(self, target):
        text = self.prompt_text(target)
        w = tk.Toplevel(self.app.root)
        w.title(trf('{} için devam promptu', target))
        w.geometry('900x640')
        tx = tk.Text(w, wrap='word', font=F['mono'])
        tx.insert('1.0', text)
        tx.pack(fill='both', expand=True, padx=10, pady=10)
        bar = tk.Frame(w)
        bar.pack(fill='x', padx=10, pady=(0, 10))
        ttk.Button(bar, text=tr('Kopyala'), command=lambda: agents.copy_to_clipboard(self.app.root, tx.get('1.0', 'end-1c'))).pack(side='left')
        if target != 'gpt':
            ttk.Button(bar, text=trf('{} ile başlat', target), style='Accent.TButton',
                       command=lambda: (w.destroy(), self.app.show('agents', pid=self.pid(), agent=target))).pack(side='left', padx=6)

    def open_folder(self):
        open_path(self.svc.primary(self.pid()))

    def open_report(self):
        pid = self.pid()
        root = self.svc.primary(pid)
        cands = []
        if root and os.path.isdir(os.path.expandvars(root)):
            for pat in ('*RAPOR*.md', '*TESLIM*.md', 'CURRENT-STATE.md', 'START-HERE.md', 'ÖNCE BENİ OKU*.txt', 'DEVIR_TESLIM.md'):
                cands += list(Path(os.path.expandvars(root)).glob(pat)) + list(Path(os.path.expandvars(root)).glob('*/' + pat))
        if cands:
            os.startfile(str(max(cands, key=lambda p: p.stat().st_mtime)))
        else:
            os.startfile(str(radar.ensure_store(self.db, pid).p('handover.md')))

    def show_working(self):
        v = radar.project_view(self.db, self.pid())
        if not v['last_working']:
            raise ValueError(tr('Son çalışan sürüm kaydı yok.'))
        open_path(v['last_working']['path'])


# ===================================================================== Uygulayıcılar
class Agents(Page):
    title = tr('Uygulayıcı çalışma merkezi (Agent Bridge)')

    def build(self, f):
        self.det = {}
        top = card(f, bg=C['bl2'])
        top.pack(fill='x', padx=22, pady=(0, 8))
        self.det_lbl = lbl(top, tr('Uygulayıcılar algılanıyor…'), F['base'], bg=C['bl2'])
        self.det_lbl.pack(anchor='w')
        ttk.Button(top, text=tr('Yeniden algıla'), command=self.detect).pack(anchor='w', pady=(6, 0))
        form = tk.Frame(f, bg=C['bg'])
        form.pack(fill='x', padx=22)
        self.proj, self.agent = tk.StringVar(), tk.StringVar(value='claude')
        lbl(form, tr('Proje')).grid(row=0, column=0, sticky='w')
        self.cb = ttk.Combobox(form, textvariable=self.proj, state='readonly', width=55)
        self.cb.grid(row=0, column=1, sticky='w', padx=6)
        self.cb.bind('<<ComboboxSelected>>', lambda e: self.make_prompt())
        lbl(form, tr('Uygulayıcı')).grid(row=0, column=2, sticky='w', padx=(16, 0))
        for i, k in enumerate(agents.AGENTS):
            ttk.Radiobutton(form, text=agents.AGENTS[k]['title'], value=k, variable=self.agent, command=self.make_prompt).grid(row=0, column=3 + i, padx=4)
        self.folder = tk.StringVar()
        lbl(form, tr('Çalışma klasörü')).grid(row=1, column=0, sticky='w', pady=6)
        ttk.Entry(form, textvariable=self.folder, width=80).grid(row=1, column=1, columnspan=4, sticky='we', padx=6)
        ttk.Button(form, text=tr('Seç…'), command=lambda: self.folder.set(filedialog.askdirectory() or self.folder.get())).grid(row=1, column=5)
        panes = ttk.PanedWindow(f, orient='vertical')
        panes.pack(fill='both', expand=True, padx=22, pady=4)
        self.memory_tx, self.task_tx, self.tx = None, None, None
        for attr, title, height in [('memory_tx', tr('1. Otomatik proje hafızası'), 8), ('task_tx', tr('2. Yeni görev — GPT veya kullanıcı promptu'), 6), ('tx', tr('3. Birleşik nihai prompt (düzenlenebilir)'), 10)]:
            pane = ttk.Frame(panes)
            panes.add(pane, weight=1 if attr == 'task_tx' else 2)
            ttk.Label(pane, text=title).pack(anchor='w')
            t = tk.Text(pane, wrap='word', height=height, font=F['mono'])
            sb = ttk.Scrollbar(pane, command=t.yview)
            sb.pack(side='right', fill='y'); t.configure(yscrollcommand=sb.set)
            t.pack(fill='both', expand=True)
            setattr(self, attr, t)
        self.memory_tx.configure(state='disabled')
        self.task_tx.bind('<KeyRelease>', lambda e: self.merge())
        self.task_tx.bind('<<Paste>>', lambda e: self.app.root.after_idle(self.merge), add='+')
        self._active_project = None
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=22, pady=(0, 14))
        ttk.Button(bar, text=tr('Promptla başlat'), style='Accent.TButton', command=lambda: self.launch(True)).pack(side='left')
        ttk.Button(bar, text=tr('Promptsuz başlat'), command=lambda: self.launch(False)).pack(side='left', padx=6)
        ttk.Button(bar, text=tr('Yalnız PowerShell aç'), command=lambda: self.safe(lambda: agents.open_terminal(self.folder.get()))).pack(side='left')
        ttk.Button(bar, text=tr('Promptu kopyala'), command=lambda: agents.copy_to_clipboard(self.app.root, P.redact(self.tx.get('1.0', 'end-1c')))).pack(side='left', padx=6)
        ttk.Button(bar, text=tr('Yeniden birleştir'), command=self.merge).pack(side='left', padx=6)
        self.map = {}

    def safe(self, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            self.app.error(tr('Uygulayıcı'), e)

    def detect(self):
        def done(d):
            self.det = d
            self.det_lbl.configure(text='   '.join(f"{'✔' if a['installed'] else '✖'} {a['title']}: {a['version'] or a['note']}" for a in d.values()))
        self.app.run(tr('Uygulayıcı algılama'), agents.detect, done)

    def refresh(self, pid=None, agent=None, **kw):
        self.map = {p['name']: p['project_id'] for p in self.db.projects()}
        self.cb.configure(values=list(self.map))
        if pid:
            self.proj.set(self.db.project(pid)['name'])
        if agent:
            self.agent.set(agent)
        if not self.det:
            self.detect()
        self.make_prompt()

    def make_prompt(self):
        pid = self.map.get(self.proj.get())
        if not pid:
            return
        if self._active_project is not None and self._active_project != pid:
            self.task_tx.delete('1.0', 'end')
        changed_project = self._active_project != pid
        self._active_project = pid
        s = radar.ensure_store(self.db, pid)
        st = s.state()
        root = self.svc.primary(pid)
        if changed_project or not self.folder.get():
            self.folder.set(os.path.expandvars(root) if root else '')
        extra = radar.memory_context(self.db, pid)
        extra['root'] = self.folder.get() or root
        txt = build_prompt(st, self.agent.get(), extra)
        cli = Path(__file__).resolve().parents[2] / 'spv_cli.py'
        txt += trf('\nKayıt aracı: python "{}" (ortamda SPV_PROJECT={} ve SPV_AGENT={} tanımlı). SPV_SESSION varsa mevcut oturumu kullan; ikinci oturum açma.\n', cli, pid, self.agent.get())
        self.memory_tx.configure(state='normal')
        self.memory_tx.delete('1.0', 'end')
        self.memory_tx.insert('1.0', txt)
        self.memory_tx.configure(state='disabled')
        self.merge()

    def merge(self):
        txt = combine_prompt(self.memory_tx.get('1.0', 'end-1c'), self.task_tx.get('1.0', 'end-1c'))
        self.tx.delete('1.0', 'end')
        self.tx.insert('1.0', txt)

    def launch(self, with_prompt):
        pid = self.map.get(self.proj.get())
        if not pid:
            return messagebox.showwarning(tr('Uygulayıcı'), tr('Proje seçin.'))
        ag = self.agent.get()
        if self.det and ag in self.det and not self.det[ag].get('installed') and not self.det[ag].get('path'):
            return messagebox.showwarning(tr('Uygulayıcı'), trf('{} kurulu görünmüyor: {}', agents.AGENTS[ag]['title'], self.det[ag]['note']))
        text = P.redact(self.tx.get('1.0', 'end-1c')) if with_prompt else None
        if text:
            text += tr('\n\nFiilen seçilen çalışma klasörü (yukarıdaki eski köke göre öncelikli): ') + self.folder.get() + '\n'

        folder, name = self.folder.get(), self.proj.get()
        def work():
            return agents.launch(ag, folder, text, pid, name, {'SPV_PROJECT': pid, 'SPV_AGENT': ag})

        def done(cmd):
            radar.ensure_store(self.db, pid).append({'type': 'note', 'agent': 'spv_app', 'data': {'text': trf('{} başlatıldı (oturum kaydını uygulayıcı tutar)', ag)}})
            if text:
                agents.copy_to_clipboard(self.app.root, text)
            self.app.status.set(trf('{} terminali açıldı.', agents.AGENTS[ag]["title"]) + (tr(' Prompt panoya kopyalandı.') if text else ''))
        self.app.run(tr('Uygulayıcı başlatma'), work, done)


# ===================================================================== Proje penceresi
class ProjectWindow:
    def __init__(self, app, pid):
        self.app, self.db, self.svc, self.pid = app, app.db, app.svc, pid
        self.w = tk.Toplevel(app.root)
        self.w.configure(bg=C['bg'])
        sw, sh = self.w.winfo_screenwidth(), self.w.winfo_screenheight()
        width, height = min(1180, sw - 40), min(780, sh - 100)
        self.w.geometry(f'{width}x{height}+{(sw - width) // 2}+{max(0, (sh - height) // 3)}')
        self.w.minsize(min(900, width), min(560, height))
        self.nb = ttk.Notebook(self.w)
        self.nb.pack(fill='both', expand=True, padx=10, pady=10)
        self.render()

    def store(self):
        return radar.ensure_store(self.db, self.pid)

    def emit(self, type_, data, task_id=None):
        self.store().append({'type': type_, 'agent': 'user', 'task_id': task_id, 'data': data})
        radar.sync(self.db)

    def render(self):
        selected = self.nb.index(self.nb.select()) if self.nb.select() else 0
        for t in self.nb.tabs():
            self.nb.forget(t)
        p = self.db.project(self.pid)
        self.w.title(trf('{} — proje ayrıntısı', p['name']))
        v = radar.project_view(self.db, self.pid)
        inv = v['inv']
        for name, fn in ((tr('Genel'), self.t_general), (tr('Sürümler'), self.t_versions), (tr('Görevler'), self.t_tasks), (tr('Sorunlar'), self.t_issues),
                         (tr('Kaynaklar ve ilişkiler'), self.t_sources), (tr('Envanter'), self.t_inventory), (tr('Yedek durumu'), self.t_backup)):
            fr = tk.Frame(self.nb, bg=C['bg'])
            self.nb.add(fr, text=name)
            try:
                fn(fr, p, v, inv)
            except Exception as e:  # noqa: BLE001
                lbl(fr, trf('Sekme oluşturulamadı: {}', e), fg=C['crit']).pack()
        self.nb.select(selected)

    def refresh_summary(self):
        if self.app.current in ('home', 'radar', 'prio', 'memory'):
            self.app.pages[self.app.current].refresh()

    def t_general(self, f, p, v, inv):
        sc = Scroll(f)
        sc.pack(fill='both', expand=True)
        b = sc.body
        c = card(b, bg=C['em2'])
        c.pack(fill='x', padx=6, pady=6)
        lbl(c, p['name'], F['h2'], bg=C['em2']).pack(anchor='w')
        lbl(c, trf('project_id: {} (kalıcı) • {} • {}', p['project_id'], p['kind'] or '', p['group_name'] or ''), F['small'], C['muted'], C['em2']).pack(anchor='w')
        if v['continuous']:
            lbl(c, trf('Genel durum · {} · Sürekli geliştirme', st_label(p['status'])), F['small'], C['ink2'], C['em2']).pack(anchor='w')
        show_progress(c, v, C['em2'])
        if not v['continuous']:
            lbl(c, v['prog'].get('reason', ''), F['small'], C['ink2'], C['em2']).pack(anchor='w')
        form = card(b)
        form.pack(fill='x', padx=6, pady=6)
        self.vars = {}
        fields = [('status', tr('Durum'), 'combo', [''] + list(P.PROJECT_STATES)), ('importance', tr('Önem (1–5)'), 'spin', None), ('urgency', tr('Aciliyet (1–5)'), 'spin', None),
                  ('deadline', tr('Teslim tarihi (YYYY-AA-GG)'), 'entry', None), ('pinned_urgent', tr('Sabit acil öncelik'), 'check', None),
                  ('agent_quota_state', tr('Uygulayıcı kota durumu'), 'combo', ['', 'ok', 'blocked']), ('remaining_hours', tr('Tahmini kalan iş (saat)'), 'entry', None),
                  ('manual_progress', tr('Manuel ilerleme tahmini %'), 'entry', None), ('manual_progress_note', tr('Manuel tahmin notu'), 'entry', None),
                  ('description', tr('Açıklama'), 'entry', None), ('why_started', tr('Neden başlattık?'), 'entry', None), ('goals', tr('Başlangıç hedefleri'), 'entry', None)]
        for i, (k, t, kind, opts) in enumerate(fields):
            lbl(form, t, F['small'], bg=C['white']).grid(row=i, column=0, sticky='w', pady=2)
            val = p.get(k)
            if v['manual'] and k in ('manual_progress', 'manual_progress_note'):
                val = v['manual'].get('value' if k == 'manual_progress' else 'note')
            if kind == 'check':
                var = tk.IntVar(value=val or 0)
                ttk.Checkbutton(form, variable=var).grid(row=i, column=1, sticky='w')
            else:
                var = tk.StringVar(value='' if val is None else str(val))
                if kind == 'combo':
                    w = ttk.Combobox(form, textvariable=var, values=opts, state='readonly', width=24)
                    if k == 'status':
                        lbl(form, '  ' + ' · '.join(f'{a}={b}' for a, b in P.PROJECT_STATE_TR.items()), F['small'], C['muted'], C['white'], wrap=640).grid(row=i, column=2, sticky='w')
                elif kind == 'spin':
                    w = ttk.Spinbox(form, from_=1, to=5, textvariable=var, width=6)
                else:
                    w = ttk.Entry(form, textvariable=var, width=70)
                w.grid(row=i, column=1, sticky='w', padx=6)
            self.vars[k] = var
        ttk.Button(form, text=tr('Kaydet'), style='Accent.TButton', command=self.save_general).grid(row=len(fields), column=1, sticky='w', pady=8)

    def save_general(self):
        view = radar.project_view(self.db, self.pid)
        p, manual = view['p'], view['manual'] or {}
        vals = {}
        try:
            for k, var in self.vars.items():
                x = var.get()
                vals[k] = (int(x) if k in ('importance', 'urgency', 'pinned_urgent') and str(x).strip() else
                           float(str(x).replace(',', '.')) if k in ('remaining_hours', 'manual_progress') and str(x).strip() else (x if str(x).strip() else None))
            for k in ('importance', 'urgency'):
                if vals[k] is not None and not 1 <= vals[k] <= 5:
                    raise ValueError
            if vals['manual_progress'] is not None and not 0 <= vals['manual_progress'] <= 100:
                raise ValueError
            if vals['remaining_hours'] is not None and (not math.isfinite(vals['remaining_hours']) or vals['remaining_hours'] < 0):
                raise ValueError
        except ValueError:
            messagebox.showerror(tr('Proje bilgileri'), tr('Önem ve aciliyet için 1–5, ilerleme için 0–100, kalan saat için sıfır veya pozitif bir sayı girin.'), parent=self.w)
            return
        self.db.x('UPDATE projects SET ' + ','.join(f'{k}=?' for k in vals) + ' WHERE project_id=?', (*vals.values(), self.pid))
        if vals.get('status') and vals['status'] != p['status']:
            self.emit('status_change', {'status': vals['status']})
        if vals['manual_progress'] != manual.get('value') or vals['manual_progress_note'] != manual.get('note'):
            self.emit('note', {'text': tr('Manuel ilerleme tahmini'), 'manual_progress': vals['manual_progress'],
                               'manual_note': vals['manual_progress_note'], 'manual_progress_clear': vals['manual_progress'] is None})
        if vals['remaining_hours'] != p.get('remaining_hours'):
            self.emit('note', {'text': tr('Kalan iş tahmini'), 'remaining_hours': vals['remaining_hours'],
                               'remaining_hours_clear': vals['remaining_hours'] is None})
        s = self.store()
        pj = s.read_json('project.json') or {}
        pj.update({k: vals[k] for k in ('description', 'why_started', 'goals') if vals.get(k)})
        P.atomic_json(s.p('project.json'), pj)
        self.render()
        self.refresh_summary()

    def t_versions(self, f, p, v, inv):
        fr, t = tree(f, [('k', tr('Tür')), ('l', tr('Sürüm')), ('p', tr('Yol')), ('c', tr('Güven düzeyi')), ('r', tr('Çalıştırılarak doğrulandı mı?')), ('s', tr('Kaynak'))],
                     {'k': 140, 'l': 280, 'p': 380, 'c': 200, 'r': 170, 's': 140}, height=10)
        fr.pack(fill='both', expand=True, padx=8, pady=8)
        rows = self.db.q('SELECT * FROM versions WHERE project_id=? ORDER BY id', (self.pid,))
        for r in rows:
            t.insert('', 'end', iid=str(r['id']), values=(VERSION_KIND.get(r['kind'], r['kind']), r['label'], r['path'], loc(r['confidence'] or ''),
                                                         tr('EVET (kullanıcı)') if r['run_verified'] else tr('Hayır — güçlü kanıt ≠ çalıştırma testi'), loc(r['source'] or '')))
        known = {r['kind'] for r in rows}
        miss = [VERSION_KIND[k] for k in ('last_dev', 'live', 'last_verified') if k not in known]
        if miss:
            lbl(f, tr('Kayıtlı değil (bilinmiyor): ') + ', '.join(miss), F['small'], C['muted']).pack(anchor='w', padx=8)
        ev = card(f)
        ev.pack(fill='x', padx=8, pady=6)
        lbl(ev, tr('Sürüm tespitinin dayanakları'), F['h3'], bg=C['white']).pack(anchor='w')
        for e in inv.get('evidence', []):
            l = lbl(ev, '• ' + e, F['small'], bg=C['white'])
            l.pack(anchor='w', fill='x')
            autowrap(l)
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=8, pady=6)
        ttk.Button(bar, text=tr('Sürüm işaretle…'), command=self.add_version).pack(side='left')
        ttk.Button(bar, text=tr('Seçili sürümü çalıştırarak doğruladım'), command=lambda: self.mark_run(t)).pack(side='left', padx=6)
        ttk.Button(bar, text=tr('Konumu aç'), command=lambda: t.focus() and open_path(t.item(t.focus())['values'][2])).pack(side='left')

    def add_version(self):
        kinds = {v: k for k, v in VERSION_KIND.items()}
        k = simpledialog.askstring(tr('Sürüm'), tr('Tür (') + ', '.join(VERSION_KIND.values()) + '):', parent=self.w)
        if not k or k not in kinds:
            return
        label = simpledialog.askstring(tr('Sürüm'), tr('Sürüm adı/etiketi:'), parent=self.w)
        path = filedialog.askdirectory(parent=self.w) or ''
        if label:
            self.db.x('INSERT INTO versions(project_id,kind,label,path,confidence,run_verified,recorded,source) VALUES(?,?,?,?,?,?,?,?)',
                      (self.pid, kinds[k], label, path, 'kullanıcı girişi', 0, datetime.datetime.now().isoformat(timespec='seconds'), 'kullanıcı'))
            self.emit('version_mark', {'kind': kinds[k], 'label': label, 'path': path})
            self.render()

    def mark_run(self, t):
        if not t.focus():
            return
        if messagebox.askyesno(tr('Doğrulama'), tr('Bu sürümü gerçekten çalıştırıp doğruladığınızı onaylıyor musunuz?'), parent=self.w):
            row = self.db.one('SELECT * FROM versions WHERE id=? AND project_id=?', (int(t.focus()), self.pid))
            if not row:
                return
            self.db.x("UPDATE versions SET run_verified=1, note=COALESCE(note,'')||? WHERE id=?", (trf(' | kullanıcı çalıştırarak doğruladı {}', datetime.date.today()), int(t.focus())))
            self.emit('version_mark', {'kind': 'last_working' if row['kind'] == 'last_working' else 'last_verified', 'label': row['label'], 'path': row['path'], 'evidence': 'Kullanıcı çalıştırarak doğruladı'})
            self.render()

    def t_tasks(self, f, p, v, inv):
        st = self.store().state()
        lbl(f, tr(('Geliştirme = uygulanan+doğrulanan ağırlık; Doğrulanmış = yalnız bağımsız kanıtlı (SPV test çalıştırıcısı, kullanıcı doğrulaması, kabul kontrolü). '
               'Uygulayıcının kendi "verified" beyanı sayılmaz.')), F['small'], C['ink2'], wrap=1100).pack(anchor='w', padx=8, pady=4)
        fr, t = tree(f, [('id', tr('Görev')), ('ti', tr('Başlık')), ('w', tr('Ağırlık')), ('s', tr('Durum')), ('g', tr('Teslim koşulu')), ('e', tr('Bağımsız kanıt')), ('a', tr('Kabul kriteri'))],
                     {'id': 90, 'ti': 300, 'w': 70, 's': 170, 'g': 100, 'e': 110, 'a': 400}, height=14)
        fr.pack(fill='both', expand=True, padx=8)
        for x in st['tasks'].values():
            t.insert('', 'end', iid=x['task_id'], values=(x['task_id'], x['title'], f"{x['weight']:g}", P.TASK_STATE_TR.get(x['status'], x['status']),
                                                         tr('evet') if x['gate'] else '', sum(1 for e in x['evidence'] if e['independent']), x['acceptance']))
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=8, pady=6)
        ttk.Button(bar, text=tr('Görev ekle…'), command=self.add_task).pack(side='left')
        self.ts = tk.StringVar(value='implemented')
        ttk.Combobox(bar, textvariable=self.ts, values=[s for s in P.TASK_STATES if s != 'verified'], state='readonly', width=14).pack(side='left', padx=6)
        ttk.Button(bar, text=tr('Durumu uygula'), command=lambda: t.focus() and self.save_task('task_status', {'status': self.ts.get()}, t.focus())).pack(side='left')
        ttk.Button(bar, text=tr('Ağırlığı değiştir…'), command=lambda: self.weight(t)).pack(side='left', padx=6)
        ttk.Button(bar, text=tr('Kullanıcı olarak doğruladım'), command=lambda: self.user_verify(t)).pack(side='left')

        titles = {task['title'].strip().casefold() for task in st['tasks'].values()}
        proposals = [task for task in st.get('imported_memory', {}).get('task_candidates', [])
                     if task['title'].strip().casefold() not in titles]
        if proposals and p['status'] != 'archived':
            choices = tk.Frame(f, bg=C['bg'])
            choices.pack(fill='x', padx=8, pady=6)
            lbl(choices, tr('Hafızadan önerilen görev'), F['small']).pack(side='left')
            box = ttk.Combobox(choices, values=[p['title'] for p in proposals], state='readonly', width=65)
            box.current(0)
            box.pack(side='left', padx=6)
            ttk.Button(choices, text=tr('Görev planına ekle…'), command=lambda: self.add_task(proposals[box.current()])).pack(side='left')

    def add_task(self, proposal=None):
        proposal = proposal or {}
        tid = simpledialog.askstring(tr('Görev'), tr('Görev kimliği (ör. T1):'), parent=self.w)
        tid = (tid or '').strip()
        if not tid:
            return
        if tid in self.store().state()['tasks']:
            messagebox.showerror(tr('Görev'), tr('Bu görev kimliği zaten kullanılıyor.'), parent=self.w)
            return
        title = simpledialog.askstring(tr('Görev'), tr('Başlık:'), initialvalue=proposal.get('title', ''), parent=self.w)
        if not title:
            return
        w = simpledialog.askfloat(tr('Görev'), tr('Ağırlık:'), initialvalue=1, minvalue=0, parent=self.w)
        if w is None:
            return
        acc = simpledialog.askstring(tr('Görev'), tr('Kabul kriteri:'), initialvalue=proposal.get('acceptance', ''), parent=self.w)
        if acc is None:
            return
        gate = messagebox.askyesno(tr('Görev'), tr('Teslim (kullanıma hazırlık) koşulu mu?'), parent=self.w)
        self.save_task('task_add', {'task_id': tid, 'title': title, 'weight': w, 'acceptance': acc, 'gate': gate}, tid)

    def save_task(self, kind, data, tid):
        self.emit(kind, data, tid)
        self.render()
        self.refresh_summary()

    def weight(self, t):
        if t.focus():
            w = simpledialog.askfloat(tr('Ağırlık'), tr('Yeni ağırlık:'), parent=self.w)
            if w is not None:
                self.save_task('task_update', {'weight': w}, t.focus())

    def user_verify(self, t):
        if t.focus() and messagebox.askyesno(tr('Kullanıcı doğrulaması'), trf('{} görevini kabul kriterine göre sizin doğruladığınızı onaylıyor musunuz?', t.focus()), parent=self.w):
            self.save_task('user_verification', {'result': 'pass', 'name': tr('Kullanıcı doğrulaması (arayüz)')}, t.focus())

    def t_issues(self, f, p, v, inv):
        st = self.store().state()
        fr, t = tree(f, [('id', tr('Kimlik')), ('s', tr('Önem')), ('st', tr('Durum')), ('ti', tr('Başlık')), ('r', tr('İlgili görevler')), ('c', tr('Açılış'))],
                     {'id': 90, 's': 80, 'st': 80, 'ti': 460, 'r': 160, 'c': 150}, height=16)
        fr.pack(fill='both', expand=True, padx=8, pady=8)
        for i in st['issues'].values():
            t.insert('', 'end', iid=i['issue_id'], values=(i['issue_id'], i['severity'], i['status'], P.redact(i['title']), ', '.join(i['related_tasks']), i['created'][:16]))
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=8, pady=6)
        ttk.Button(bar, text=tr('Sorun ekle…'), command=self.add_issue).pack(side='left')
        ttk.Button(bar, text=tr('Çözüldü işaretle'), command=lambda: t.focus() and (self.emit('issue_update', {'issue_id': t.focus(), 'status': 'resolved'}), self.render())).pack(side='left', padx=6)
        lbl(f, tr('Kritik/yüksek önemli sorun ilgili doğrulanmış görevleri yeniden açar ve doğrulanmış ilerlemeyi düşürür.'), F['small'], C['muted']).pack(anchor='w', padx=8)

    def add_issue(self):
        title = simpledialog.askstring(tr('Sorun'), tr('Başlık:'), parent=self.w)
        if not title:
            return
        sev = simpledialog.askstring(tr('Sorun'), tr('Önem (critical/high/medium/low):'), initialvalue='medium', parent=self.w) or 'medium'
        rel = simpledialog.askstring(tr('Sorun'), tr('İlgili görev kimlikleri (virgülle, boş olabilir):'), parent=self.w) or ''
        iid = 'I-' + datetime.datetime.now().strftime('%y%m%d%H%M%S')
        self.emit('issue_open', {'issue_id': iid, 'title': title, 'severity': sev if sev in P.SEVERITIES else 'medium', 'related_tasks': [x.strip() for x in rel.split(',') if x.strip()]})
        self.render()

    def t_sources(self, f, p, v, inv):
        fr, t = tree(f, [('p', tr('Konum')), ('r', tr('Rol')), ('l', tr('Açıklama')), ('b', tr('Yedeğe dahil')), ('e', tr('Erişim'))],
                     {'p': 480, 'r': 110, 'l': 320, 'b': 90, 'e': 90}, height=8)
        fr.pack(fill='x', padx=8, pady=8)
        for s in self.db.sources(self.pid):
            t.insert('', 'end', iid=str(s['id']), values=(s['path'], s['role'], loc(s['label'] or ''), tr('evet') if s['in_backup'] else tr('hayır'),
                                                         tr('var') if os.path.exists(os.path.expandvars(s['path'])) else tr('YOK')))
        bar = tk.Frame(f, bg=C['bg'])
        bar.pack(fill='x', padx=8)
        ttk.Button(bar, text=tr('Klasör ekle…'), command=lambda: self.add_source(True)).pack(side='left')
        ttk.Button(bar, text=tr('Tekil dosya ekle…'), command=lambda: self.add_source(False)).pack(side='left', padx=4)
        ttk.Button(bar, text=tr('Yedeğe dahil/hariç'), command=lambda: t.focus() and (self.db.x('UPDATE sources SET in_backup=1-in_backup WHERE id=?', (int(t.focus()),)), self.render())).pack(side='left')
        self.git = tk.StringVar(value=p.get('include_git') or 'auto')
        lbl(bar, tr('   Git geçmişi:')).pack(side='left')
        cb = ttk.Combobox(bar, textvariable=self.git, values=['auto', 'yes', 'no'], state='readonly', width=6)
        cb.pack(side='left')
        cb.bind('<<ComboboxSelected>>', lambda e: self.db.x('UPDATE projects SET include_git=? WHERE project_id=?', (self.git.get(), self.pid)))
        lbl(f, tr('Not: Tekil dosya ve PROGRAMLAR dışı konumlar "extra/data_outside" kaynağı olarak tümüyle yedeklenir (önbellekler hariç).'), F['small'], C['muted']).pack(anchor='w', padx=8, pady=4)
        rel = self.db.q('SELECT * FROM relations WHERE a=? OR b=?', (self.pid, self.pid))
        lbl(f, tr('İlişkiler ve öneriler (otomatik birleştirme yapılmaz)'), F['h3']).pack(anchor='w', padx=8, pady=(10, 2))
        fr2, t2 = tree(f, [('o', tr('Diğer proje')), ('k', tr('Tür')), ('n', tr('Not')), ('s', tr('Durum'))], {'o': 300, 'k': 150, 'n': 420, 's': 100}, height=6)
        fr2.pack(fill='x', padx=8)
        for r in rel:
            other = self.db.project(r['b'] if r['a'] == self.pid else r['a'])
            t2.insert('', 'end', iid=str(r['id']), values=(other['name'] if other else '?', {'related': tr('ilişkili'), 'attach_suggestion': tr('kaynak olarak bağlama önerisi')}.get(r['kind'], r['kind']),
                                                          r['note'], {'suggested': tr('öneri'), 'accepted': tr('kabul'), 'rejected': tr('reddedildi'), 'separated': tr('ayrı tutulacak')}.get(r['state'], r['state'])))
        b2 = tk.Frame(f, bg=C['bg'])
        b2.pack(fill='x', padx=8, pady=4)
        ttk.Button(b2, text=tr('İlişkiyi kabul et'), command=lambda: self.rel(t2, 'accepted')).pack(side='left')
        ttk.Button(b2, text=tr('Reddet'), command=lambda: self.rel(t2, 'rejected')).pack(side='left', padx=4)
        ttk.Button(b2, text=tr('Ayrı proje olarak tut'), command=lambda: self.rel(t2, 'separated')).pack(side='left')
        ttk.Button(b2, text=tr('Kaynak olarak bağla (birleştirmeden)'), command=lambda: self.attach(t2)).pack(side='left', padx=4)

    def rel(self, t, state):
        if t.focus():
            self.db.x('UPDATE relations SET state=? WHERE id=?', (state, int(t.focus())))
            self.render()

    def attach(self, t):
        if not t.focus():
            return
        r = self.db.one('SELECT * FROM relations WHERE id=?', (int(t.focus()),))
        other = r['a'] if r['b'] == self.pid else r['b']
        src = self.db.one("SELECT path FROM sources WHERE project_id=? AND role='primary'", (other,))
        if src and messagebox.askyesno(tr('Bağla'), trf('{} bu projeye ARŞİV kaynağı olarak bağlansın mı? (Klasörler taşınmaz/birleştirilmez; yedeğe dahil edilmez.)', src['path']), parent=self.w):
            self.db.x('INSERT OR IGNORE INTO sources(project_id,path,role,label,in_backup) VALUES(?,?,?,?,0)', (self.pid, src['path'], 'archive', tr('bağlı ilişkili kaynak')))
            self.db.x('UPDATE relations SET state=? WHERE id=?', ('accepted', r['id']))
            self.render()

    def add_source(self, folder):
        path = filedialog.askdirectory(parent=self.w) if folder else filedialog.askopenfilename(parent=self.w)
        if path:
            role = 'data_outside' if not str(Path(path)).lower().startswith(str(Path(self.svc.primary(self.pid) or '~')).lower()) else 'extra'
            self.db.x('INSERT OR IGNORE INTO sources(project_id,path,role,label,kind,in_backup) VALUES(?,?,?,?,?,1)',
                      (self.pid, str(Path(path)), role, tr('kullanıcı ekledi'), 'dir' if folder else 'file'))
            self.render()

    def t_inventory(self, f, p, v, inv):
        if not inv:
            lbl(f, tr('Bu proje henüz taranmadı (Ayarlar → Proje ana klasörünü tara).'), fg=C['muted']).pack(padx=8, pady=8)
            return
        sc = Scroll(f)
        sc.pack(fill='both', expand=True)
        b = sc.body
        top = card(b, bg=C['bl2'])
        top.pack(fill='x', padx=6, pady=6)
        lbl(top, trf('Tarama {}: {} • {:,} dosya • {:,} klasör • son değişiklik {} • bağımlılık {} • git {} • okunamayan {}', inv.get('scanned', '')[:16], human(inv.get('total')), inv.get('files', 0), inv.get('dirs', 0), inv.get('mtime') or '—', human(inv.get('dep_size')), human(inv.get('git_size')), inv.get('errors', 0)), bg=C['bl2']).pack(anchor='w')
        for title, rows, cols in (
            (tr('Dosya türleri'), [(e[0], human(e[1]), e[2]) for e in inv.get('exts', [])], (tr('Uzantı'), tr('Boyut'), tr('Dosya'))),
            (tr('En büyük dosyalar'), [(t_['rel'], human(t_['size'])) for t_ in inv.get('top', [])], (tr('Dosya'), tr('Boyut')))):
            c = card(b)
            c.pack(fill='x', padx=6, pady=4)
            lbl(c, title, F['h3'], bg=C['white']).pack(anchor='w')
            fr, t = tree(c, [(f'c{i}', n) for i, n in enumerate(cols)], {'c0': 520, 'c1': 110, 'c2': 110}, height=min(8, max(2, len(rows))))
            fr.pack(fill='x')
            for r in rows:
                t.insert('', 'end', values=r)

    def t_backup(self, f, p, v, inv):
        c = card(f, bg=C['pu2'])
        c.pack(fill='x', padx=8, pady=8)
        lbl(c, trf('Öneri: {}  •  Onaylı plan: {}', v['recommended_option'] or '—', v['approved_option'] or tr('yok')), F['h3'], bg=C['pu2']).pack(anchor='w')
        if inv.get('opts'):
            lbl(c, '  '.join(trf('{}: yerel {} / tahmini bulut {}', o, human(inv['opts'][o]['local']), human(inv['opts'][o]['cloud'])) for o in 'ABC'), F['small'], bg=C['pu2']).pack(anchor='w')
        fr, t = tree(f, [('t', tr('Zaman')), ('p', tr('Profil')), ('s', tr('Snapshot')), ('f', tr('Dosya')), ('b', tr('Boyut')), ('a', tr('Eklenen (gerçek)')), ('v', tr('Manifest eşleşmesi')), ('k', tr('Kaynak'))],
                     {'t': 150, 'p': 120, 's': 110, 'f': 70, 'b': 90, 'a': 110, 'v': 120, 'k': 380}, height=12)
        fr.pack(fill='both', expand=True, padx=8)
        prim = self.svc.primary(self.pid) or '!'
        for r in self.db.q('SELECT * FROM backups WHERE project_id=? OR lower(source_path)=lower(?) ORDER BY time DESC', (self.pid, prim)):
            t.insert('', 'end', values=(str(r['time'])[:16], r['profile'], str(r['snapshot_id'])[:10], r['files'] or '', human(r['bytes']), human(r['added_bytes']),
                                        tr('doğrulandı') if r['verified'] else '—', r['source_path']))
        ttk.Button(f, text=tr('Seçim önizleme ekranında aç'), command=lambda: (self.app.show('manifest', pid=self.pid))).pack(anchor='w', padx=8, pady=6)
