"""SMART PROJECT VAULT COMMUNITY EDITION — giriş noktası.

  pythonw spv_app.py              → masaüstü arayüz
  pythonw spv_app.py --scheduled  → arayüzsüz zamanlanmış yedek (Windows Görev Zamanlayıcısı)
  python  spv_app.py --selftest [sayfa] [saniye] → tüm sayfaları/sekmeleri oluşturur, hataları raporlar
"""
import os, sys, json, ctypes, traceback, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
if __name__ == '__main__' and '--scheduled' in sys.argv and '--state-dir' in sys.argv:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--scheduled', action='store_true', required=True)
    parser.add_argument('--state-dir', type=Path, required=True)
    args = parser.parse_args()
    if not args.state_dir.is_absolute() or not (args.state_dir / 'spv.sqlite3').is_file():
        parser.error(tr('Var olan SPV veritabanını içeren mutlak bir durum dizini gerekli.'))
    os.environ['SPV_COMMUNITY_STATE_DIR'] = str(args.state_dir)
from spv import paths, winlock, APP_TITLE  # noqa: E402
from spv.i18n import tr, trf, patch_dialogs, msg as loc


def dpi_aware():
    if os.name == 'nt':
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except (AttributeError, OSError):
                pass


def scheduled():
    from spv.scheduler import Code, Result
    from spv.service import Service
    s = None
    try:
        s = Service()
        res = s.scheduled_run()
    except Exception:  # noqa: BLE001
        res = Result(Code.FAILED, traceback.format_exc()[-1500:])
        if s is not None:
            try:
                s.db.record('Otomatik yedekleme', 'Hata', res.summary)
            except Exception:
                pass
    try:
        paths.LOGS.mkdir(parents=True, exist_ok=True)
        (paths.LOGS / 'scheduled_last.txt').write_text(
            f'{time.strftime("%Y-%m-%d %H:%M:%S")} [{int(res.code)} {res.code.name}] {res.summary}\n', encoding='utf-8')
    except OSError:
        return Code.FAILED
    return res.code


def selftest(page=None, hold=0):
    import tkinter as tk
    from spv.service import Service
    from spv.ui.app import App, NAV
    from spv.ui.pages_projects import ProjectWindow
    dpi_aware()
    root = tk.Tk()
    svc = Service()
    svc.first_run()
    app = App(root, svc)
    report = {'pages': {}, 'project_tabs': {}, 'screen': [root.winfo_screenwidth(), root.winfo_screenheight()], 'scaling': root.tk.call('tk', 'scaling')}
    keys = [k for _, items in NAV for k, _, _ in items]
    for k in keys:
        try:
            app.show(k)
            root.update()
            root.update_idletasks()
            report['pages'][k] = 'ok'
        except Exception as e:  # noqa: BLE001
            report['pages'][k] = f'HATA: {e}\n{traceback.format_exc()[-800:]}'
    root.update()
    report['window'] = [root.winfo_width(), root.winfo_height(), root.winfo_reqwidth(), root.winfo_reqheight()]
    pids = [p['project_id'] for p in svc.db.projects()] if not page else []
    for pid in pids:
        try:
            w = ProjectWindow(app, pid)
            root.update()
            report.setdefault('project_window', [w.w.winfo_width(), w.w.winfo_height()])
            bad = [t for t in w.nb.tabs() if any(isinstance(c, tk.Label) and str(c.cget('text')).startswith(tr('Sekme oluşturulamadı')) for c in w.nb.nametowidget(t).winfo_children())]
            report['project_tabs'][svc.db.project(pid)['name']] = 'ok' if not bad else trf('{} sekme hatalı', len(bad))
            w.w.destroy()
        except Exception as e:  # noqa: BLE001
            report['project_tabs'][pid] = f'HATA: {e}'
    if page:
        app.show(page)
        root.update()
        root.lift()
        root.attributes('-topmost', True)
        root.update()

        def ready():
            (paths.LOGS / 'ss_ready.json').write_text(json.dumps({'x': root.winfo_rootx(), 'y': root.winfo_rooty(), 'w': root.winfo_width(), 'h': root.winfo_height()}), encoding='utf-8')
        root.after(1500, ready)
        root.after(int(hold * 1000), root.destroy)
        root.mainloop()
    else:
        root.destroy()
    out = paths.LOGS / 'selftest.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    bad = {k: v for k, v in report['pages'].items() if v != 'ok'}
    badp = {k: v for k, v in report['project_tabs'].items() if v != 'ok'}
    print(json.dumps({'sayfa': len(report['pages']), 'sayfa_hatası': bad, 'proje_penceresi': len(report['project_tabs']), 'proje_hatası': badp,
                      'pencere': report['window'], 'ekran': report['screen'], 'tk_scaling': report['scaling']}, ensure_ascii=False))
    fits_screen = all(a <= b for a, b in zip(report['window'][:2], report['screen']))
    project_fits = all(a <= b for a, b in zip(report.get('project_window', []), report['screen']))
    return 0 if not bad and not badp and fits_screen and project_fits else 1


def main():
    if '--scheduled' in sys.argv:
        sys.exit(scheduled())
    if '--selftest' in sys.argv:
        i = sys.argv.index('--selftest')
        page = sys.argv[i + 1] if len(sys.argv) > i + 1 else None
        hold = float(sys.argv[i + 2]) if len(sys.argv) > i + 2 else 0
        sys.exit(selftest(page, hold))
    import tkinter as tk
    from tkinter import messagebox
    dpi_aware()
    patch_dialogs()
    h = winlock.acquire(winlock.APP_LOCK)
    if h is None:
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo(APP_TITLE, APP_TITLE + tr(' zaten açık.'), parent=r)
        r.destroy()
        return
    from spv.service import Service
    from spv.ui.app import App
    paths.ensure()
    root = tk.Tk()
    svc = Service()
    try:
        svc.first_run()
    except Exception as e:  # noqa: BLE001
        messagebox.showwarning(APP_TITLE, tr('İlk kurulum adımı tamamlanamadı: ') + loc(str(e)), parent=root)
    App(root, svc)
    pidfile = paths.STATE / 'window.pid'
    pidfile.write_text(str(os.getpid()), encoding='ascii')
    try:
        root.mainloop()
    finally:
        try:
            if pidfile.read_text(encoding='ascii').strip() == str(os.getpid()):
                pidfile.unlink()
        except OSError:
            pass
        winlock.release(h)


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001  — pythonw'da konsol yok: hatayı günlüğe yaz ve göster
        if '--scheduled' in sys.argv:
            raise SystemExit(1)
        paths.ensure()
        msg = traceback.format_exc()
        (paths.LOGS / 'app_error.txt').write_text(msg, encoding='utf-8')
        try:
            import tkinter as tk
            from tkinter import messagebox
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(APP_TITLE, tr('Uygulama başlatılamadı. Ayrıntı: ') + str(paths.LOGS / 'app_error.txt') + '\n\n' + msg[-800:], parent=r)
            r.destroy()
        except Exception:  # noqa: BLE001
            pass
        raise
