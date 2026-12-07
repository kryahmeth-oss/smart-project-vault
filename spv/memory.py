"""Project Memory — "kaldığım yerden devam et" özetleri ve uygulayıcı promptları.

Promptlar tüm geçmişi tekrar etmez: güncel durum + kritik kararlar + başarısız denemeler + açık sorunlar +
sıradaki görev + kaynak referansları. Gizli anahtar/parola kalıpları otomatik maskelenir.
"""
from .protocol import redact, PROJECT_STATE_TR, TASK_STATE_TR
from .i18n import tr, trf, pct

AGENT_NOTES = {
    'claude': tr('Claude Code: Değişiklikten önce ilgili dosyaları oku; kapsam dışı refactor yapma.'),
    'codex': tr('Codex CLI: Kısa, hedefli değişiklikler yap; her aşamada testi çalıştır.'),
    'gpt': tr('GPT: Eldeki kanıtlardan kapsamı ve sıradaki görevi çıkar. Bilinmeyen hedefleri ve kabul koşullarını kullanıcıyla netleştir.'),
    'opencode': tr('OpenCode: Yalnız belirtilen görev üzerinde çalış; sonuçları SPV kaydına işle.'),
    'generic': '',
}


def last_development(st, extra):
    return extra.get('last_dev') or next((v.get('label') for v in reversed(st.get('versions', [])) if v.get('kind') == 'last_dev'), None) or tr('Bilinmiyor')


def purpose_and_goals(st):
    project, imported = st.get('project', {}), st.get('imported_memory', {})
    return (project.get('why_started') or imported.get('why_started') or project.get('description'),
            project.get('goals') or '\n'.join(imported.get('initial_goals') or []))


def pending_fields(st):
    purpose, goals = purpose_and_goals(st)
    tasks = [t for t in st['tasks'].values() if t['status'] != 'cancelled']
    resolved = {tr('Projenin amacı'): purpose, tr('Kullanıcı hedefleri'): goals,
                tr('Görev listesi ve ölçülebilir kabul koşulları'): tasks and all((t['acceptance'] or '').strip() for t in tasks)}
    return [field for field in st.get('imported_memory', {}).get('requested_missing_fields', []) if not resolved.get(field)]


def decision_lines(st, limit):
    rules = st.get('imported_memory', {}).get('user_rules') or []
    decisions = [str(d['decision']) + (f" — {d['reason']}" if d.get('reason') else '') for d in st['decisions'][-limit:]]
    return list(dict.fromkeys([*decisions, *rules]))


def resume_summary(st):
    imported = st.get('imported_memory', {})
    session = st.get('last_session') or {}
    session_time = session.get('ended') or session.get('started') or ''
    note_time = st.get('resume_summary_time') or ''
    if session.get('summary') and session_time > note_time:
        return session['summary']
    return (st.get('resume_summary') or session.get('summary') or st.get('next_task')
            or imported.get('reported_next_task') or imported.get('next_task'))


def progress_text(prog):
    return trf('Geliştirme %{} · Doğrulanmış %{} · Hazırlık %{}', prog['dev'], prog['verified'], prog['readiness']) if prog.get('known') else tr('Bilinmiyor')


def project_status(st, extra):
    status = PROJECT_STATE_TR.get(extra.get('status') or st.get('status'), tr('Belirlenmedi'))
    return trf('{} · Sürekli geliştirme', status) if st.get('project_lifecycle') == 'continuous' else status


