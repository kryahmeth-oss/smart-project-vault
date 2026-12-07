#!/usr/bin/env python3
"""SPV Project Protocol V1.0 — yerel komut satırı kayıt aracı.

Ücretli API veya yapay zekâ aboneliği gerektirmez; yalnız Python standart kütüphanesi kullanır.
Örnekler:
  python spv_cli.py init --name "Projem" --dir "D:\\Proje" [--enable-folder]
  python spv_cli.py session-start --project "Projem" --agent claude --goal "Profil motoru"
  python spv_cli.py task-add --project "Projem" --id T1 --title "..." --weight 3 --acceptance "..."
  python spv_cli.py task --project "Projem" --id T1 --status implemented
  python spv_cli.py run-test --project "Projem" --task T1 --version 1.4.0 -- python -m unittest
  python spv_cli.py checkpoint --project "Projem" --session ses-... --summary "..." --files a.py b.py --next "T2"
  python spv_cli.py session-end --project "Projem" --session ses-... --summary "..." --outcome completed
  python spv_cli.py handover --project "Projem"
"""
import argparse, json, os, sys, subprocess, hashlib, uuid, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from spv import protocol as P  # noqa: E402
from spv import paths  # noqa: E402
from spv.i18n import tr, trf

INDEX = paths.CENTRAL / 'index.json'


