"""Agent Bridge — kurulu uygulayıcıları yerelde algılar ve proje klasöründe başlatır.

Algılama gerçektir: PATH'te komut bulunmalı ve `--version` yanıt vermelidir. Kurulu değilse "kurulu değil" gösterilir.
Prompt aktarımı (yerel --help çıktısıyla doğrulandı, 02.12.2026):
  claude [prompt]          → etkileşimli oturum, ilk mesaj olarak
  codex [PROMPT]           → etkileşimli oturum, ilk mesaj olarak
  opencode --prompt <metin> [project]
Prompt dosyaya yazılır ve PowerShell içinde Get-Content ile okunur (tırnak/kaçış sorunları olmadan).
"""
import os, shutil, subprocess, datetime, json, re, sys, base64
from pathlib import Path
from . import paths
from .i18n import tr, trf

AGENTS = {
    'claude': {'title': tr('Claude Code'), 'cmd': 'claude', 'prompt_arg': 'positional'},
    'codex': {'title': tr('Codex CLI'), 'cmd': 'codex', 'prompt_arg': 'positional'},
    'opencode': {'title': 'OpenCode', 'cmd': 'opencode', 'prompt_arg': '--prompt'},
}


def candidate_paths(cmd):
    """Prefer native executable or npm .cmd shim over PowerShell .ps1 shim."""
    dirs = os.environ.get('PATH', '').split(os.pathsep)
    if os.name == 'nt':
        try:
            import winreg
            for hive, key in ((winreg.HKEY_CURRENT_USER, 'Environment'), (winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment')):
                try:
                    with winreg.OpenKey(hive, key) as k:
                        dirs.extend(os.path.expandvars(winreg.QueryValueEx(k, 'Path')[0]).split(os.pathsep))
                except OSError:
                    pass
        except ImportError:
            pass
        dirs.extend([str(Path(os.environ.get('APPDATA', '')) / 'npm'), str(Path.home() / '.local' / 'bin')])
    seen = set()
    for d in dirs:
        if not d.strip(): continue
        for ext in (('.exe', '.cmd', '.bat', '.ps1', '') if os.name == 'nt' else ('',)):
            f = Path(os.path.expandvars(d.strip().strip('"'))) / (cmd + ext)
            if f.is_absolute() and f.is_file() and str(f).casefold() not in seen:
                seen.add(str(f).casefold()); yield str(f)
    found = shutil.which(cmd)
    if found and str(found).casefold() not in seen:
        yield str(Path(found).resolve())


def ps_args(command, *flags):
    return ['powershell.exe', '-NoProfile', *flags, '-EncodedCommand', base64.b64encode(command.encode('utf-16le')).decode('ascii')]


def detect(timeout=20, only=None):
    out = {}
    for key, a in AGENTS.items():
        if only and key != only: continue
        candidates = list(candidate_paths(a['cmd']))
        info = {'key': key, 'title': a['title'], 'installed': False, 'path': candidates[0] if candidates else None, 'version': None, 'note': ''}
        errors = []
        for path in candidates:
            try:
                cmd = '$ErrorActionPreference="Stop"; [Console]::OutputEncoding=[System.Text.Encoding]::UTF8; & ' + _ps_quote(path) + ' --version; exit $LASTEXITCODE'
                argv = ps_args(cmd, '-NonInteractive') if os.name == 'nt' else [path, '--version']
                r = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                ver = [line.strip() for line in (r.stdout or r.stderr).splitlines() if re.search(r'\d+\.\d+', line)]
                if r.returncode == 0 and ver:
                    info.update(installed=True, path=path, version=ver[0][:80]); break
                errors.append(Path(path).name + tr(': çıkış ') + str(r.returncode) + tr(' / sürüm yanıtı yok'))
            except (OSError, subprocess.TimeoutExpired) as e:
                errors.append(Path(path).name + ': ' + type(e).__name__)
        if not info['installed']:
            info['note'] = (tr('Komut bulundu, sürüm doğrulanamadı: ') + '; '.join(errors)) if candidates else tr('Kurulu değil (PATH ve bilinen konumlarda bulunamadı).')
        out[key] = info
    return out


def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def write_prompt(project_id, agent, text):
    paths.ensure()
    d = paths.STATE / 'prompts'
    d.mkdir(exist_ok=True)
    f = d / f'{project_id}-{agent}-{datetime.datetime.now():%Y%m%d-%H%M%S}.md'
    f.write_text(text, encoding='utf-8')
    return f


def launch_command(agent, folder, prompt_file=None, project_name=None, session_env=None, record_project=None, executable=None):
    """PowerShell komut dizisini döndürür (test edilebilir)."""
    a = AGENTS[agent]
    invocation = _ps_quote(executable) if executable else a['cmd']
    parts = ["$ErrorActionPreference = 'Stop'", f'Set-Location -LiteralPath {_ps_quote(folder)}']
    if agent == 'claude':
        parts.append('Remove-Item Env:CLAUDE_CODE_CHILD_SESSION -ErrorAction SilentlyContinue')
    for k, v in (session_env or {}).items():
        parts.append(f'$env:{k}={_ps_quote(v)}')
    title = f'SPV • {a["title"]} • {project_name or Path(folder).name}'
    parts.append(f'$Host.UI.RawUI.WindowTitle={_ps_quote(title)}')
    if prompt_file:
        parts.append(f'$spvPrompt = Get-Content -Raw -Encoding UTF8 -LiteralPath {_ps_quote(prompt_file)}')
        if a['prompt_arg'] == 'positional':
            parts.append(f'& {invocation} $spvPrompt')
        else:
            parts.append(f'& {invocation} --prompt $spvPrompt')
    else:
        parts.append(f'& {invocation}')
    if record_project:
        command = parts.pop()
        exe = Path(sys.executable).with_name('python.exe') if os.name == 'nt' else Path(sys.executable)
        helper = paths.APP_DIR / 'tools' / 'agent_session.py'
        base = f'& {_ps_quote(exe)} {_ps_quote(helper)}'
        parts += [f'$env:SPV_SESSION = {base} start {_ps_quote(record_project)} {_ps_quote(agent)}',
                  "if ($LASTEXITCODE -ne 0 -or -not $env:SPV_SESSION) { throw 'SPV session start failed' }",
                  f'$spvRc=1; try {{ {command}; $spvRc=$LASTEXITCODE }} finally {{ {base} end {_ps_quote(record_project)} {_ps_quote(agent)} $env:SPV_SESSION $spvRc; Remove-Item Env:SPV_SESSION -ErrorAction SilentlyContinue }}']
    return '; '.join(parts)


def launch(agent, folder, prompt_text=None, project_id='p', project_name=None, session_env=None, dry_run=False):
    det = detect(only=agent)
    if not det[agent]['installed']:
        raise RuntimeError(trf('{} kurulu değil veya yanıt vermiyor: {}', AGENTS[agent]["title"], det[agent]["note"]))
    if not Path(folder).is_dir():
        raise FileNotFoundError(trf('Proje klasörü bulunamadı: {}', folder))
    pf = write_prompt(project_id, agent, prompt_text) if prompt_text else None
    central = paths.CENTRAL / project_id / 'project.json'
    cmd = launch_command(agent, folder, pf, project_name, session_env, record_project=project_id if central.is_file() else None, executable=det[agent]["path"])
    if dry_run:
        return cmd
    subprocess.Popen(ps_args(cmd, '-NoExit'), cwd=folder,
                     creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))
    return cmd


def open_terminal(folder):
    subprocess.Popen(['powershell.exe', '-NoExit', '-NoProfile', '-Command', f'Set-Location -LiteralPath {_ps_quote(folder)}'],
                     cwd=folder, creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))


def copy_to_clipboard(root, text):
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update_idletasks()