def imported_details(st):
    data = st.get('imported_memory', {})
    result = []
    version = data.get('version_context', {})
    if version:
        labels = {'reported_latest': tr('Bildirilen güncel sürüm'), 'reported_latest_or_candidate': tr('Bildirilen sürüm / aday'),
                  'path': tr('Bildirilen yol'), 'historical': tr('Geçmiş sürüm'), 'run_verified': tr('Pakette çalışma doğrulaması'),
                  'confidence': tr('Güven düzeyi'), 'source': tr('Kaynak'), 'inventory_note': tr('Envanter notu')}
        result.append((tr('Aktarılan sürüm bilgisi'), '\n'.join(f"• {labels.get(k, k.replace('_', ' '))} — {v}" for k, v in version.items())))
    if data.get('historical_observations'):
        evidence = {'user_statement': tr('kullanıcı beyanı'), 'previous_assistant_or_delivery_report': tr('önceki teslim raporu'),
                    'current_conversation_codex_report': tr('bu çalışmanın Codex raporu')}
        result.append((tr('Geçmiş proje notları'), '\n'.join(
            f"• {r['text']} [{evidence.get(r['evidence_level'], r['evidence_level'])}]" for r in data['historical_observations'])))
    if data.get('task_candidates'):
        result.append((tr('Önerilen görevler'), '\n'.join(f"• {t['title']} — {t['acceptance']}" for t in data['task_candidates'])))
    for key, label in (('local_evidence_paths_from_codex', tr('Aktarılan kanıt yolları')),
                       ('related_projects_proposed', tr('Önerilen proje ilişkileri'))):
        if data.get(key):
            result.append((label, '\n'.join(f'• {x}' for x in data[key])))
    fields = pending_fields(st)
    if fields:
        result.append((tr('İnceleme bekleyen alanlar'), '\n'.join(f'• {x}' for x in fields)))
    if data.get('master_roadmap'):
        stage_labels = {'completed': tr('Tamamlandı (kullanıcı kabulü)'), 'reported_done': tr('Tamamlandığı bildirildi'),
                        'package_ready_pending_import': tr('Hafıza paketi aktarıldı'), 'planned': tr('Planlandı')}
        result.append((tr('18 aşamalı SPV ana yol haritası'), '\n'.join(
            f"{s['stage']}. {s['name']} — {stage_labels.get(s['state'], s['state'])}" for s in data['master_roadmap'])))
    return result


def memory_answers(st, extra=None):
    """Tek ekranda cevaplanacak sorular → (soru, cevap) listesi."""
    extra = extra or {}
    purpose, goals = purpose_and_goals(st)
    tasks = list(st['tasks'].values())
    done = [t for t in tasks if t['status'] == 'verified']
    impl = [t for t in tasks if t['status'] == 'implemented']
    oi = [i for i in st['issues'].values() if i['status'] == 'open']
    last_test = st['tests'][-1] if st['tests'] else None
    ls = st.get('last_session')
    files = st['files'][-1]['files'] if st['files'] else []
    prog, manual = st['progress'], st.get('manual') or extra.get('manual')
    revision = st.get('revision')
    progress = [(trf('Mevcut revizyon · {}', revision['title']), progress_text(revision['progress']))] if revision else []
    if st.get('project_lifecycle') != 'continuous':
        progress.append((tr('Görevlerden hesaplanan ilerleme'), progress_text(prog)))
    return [
        (tr('Bu projeyi neden başlattık?'), purpose or tr('Kayıt yok')),
        (tr('Başlangıç hedeflerimiz neydi?'), goals or tr('Kayıt yok')),
        (tr('Genel proje durumu'), project_status(st, extra)),
        (tr('Hangi kararları aldık?'), '\n'.join(f'• {d}' for d in decision_lines(st, 8)) or tr('Kayıt yok')),
        (tr('En son hangi uygulayıcı çalıştı?'), (f"{ls['agent']} · {ls['started']}" + ('' if ls.get('ended') else tr(' · oturum KAPATILMADI'))) if ls else (st.get('last_agent') or tr('Kayıt yok'))),
        (tr('En son hangi dosyalar değiştirildi?'), '\n'.join(files[:15]) or tr('Kayıt yok')),
        (tr('Son çalışan sürüm hangisi?'), extra.get('last_working') or st.get('current_version') or tr('Kayıt yok')),
        (tr('Son geliştirme sürümü hangisi?'), last_development(st, extra)),
        (tr('Son kayıtlı proje notu nedir?'), (st.get('notes') or [{}])[-1].get('text') or tr('Kayıt yok')),
        (tr('Son test sonucu nedir?'), (trf('{}: {} · sürüm {} · {} · {}', last_test['name'], last_test['result'], last_test.get('version') or '?', tr('bağımsız kanıt') if last_test['independent'] else tr('uygulayıcı beyanı'), last_test['time'][:16])) if last_test else tr('Kayıt yok')),
        (tr('Hangi işler tamamlandı (doğrulanmış)?'), '\n'.join(f"• {t['task_id']} {t['title']}" for t in done) or tr('Yok')),
        (tr('Hangi işler doğrulanmadı?'), '\n'.join(f"• {t['task_id']} {t['title']}" for t in impl) or tr('Yok')),
        *progress,
        (tr('Manuel ilerleme tahmini'), f"{pct(manual['value'], 'g')} {manual.get('note') or ''}".strip() if manual else tr('Bilinmiyor')),
        (tr('Hangi hatalar çözülmedi?'), '\n'.join(f"• [{i['severity']}] {i['title']}" for i in oi) or tr('Yok')),
        (tr('Hangi yöntemler denendi ve başarısız oldu?'), '\n'.join(f"• {f['attempt']} — {f.get('why') or ''}" for f in st['failed'][-10:]) or tr('Kayıt yok')),
        (tr('Kaldığımız nokta nedir?'), resume_summary(st) or tr('Kayıt yok')),
        (tr('Sıradaki görev nedir?'), st.get('next_task') or next_open_task(st) or tr('Belirtilmedi')),
        (tr('Son güvenilir bulut yedeği hangisi?'), extra.get('last_backup') or tr('Kayıt yok')),
    ] + imported_details(st)


