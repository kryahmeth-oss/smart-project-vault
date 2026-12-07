"""Agent Bridge process lifecycle; never verifies tasks or measures active time."""
import os, sys, uuid, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spv import paths, protocol as P
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spv.i18n import tr  # noqa: E402


def run(action, pid, agent, session=None, rc=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', pid):
        raise ValueError(tr('Geçersiz proje kimliği'))
    store = P.Store(paths.CENTRAL / pid)
    if not store.exists():
        raise FileNotFoundError(tr('Merkezi proje kaydı yok'))
    if action == 'start':
        sid = 'bridge-' + uuid.uuid4().hex
        store.append({'type': 'session_start', 'agent': agent, 'session_id': sid, 'data': {'goal': tr('Agent Bridge oturumu')}})
        return sid
    if action == 'end':
        state = store.state()['sessions'].get(session)
        if state and not state.get('ended'):
            store.append({'type': 'session_end', 'agent': agent, 'session_id': session,
                          'data': {'outcome': 'interrupted' if rc == '0' else 'failed', 'summary': tr('Terminal süreci sona erdi; görev sonucu uygulayıcının kayıtlarıyla doğrulanmalıdır.')}})
        return 'ok'
    raise ValueError(action)


if __name__ == '__main__':
    print(run(*sys.argv[1:]))
