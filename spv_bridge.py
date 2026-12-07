#!/usr/bin/env python3
"""ARYA ve Akıllı Ajan Merkezi için tek giriş noktası (ayrı süreç; serbest komut çalıştırmaz).

  spv_bridge.py ask      stdin: {"text", "channel", "context"}  → stdout: {"handled","text","context","action"}
  spv_bridge.py notify   yeni bildirimleri Ajan Merkezi Telegram kuyruğuna ekler
  spv_bridge.py sync     hafızayı şimdi eşitler
  spv_bridge.py backup --project-id P   onaylı kapsamla yedek alır
"""
import argparse, json, sys
from pathlib import Path
from spv.i18n import tr

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Bu kanallar yan etkili işlem başlatamaz.
READ_ONLY_CHANNELS = ('telegram',)


def ask(payload):
    from spv import assistant, paths
    from spv.db import DB
    if not paths.DB_PATH.is_file():
        return {'handled': True, 'text': tr('SPV veritabanı bu bilgisayarda henüz oluşturulmamış.'), 'context': {}, 'action': None}
    channel = str(payload.get('channel') or 'yazi')[:20]
    db = DB.readonly()
    try:
        return assistant.answer(db, str(payload.get('text') or '')[:500], payload.get('context'), channel,
                                allow_actions=channel not in READ_ONLY_CHANNELS)
    finally:
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(prog='spv_bridge')
    parser.add_argument('command', choices=['ask', 'notify', 'sync', 'backup'])
    parser.add_argument('--project-id')
    args = parser.parse_args(argv)
    if args.command == 'ask':
        raw = sys.stdin.buffer.read().decode('utf-8-sig') or '{}'
        print(json.dumps(ask(json.loads(raw)), ensure_ascii=False))
    elif args.command == 'notify':
        from spv import notify
        from spv.db import DB
        print(json.dumps({'sent': bool(notify.check(DB()))}))
    elif args.command == 'sync':
        from spv import sync
        from spv.service import Service
        print(json.dumps(sync.sync_now(Service()), ensure_ascii=False))
    else:
        from spv import actions
        if not args.project_id:
            parser.error(tr('--project-id gerekli'))
        actions.run_backup(args.project_id)
        print('ok')


if __name__ == '__main__':
    if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
