"""SPV araçları için BAĞIMSIZ MCP sunucusu ('SmartProjectVaultCommunity').

Araç fonksiyonları düz Python fonksiyonlarıdır (birim test edilebilir). `mcp` paketi kuruluysa
`python -m spv.mcp_adapter` stdio sunucusu başlatır. Kayıt için istemciye elle eklenir (SPV_MCP_BAGLA.bat).
Hiçbir harici API çağrısı yapmaz.
"""
import json, uuid, datetime
from pathlib import Path
from . import paths, protocol as P
from .i18n import tr, trf

INDEX = paths.CENTRAL / 'index.json'


def _db():
    from .db import DB
    return DB.readonly() if paths.DB_PATH.is_file() else None


def _store(project):
    """Kimlik veya ad ile proje kaydı: önce SPV veritabanı, sonra spv_cli dizini."""
    db = _db()
    if db:
        try:
            for p in db.projects():
                if project == p['project_id'] or str(p['name']).casefold() == str(project).casefold():
                    d = Path(p.get('protocol_dir') or paths.CENTRAL / p['project_id'])
                    if (d / 'project.json').is_file():
                        return P.Store(d)
        finally:
            db.close()
    try:
        ix = json.loads(INDEX.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        ix = {}
    for pid, rec in ix.items():
        if project in (pid, rec.get('name')) or str(rec.get('name', '')).casefold() == str(project).casefold():
            for d in rec.get('dirs', []):
                if (Path(d) / 'project.json').is_file():
                    return P.Store(d)
    if project and all(c.isalnum() or c in '-_' for c in project) and (paths.CENTRAL / project / 'project.json').is_file():
        return P.Store(paths.CENTRAL / project)
    raise KeyError(trf('SPV projesi bulunamadı: {}', project))


def spv_status(project: str) -> dict:
    """Projenin güncel durumu: ilerleme (3 gösterge), sıradaki görev, açık sorunlar. Salt okunur."""
    st = _store(project).state()
    return {'project': st['project'].get('name'), 'project_id': st['project'].get('project_id'), 'progress': st['progress'],
            'next_task': st['next_task'], 'current_version': st['current_version'], 'last_session': st['last_session'],
            'open_issues': [i for i in st['issues'].values() if i['status'] == 'open'],
            'tasks': [{k: t[k] for k in ('task_id', 'title', 'status', 'weight')} for t in st['tasks'].values()]}


def spv_ask(question: str) -> str:
    """SPV kayıtlarına Türkçe soru (projeler, yedekler, kapasite, cihazlar, bekleyen işler). Salt okunur."""
    from . import assistant
    db = _db()
    if not db:
        return tr('SPV veritabanı bu bilgisayarda yok.')
    try:
        return assistant.answer(db, 'spv ' + question, channel='mcp')['text']
    finally:
        db.close()


def spv_session_start(project: str, agent: str, goal: str) -> dict:
    """Çalışmaya başlarken oturum açar; dönen session_id ara kayıt ve kapanışta kullanılır."""
    sid = 'ses-' + datetime.datetime.now().strftime('%Y%m%d%H%M%S') + '-' + uuid.uuid4().hex[:6]
    _store(project).append({'type': 'session_start', 'agent': agent, 'session_id': sid, 'data': {'goal': P.redact(goal)}})
    return {'ok': True, 'session_id': sid}


def spv_session_end(project: str, agent: str, session_id: str, summary: str, outcome: str = 'completed',
                    next_task: str = None, reason: str = None, user_action: str = None) -> dict:
    """Oturumu kapatır. outcome: completed|interrupted|failed. Kota bittiyse reason='quota'.
    user_action: kullanıcıdan beklenen işlem varsa kısa açıklama."""
    if outcome not in ('completed', 'interrupted', 'failed'):
        raise ValueError(tr('Geçersiz sonuç: ') + outcome)
    data = {'summary': P.redact(summary), 'outcome': outcome, 'next_task': next_task,
            'reason': reason, 'user_action': P.redact(user_action) if user_action else None}
    ev = _store(project).append({'type': 'session_end', 'agent': agent, 'session_id': session_id,
                                 'data': {k: v for k, v in data.items() if v is not None}})
    return {'ok': True, 'event_id': ev['event_id']}


def spv_checkpoint(project: str, agent: str, session_id: str, summary: str, files: list = None, next_task: str = None) -> dict:
    """Önemli bir aşamada ara kayıt alır (kota kesintisine karşı)."""
    s = _store(project)
    ev = s.append({'type': 'checkpoint', 'agent': agent, 'session_id': session_id, 'data': {'summary': P.redact(summary), 'next_task': next_task}})
    if files:
        s.append({'type': 'files_changed', 'agent': agent, 'session_id': session_id, 'data': {'files': files}})
    return {'ok': True, 'event_id': ev['event_id']}


def spv_task_status(project: str, agent: str, task_id: str, status: str, note: str = None) -> dict:
    """Görev durumunu bildirir. 'verified' beyanı bağımsız doğrulama SAYILMAZ."""
    if status not in P.TASK_STATES:
        raise ValueError(tr('Geçersiz durum: ') + status)
    ev = _store(project).append({'type': 'task_status', 'agent': agent, 'task_id': task_id, 'data': {'status': status, 'note': note}})
    return {'ok': True, 'event_id': ev['event_id'], 'note': tr('verified beyanı yalnız iddia olarak kaydedilir') if status == 'verified' else ''}


def spv_record_failure(project: str, agent: str, attempt: str, why: str, task_id: str = None) -> dict:
    """Başarısız denemeyi kaydeder; sonraki uygulayıcı tekrar denemesin."""
    ev = _store(project).append({'type': 'failed_attempt', 'agent': agent, 'task_id': task_id, 'data': {'attempt': attempt, 'why': why}})
    return {'ok': True, 'event_id': ev['event_id']}


def spv_continue_prompt(project: str, target: str = 'generic') -> str:
    """Token tasarruflu devam promptu (gizli bilgiler maskeli). Kota biten uygulayıcıdan devralırken kullanılır."""
    from .memory import build_prompt
    store = _store(project)
    st = store.state()
    extra = None
    db = _db()
    if db:
        try:
            pid = st['project'].get('project_id')
            if pid and db.project(pid):
                from . import radar
                extra = radar.memory_context(db, pid)
        finally:
            db.close()
    return build_prompt(st, target, extra)


TOOLS = [spv_status, spv_ask, spv_session_start, spv_checkpoint, spv_session_end, spv_task_status, spv_record_failure, spv_continue_prompt]


def serve():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as e:
        raise SystemExit(tr('mcp paketi kurulu değil. Adaptör fonksiyonları yine de içe aktarılabilir; sunucu için: pip install mcp')) from e
    m = FastMCP('SmartProjectVaultCommunity')
    for fn in TOOLS:
        m.tool()(fn)
    m.run(transport='stdio')


if __name__ == '__main__':
    serve()