def load_index():
    try:
        return json.loads(INDEX.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def save_index(ix):
    with P.file_lock(paths.CENTRAL):
        cur = load_index()
        cur.update(ix)
        P.atomic_json(INDEX, cur)


def resolve(a):
    """Proje kaydını bulur: --dir (klasördeki .project_vault) > --project (id veya ad) > SPV_PROJECT ortam değişkeni."""
    if getattr(a, 'dir', None):
        d = Path(a.dir) / P.DIRNAME
        if (d / 'project.json').is_file():
            return P.Store(d)
    key = getattr(a, 'project', None) or os.environ.get('SPV_PROJECT')
    if not key:
        sys.exit(tr('HATA: --project (proje adı/kimliği) veya --dir gerekli.'))
    ix = load_index()
    for pid, rec in ix.items():
        if key in (pid, rec.get('name')) or key.casefold() == str(rec.get('name', '')).casefold():
            for d in rec.get('dirs', []):
                if (Path(d) / 'project.json').is_file():
                    return P.Store(d)
    if key and all(c.isalnum() or c in '-_' for c in key):
        central = paths.CENTRAL / key
        if (central / 'project.json').is_file():
            return P.Store(central)
    sys.exit(trf('HATA: proje bulunamadı: {}. Önce "init" çalıştırın.', key))


def agent_of(a):
    return getattr(a, 'agent', None) or os.environ.get('SPV_AGENT') or 'unknown'


def emit(store, type_, a, data=None, task_id=None):
    ev = store.append({'type': type_, 'agent': agent_of(a), 'session_id': getattr(a, 'session', None) or os.environ.get('SPV_SESSION'),
                       'task_id': task_id, 'data': {k: v for k, v in (data or {}).items() if v is not None}})
    print(json.dumps({'ok': True, 'event_id': ev['event_id'], 'type': type_}, ensure_ascii=False))
    return ev


def cmd_init(a):
    paths.ensure()
    pid = a.project_id or ('spv-' + uuid.uuid4().hex[:12])
    ix = load_index()
    for k, rec in ix.items():
        if rec.get('name', '').casefold() == a.name.casefold() and not a.project_id:
            pid = k
    central = paths.CENTRAL / pid
    dirs = [str(central)]
    if a.enable_folder:
        if not a.dir:
            sys.exit(tr('HATA: --enable-folder için --dir gerekli.'))
        dirs.append(str(Path(a.dir) / P.DIRNAME))
    for d in dirs:
        P.Store(d).init(pid, a.name, agent=agent_of(a), description=a.description, goals=a.goals, why_started=a.why,
                        root=a.dir)
    save_index({pid: {'name': a.name, 'dirs': dirs, 'root': a.dir}})
    print(json.dumps({'ok': True, 'project_id': pid, 'dirs': dirs}, ensure_ascii=False))


def stores(a):
    """Etkinse hem klasör hem merkezi kayda yazar (aynı olay kimliği → tekrar ayıklanır)."""
    s = resolve(a)
    pid = s.read_json('project.json')['project_id']
    out = []
    for d in load_index().get(pid, {}).get('dirs', [str(s.dir)]):
        if (Path(d) / 'project.json').is_file():
            out.append(P.Store(d))
    return out or [s]


def multi(a, type_, data=None, task_id=None):
    ss = stores(a)
    ev = None
    for s in ss:
        if ev is None:
            ev = emit(s, type_, a, data, task_id)
        else:
            s.append(dict(ev))
    return ev


def cmd_session_start(a):
    sid = 'ses-' + datetime.datetime.now().strftime('%Y%m%d%H%M%S') + '-' + uuid.uuid4().hex[:6]
    a.session = sid
    multi(a, 'session_start', {'goal': a.goal})
    print(json.dumps({'session_id': sid}))


def cmd_checkpoint(a):
    multi(a, 'checkpoint', {'summary': a.summary, 'next_task': a.next, 'remaining_hours': a.remaining})
    if a.files:
        multi(a, 'files_changed', {'files': a.files})


def cmd_session_end(a):
    multi(a, 'session_end', {'summary': a.summary, 'outcome': a.outcome, 'next_task': a.next, 'reason': a.reason, 'user_action': a.user_action,
                             'active_seconds': int(a.active_minutes * 60) if a.active_minutes is not None else None})


def cmd_task_add(a):
    multi(a, 'task_add', {'task_id': a.id, 'title': a.title, 'weight': a.weight, 'acceptance': a.acceptance, 'gate': a.gate, 'phase': a.phase}, a.id)


def cmd_task(a):
    if a.status not in P.TASK_STATES:
        sys.exit(tr('Geçersiz durum. Seçenekler: ') + ', '.join(P.TASK_STATES))
    multi(a, 'task_status', {'status': a.status, 'note': a.note}, a.id)


def cmd_test(a):
    multi(a, 'test_result', {'name': a.name, 'result': a.result, 'version': a.version, 'evidence_path': a.evidence,
                             'runner': agent_of(a), 'note': tr('Uygulayıcı beyanı — bağımsız doğrulama değildir.')}, a.task)


def cmd_run_test(a):
    """Testi SPV çalıştırır: çıkış kodu ve çıktı özeti kaydedilir → bağımsız kanıt."""
    if not a.command:
        sys.exit(tr('Komut verin:  run-test ... -- <komut>'))
    paths.ensure()
    t0 = time.time()
    p = subprocess.run(a.command, cwd=a.cwd or None, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       shell=(os.name == 'nt' and len(a.command) == 1))
    out = (p.stdout or '') + '\n--- STDERR ---\n' + (p.stderr or '')
    log = paths.LOGS / f"test-{datetime.datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}.log"
    log.write_text(P.redact(out), encoding='utf-8')
    for task in [t.strip() for t in (a.task or '').split(',') if t.strip()] or [None]:   # bir test birden çok görevin kanıtı olabilir
        multi(a, 'test_result', {'name': a.name or ' '.join(a.command)[:200], 'command': ' '.join(a.command)[:500], 'result': 'pass' if p.returncode == 0 else 'fail',
                                 'exit_code': p.returncode, 'version': a.version, 'evidence_path': str(log), 'runner': 'spv_runner',
                                 'duration_s': round(time.time() - t0, 1), 'output_sha256': hashlib.sha256(out.encode()).hexdigest()}, task)
    print(out[-3000:])
    sys.exit(p.returncode)


def cmd_verify(a):
    if not sys.stdin.isatty():
        sys.exit(tr('Kullanıcı doğrulaması yalnız etkileşimli terminalde yapılabilir (uygulayıcı adına verilemez).'))
    ans = input(trf('"{}" görevini KULLANICI olarak doğruladığınızı onaylamak için EVET yazın: ', a.task))
    if ans.strip().upper() != tr('EVET'):
        sys.exit(tr('İptal edildi.'))
    a.agent = 'user'
    multi(a, 'user_verification', {'result': 'pass', 'version': a.version, 'name': tr('Kullanıcı doğrulaması'), 'note': a.note}, a.task)


def cmd_issue(a):
    multi(a, 'issue_open', {'issue_id': a.id, 'title': a.title, 'severity': a.severity, 'related_tasks': a.tasks or [], 'detail': a.detail})


def cmd_issue_update(a):
    multi(a, 'issue_update', {'issue_id': a.id, 'status': a.status, 'detail': a.detail})


def simple(type_, fields):
    def f(a):
        multi(a, type_, {k: getattr(a, v) for k, v in fields.items()}, getattr(a, 'task', None))
    return f


def cmd_handover(a):
    s = resolve(a)
    st = s.state()
    print(P.handover_md(st['project'], st, st['progress']))


def cmd_show(a):
    st = resolve(a).state()
    print(json.dumps({'project': st['project'], 'progress': st['progress'], 'status': st['status'], 'next_task': st['next_task'],
                      'current_version': st['current_version'], 'open_issues': [i for i in st['issues'].values() if i['status'] == 'open'],
                      'tasks': [{k: t[k] for k in ('task_id', 'title', 'status', 'weight')} for t in st['tasks'].values()]}, ensure_ascii=False, indent=2))


def cmd_prompt(a):
    import contextlib, sqlite3
    from spv import radar
    from spv.db import DB
    from spv.memory import build_prompt
    st = resolve(a).state()
    extra = None
    try:
        with contextlib.closing(DB.readonly()) as db:
            pid = st['project'].get('project_id')
            if pid and db.project(pid):
                extra = radar.memory_context(db, pid)
    except (OSError, sqlite3.Error):
        pass
    print(build_prompt(st, a.target, extra))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='spv_cli', description=tr('SPV Project Protocol V1.0 kayıt aracı'))
    sub = ap.add_subparsers(dest='cmd', required=True)

    def sp(name, fn, help_):
        s = sub.add_parser(name, help=help_)
        s.add_argument('--project')
        s.add_argument('--dir')
        s.add_argument('--agent')
        s.add_argument('--session')
        s.set_defaults(fn=fn)
        return s
    s = sp('init', cmd_init, tr('Proje kaydı oluştur'))
    s.add_argument('--name', required=True); s.add_argument('--project-id'); s.add_argument('--description'); s.add_argument('--goals')
    s.add_argument('--why'); s.add_argument('--enable-folder', action='store_true')
    s = sp('session-start', cmd_session_start, tr('Oturum başlat')); s.add_argument('--goal')
    s = sp('checkpoint', cmd_checkpoint, tr('Ara kayıt')); s.add_argument('--summary', required=True); s.add_argument('--files', nargs='*'); s.add_argument('--next'); s.add_argument('--remaining', type=float)
    s = sp('session-end', cmd_session_end, tr('Oturumu bitir')); s.add_argument('--summary', required=True); s.add_argument('--outcome', choices=['completed', 'interrupted', 'failed'], default='completed'); s.add_argument('--next'); s.add_argument('--active-minutes', type=float); s.add_argument('--reason', choices=['quota']); s.add_argument('--user-action')
    s = sp('task-add', cmd_task_add, tr('Görev ekle')); s.add_argument('--id', required=True); s.add_argument('--title', required=True); s.add_argument('--weight', type=float, default=1); s.add_argument('--acceptance', default=''); s.add_argument('--gate', action='store_true'); s.add_argument('--phase')
    s = sp('task', cmd_task, tr('Görev durumu')); s.add_argument('--id', required=True); s.add_argument('--status', required=True); s.add_argument('--note')
    s = sp('test', cmd_test, tr('Test sonucu bildir (beyan)')); s.add_argument('--task'); s.add_argument('--name', required=True); s.add_argument('--result', choices=['pass', 'fail'], required=True); s.add_argument('--version'); s.add_argument('--evidence')
    s = sp('run-test', cmd_run_test, tr('Testi SPV çalıştırsın (bağımsız kanıt)')); s.add_argument('--task'); s.add_argument('--version'); s.add_argument('--name'); s.add_argument('--cwd'); s.add_argument('command', nargs=argparse.REMAINDER)
    s = sp('verify', cmd_verify, tr('Kullanıcı doğrulaması (etkileşimli)')); s.add_argument('--task', required=True); s.add_argument('--version'); s.add_argument('--note')
    s = sp('issue', cmd_issue, tr('Sorun aç')); s.add_argument('--id', required=True); s.add_argument('--title', required=True); s.add_argument('--severity', choices=P.SEVERITIES, default='medium'); s.add_argument('--tasks', nargs='*'); s.add_argument('--detail')
    s = sp('issue-update', cmd_issue_update, tr('Sorun güncelle')); s.add_argument('--id', required=True); s.add_argument('--status', required=True); s.add_argument('--detail')
    s = sp('decision', simple('decision', {'decision': 'text', 'reason': 'reason'}), tr('Teknik karar')); s.add_argument('--text', required=True); s.add_argument('--reason'); s.add_argument('--task')
    s = sp('fail', simple('failed_attempt', {'attempt': 'attempt', 'why': 'why'}), tr('Başarısız deneme')); s.add_argument('--attempt', required=True); s.add_argument('--why'); s.add_argument('--task')
    s = sp('files', simple('files_changed', {'files': 'files'}), tr('Değişen dosyalar')); s.add_argument('--files', nargs='+', required=True); s.add_argument('--task')
    s = sp('note', simple('note', {'text': 'text'}), tr('Not')); s.add_argument('--text', required=True)
    s = sp('version', simple('version_mark', {'kind': 'kind', 'label': 'label', 'path': 'path', 'evidence': 'evidence'}), tr('Sürüm işaretle'))
    s.add_argument('--kind', choices=['last_working', 'last_dev', 'live', 'last_verified', 'old', 'current'], required=True); s.add_argument('--label', required=True); s.add_argument('--path'); s.add_argument('--evidence')
    s = sp('status', simple('status_change', {'status': 'set'}), tr('Proje durumu')); s.add_argument('--set', choices=P.PROJECT_STATES, required=True)
    s = sp('progress', simple('note', {'manual_progress': 'manual', 'manual_note': 'note', 'text': 'note'}), tr('Manuel ilerleme tahmini')); s.add_argument('--manual', type=float, required=True); s.add_argument('--note')
    sp('handover', cmd_handover, tr('Devir teslim özeti'))
    sp('show', cmd_show, tr('Durum (JSON)'))
    s = sp('prompt', cmd_prompt, tr('Devam promptu')); s.add_argument('--target', choices=['gpt', 'claude', 'codex', 'opencode', 'generic'], default='generic')
    a = ap.parse_args(argv)
    if getattr(a, 'command', None) and a.command and a.command[0] == '--':
        a.command = a.command[1:]
    a.fn(a)


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
