"""ARYA/Telegram/MCP'nin çağırabildiği TANIMLI işlemler. Serbest komut veya yol parametresi kabul edilmez."""
import os, subprocess, sys
from pathlib import Path

from . import paths, radar, plans, agents
from .memory import build_prompt
from .i18n import tr, trf

PROMPT_TARGETS = ('claude', 'codex', 'gpt', 'opencode')


def backup_authorization(db, pid):
    """Bu proje için kullanıcının önceden onayladığı yedek kapsamı: ('quick'|'plan', öğe) veya None."""
    quick = db.setting(f'quick_backup:{pid}')
    if quick:
        return 'quick', quick
    plan = plans.latest(db, 'approved')
    item = plans.items(db, plan['id']).get(pid) if plan else None
    if item and item['option'] in ('A', 'B', 'C') and item['manifest_hash']:
        return 'plan', {**item, 'plan_id': plan['id']}
    return None


def run_backup(pid):
    """Onaylı kapsamla yedek alır; onay yoksa veya kapsam değiştiyse başlatmaz."""
    from .service import Service
    svc = Service()
    name = svc.db.project(pid)['name']
    found = backup_authorization(svc.db, pid)
    if not found:
        raise PermissionError(trf('{}: onaylı yedekleme kapsamı yok. SPV arayüzünden bir kez onaylayın.', name))
    kind, item = found
    try:
        svc.backup_project(pid, item['option'], approved_hash=item['manifest_hash'], plan_id=item.get('plan_id'))
    except Exception as e:
        svc.db.record(f'Uzaktan yedek isteği • {name}', 'Hata', str(e)[:600])
        raise
    svc.db.record(f'Uzaktan yedek isteği • {name}', 'Başarılı', kind)
    return name


def start_backup_process(pid):
    """Yedeği ayrı süreçte başlatır; sonuç işlem geçmişine yazılır ve bildirim denetimi bunu görür."""
    exe = Path(sys.executable)
    if os.name == 'nt' and (exe.with_name('pythonw.exe')).is_file():
        exe = exe.with_name('pythonw.exe')
    subprocess.Popen([str(exe), str(paths.APP_DIR / 'spv_bridge.py'), 'backup', '--project-id', pid], cwd=str(paths.APP_DIR),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def prompt_for(db, pid, target):
    if target not in PROMPT_TARGETS:
        raise ValueError(tr('Bilinmeyen uygulayıcı: ') + target)
    store = radar.store_for(db, pid)
    if not store.exists():
        raise FileNotFoundError(tr('Bu proje için kayıtlı hafıza yok.'))
    return build_prompt(store.state(), target, radar.memory_context(db, pid))


def write_prompt(db, pid, target):
    return agents.write_prompt(pid, target, prompt_for(db, pid, target))


def local_folder(db, pid):
    for s in db.sources(pid):
        if s['role'] == 'primary':
            folder = Path(os.path.expandvars(s['path']))
            return folder if folder.is_dir() else None
    return None


def open_agent(db, pid, agent):
    folder = local_folder(db, pid)
    if not folder:
        raise FileNotFoundError(tr('Bu cihazda proje klasörü tanımlı değil.'))
    project = db.project(pid)
    agents.launch(agent, str(folder), prompt_for(db, pid, agent), project_id=pid, project_name=project['name'])
    return str(folder)
