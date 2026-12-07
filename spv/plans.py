"""Kullanıcı onay stüdyosu mantığı: öneri planı ≠ taslak ≠ onaylı plan.

A/B/C/D seçimi; D = yedekleme dışında (silme veya "gereksiz" anlamına GELMEZ).
"""
import json, os
from pathlib import Path
from .db import now

OPTS = ('A', 'B', 'C', 'D')


def backup_excluded(db, project_id):
    return bool(db.setting(f'backup_excluded:{project_id}', False))


def latest(db, kind):
    return db.one('SELECT * FROM plans WHERE kind=? ORDER BY id DESC LIMIT 1', (kind,))


def items(db, plan_id):
    return {r['project_id']: r for r in db.q('SELECT * FROM plan_items WHERE plan_id=?', (plan_id,))}


def new_draft(db, from_plan_id=None, name='Taslak', source='kullanıcı'):
    cur = db.x('INSERT INTO plans(kind,name,created,source) VALUES(?,?,?,?)', ('draft', name, now(), source))
    pid = cur.lastrowid
    if from_plan_id:
        for r in db.q('SELECT * FROM plan_items WHERE plan_id=?', (from_plan_id,)):
            if backup_excluded(db, r['project_id']):
                set_option(db, pid, r['project_id'], 'D')
            else:
                db.x('INSERT INTO plan_items VALUES(?,?,?,?,?,?,?)', (pid, r['project_id'], r['option'], r['est_local'], r['est_cloud'], r['manifest_hash'], r['review']))
    return pid


def set_option(db, plan_id, project_id, option):
    if option not in OPTS:
        raise ValueError(option)
    if not db.one("SELECT 1 FROM plans WHERE id=? AND kind IN ('draft','recommendation')", (plan_id,)):
        raise ValueError('Onaylı planın profil seçimi düzenlenemez; yeni taslak açın.')
    if backup_excluded(db, project_id):
        option = 'D'
    inv = db.project(project_id).get('inventory_json')
    est = json.loads(inv)['opts'].get(option, {}) if inv and option in 'ABC' else {}
    db.x('INSERT OR REPLACE INTO plan_items(plan_id,project_id,option,est_local,est_cloud,manifest_hash,review) VALUES(?,?,?,?,?,?,'
         '(SELECT review FROM plan_items WHERE plan_id=? AND project_id=?))', (plan_id, project_id, option, est.get('local', 0), est.get('cloud', 0), None, plan_id, project_id))
    return option


def review_flags(db, project_id, option):
    """Eksik kural, belirsiz kaynak, erişilemeyen konum → inceleme bekliyor."""
    flags = []
    if option in ('A', 'B') and not db.one('SELECT 1 FROM profiles WHERE project_id=? AND profile=?', (project_id, option)):
        flags.append('profil kuralı yok')
    for s in db.sources(project_id):
        if s['in_backup'] and not os.path.exists(os.path.expandvars(s['path'])):
            flags.append('erişilemeyen konum: ' + s['path'])
    inv = db.project(project_id).get('inventory_json')
    if inv:
        j = json.loads(inv)
        if j.get('status') in ('coklu', 'belirsiz'):
            flags.append('sürüm kararı kesin değil')
        if option in 'AB' and j.get('uncertain'):
            flags.append(f"{len(j['uncertain'])} kararsız dosya/klasör")
    return flags


def approve(db, draft_id, note='', service=None):
    """Taslağı onaylı plana dönüştürür (yeni kayıt; eski onaylar tarihçe olarak kalır)."""
    if not db.one("SELECT 1 FROM plans WHERE id=? AND kind='draft'", (draft_id,)):
        raise ValueError('Onay için geçerli bir taslak gerekli.')
    draft = items(db, draft_id)
    prepared = {}
    if service:
        from .capacity import estimate_rows
        for pid, r in draft.items():
            if r['option'] in 'ABC':
                scope = service.scope_hash(pid, r['option'])
                ms = service.manifests(pid, r['option'])
                if not any(m.included for m in ms) or any(m.errors for m in ms):
                    raise ValueError(f'{db.project(pid)["name"]}: boş/okunamayan seçim; plan onaylanmadı.')
                es = [estimate_rows(m.rows) for m in ms]
                if scope != service.scope_hash(pid, r['option']):
                    raise ValueError(f'{db.project(pid)["name"]}: onay sırasında kapsam değişti; önizlemeyi yeniden açın.')
                prepared[pid] = (sum(e['local'] for e in es), sum(e['cloud_est'] for e in es), scope, sum(e['upper'] for e in es))
    with db.write_transaction() as con:
        if draft != items(db, draft_id):
            raise ValueError('Taslak onay sırasında değişti; önizlemeyi yenileyin.')
        cur = con.execute('INSERT INTO plans(kind,name,created,approved_at,source,data_json) VALUES(?,?,?,?,?,?)',
                          ('approved', 'Onaylı plan', now(), now(), f'taslak #{draft_id}', json.dumps({'note': note, 'live_estimates': bool(service), 'upper': sum(x[3] for x in prepared.values()) if service else None}, ensure_ascii=False)))
        aid = cur.lastrowid
        for pid, r in draft.items():
            loc, cloud, stamp, _ = prepared.get(pid, (r['est_local'], r['est_cloud'], None, None))
            con.execute('INSERT INTO plan_items VALUES(?,?,?,?,?,?,?)', (aid, pid, r['option'], loc, cloud, stamp,
                                                                        '; '.join(review_flags(db, pid, r['option'])) or None))
        con.execute('INSERT INTO history(time,name,result,detail,origin) VALUES(?,?,?,?,?)',
                    (now(), 'Plan onaylandı', 'Başarılı', f'plan #{aid}', 'v14'))
    return aid


def export(db, plan_id, path):
    pl = db.one('SELECT * FROM plans WHERE id=?', (plan_id,))
    out = {'schema': 'spv.backup_plan/1.0', 'plan': pl, 'items': []}
    for pid, r in items(db, plan_id).items():
        p = db.project(pid)
        out['items'].append({'project_id': pid, 'project': p['name'], 'option': r['option'], 'est_local': r['est_local'], 'est_cloud': r['est_cloud'],
                             'review': r['review'], 'sources': [s['path'] for s in db.sources(pid) if s['in_backup']]})
    Path(path).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return path


def totals(db, plan_id):
    it = items(db, plan_id)
    sel = [r for r in it.values() if r['option'] in 'ABC']
    return {'projects': len(sel), 'local': sum(r['est_local'] or 0 for r in sel), 'cloud_est': sum(r['est_cloud'] or 0 for r in sel),
            'note': 'Toplam bulut tahmini projeler arası ortak içerik düşülmeden üst sınırdır; analizdeki tekrar-farkında değer daha düşüktür.'}