def next_open_task(st):
    order = {'reopened': 0, 'in_progress': 1, 'implemented': 2, 'blocked': 3, 'planned': 4}
    cand = sorted((t for t in st['tasks'].values() if t['status'] in order), key=lambda t: (order[t['status']], -t['weight']))
    return f"{cand[0]['task_id']} {cand[0]['title']}" if cand else None


def build_prompt(st, target='generic', extra=None, max_items=8):
    extra = extra or {}
    proj = st.get('project', {})
    purpose, goals = purpose_and_goals(st)
    prog = st.get('progress') or {}
    name = proj.get('name', tr('Proje'))
    preferences = str(extra.get('preferences') or proj.get('preferences') or tr('Projeye özel kayıt yok; çalışan sürümü koru, kapsam dışına çıkma.'))
    lines = [trf('# Devam görevi: {}', name), '',
             trf('project_id: {} · SPV Protocol 1.0', proj.get('project_id'))]
    if extra.get('root'):
        lines.append(trf('Proje kökü: {}', extra['root']))
    if extra.get('protocol_dir'):
        lines.append(trf('Kayıt klasörü: {}', extra['protocol_dir']))
    lines += ['', tr('## Başlangıç amacı ve hedefler'), purpose or tr('Bilinmiyor'), goals or tr('Bilinmiyor'),
              '', tr('## Kullanıcı tercihleri ve kurallar'), preferences, '', tr('## Güncel durum')]
    lines.append(tr('Genel proje durumu: ') + project_status(st, extra))
    revision = st.get('revision')
    if revision:
        lines.append(trf('Mevcut revizyon · {}: {}.', revision['title'], progress_text(revision['progress'])))
    elif prog.get('known'):
        lines.append(trf('İlerleme: geliştirme %{}, doğrulanmış %{}, kullanıma hazırlık %{}.', prog['dev'], prog['verified'], prog['readiness']))
    elif st.get('project_lifecycle') != 'continuous':
        lines.append(tr('İlerleme: bilinmiyor (görev planı yok).'))
    lines.append(trf('Son çalışan sürüm: {}', extra.get('last_working') or st.get('current_version') or tr('kayıtlı değil')))
    lines.append(tr('Son geliştirme sürümü: ') + last_development(st, extra))
    lines.append(tr('Son güvenilir yedek: ') + str(extra.get('last_backup') or tr('Kayıt yok')))
    tests = st.get('tests', [])
    passed = next((x for x in reversed(tests) if x.get('result') == 'pass' and x.get('independent')), None)
    lines.append(tr('Son bağımsız başarılı test: ') + (str(passed.get('name')) + ' / ' + str(passed.get('time')) if passed else tr('Kayıt yok')))
    done = [t for t in st['tasks'].values() if t['status'] == 'verified']
    lines.append(tr('Doğrulanmış görevler: ') + (', '.join(t['task_id'] for t in done) or tr('Yok')))
    if st.get('notes') and st['notes'][-1].get('text'):
        lines.append(tr('Son proje notu: ') + st['notes'][-1]['text'])
    ls = st.get('last_session')
    if ls:
        lines.append(trf('Son oturum: {} ({}) — {}', ls['agent'], ls['started'][:16], ls.get('summary') or '') + ('' if ls.get('ended') else tr(' [oturum kapatılmamış: son işler tamamlanmamış olabilir, önce doğrula]')))
    nxt = st.get('next_task') or next_open_task(st)
    resume = resume_summary(st)
    if resume and resume != nxt:
        lines += ['', tr('## Kaldığımız nokta'), resume]
    lines += ['', tr('## Sıradaki görev'), nxt or tr('Belirtilmedi — önce açık görevleri gözden geçir.')]
    open_tasks = [t for t in st['tasks'].values() if t['status'] in ('reopened', 'in_progress', 'implemented', 'blocked', 'planned')]
    if open_tasks:
        lines += ['', tr('## Açık görevler (öncelik sırasıyla)')]
        order = {'reopened': 0, 'in_progress': 1, 'implemented': 2, 'blocked': 3, 'planned': 4}
        for t in sorted(open_tasks, key=lambda t: (order[t['status']], -t['weight']))[:max_items]:
            lines.append(trf('- {} [{}] {} — kabul: {}', t['task_id'], TASK_STATE_TR.get(t['status'], t['status']), t['title'], t['acceptance'] or tr('tanımsız')))
    oi = [i for i in st['issues'].values() if i['status'] == 'open']
    if oi:
        lines += ['', tr('## Açık sorunlar')] + [f"- [{i['severity']}] {i['title']}" for i in oi[:max_items]]
    decisions = [d for d in decision_lines(st, max_items) if d not in preferences.splitlines()][:max_items]
    if decisions:
        lines += ['', tr('## Kritik kararlar (değiştirme)')] + [f'- {d}' for d in decisions]
    if st['failed']:
        lines += ['', tr('## Başarısız denemeler — tekrar deneme')] + [f"- {f['attempt']} — {f.get('why') or ''}" for f in st['failed'][-max_items:]]
    if st['files']:
        lines += ['', tr('## Son değişen dosyalar (referans)')] + [f"- {x}" for x in st['files'][-1]['files'][:12]]
    if extra.get('refs'):
        lines += ['', tr('## Kaynak referansları')] + [f'- {r}' for r in extra['refs'][:10]]
    for heading, detail in imported_details(st):
        lines += ['', f'## {heading}', detail]
    lines += ['', tr('## Kurallar'),
              tr('- Uygulamadan önce ilgili dosyaları oku; yalnız sıradaki göreve odaklan.'),
              tr('- Gerçek test yapmadan "doğrulandı" deme. Testleri `spv_cli.py run-test` ile çalıştır.'),
              tr('- Her anlamlı aşamada `spv_cli.py checkpoint` ile kayıt al; oturum sonunda `session-end`.')]
    note = AGENT_NOTES.get(target, '')
    if note:
        lines.append('- ' + note)
    return redact('\n'.join(lines)) + '\n'


def combine_prompt(memory, new_task):
    memory, new_task = memory.rstrip(), new_task.strip()
    heading = tr('\n\n## Kullanıcının yeni görevi\n')
    # A copied context or combined prompt can be pasted into the new-task field.
    base = memory.split(tr('\n\nKayıt aracı: '), 1)[0]
    for context in (memory, base):
        if context and new_task == context:
            new_task = ''
            break
        if context and new_task.startswith(context + heading):
            new_task = new_task[len(context + heading):].strip()
            break
    return redact(memory + (heading + new_task if new_task else '')) + '\n'
