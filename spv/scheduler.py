"""Windows Görev Zamanlayıcısı entegrasyonu (görev adı: SmartProjectVaultCommunity-<SID>)."""
import os, sys, subprocess, datetime
from enum import IntEnum
from typing import NamedTuple
from pathlib import Path
from . import paths

TASK_PS = r'''
$ErrorActionPreference='Stop'
$id=[Security.Principal.WindowsIdentity]::GetCurrent()
$name=$env:SPV_TASK_PREFIX+$id.User.Value
if ($env:SPV_TASK_MODE -eq 'remove') {
    $task=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($task) { Unregister-ScheduledTask -TaskName $name -Confirm:$false }
    Write-Output 'Removed'; exit 0
}
if ($env:SPV_TASK_MODE -eq 'query') {
    $t=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if (-not $t) { Write-Output 'NONE'; exit 0 }
    $i=Get-ScheduledTaskInfo -TaskName $name
    Write-Output ('STATE='+$t.State+'|NEXT='+$i.NextRunTime.ToString('yyyy-MM-dd HH:mm')+'|LAST='+$i.LastRunTime.ToString('yyyy-MM-dd HH:mm')+'|RESULT='+$i.LastTaskResult); exit 0
}
$at=[DateTime]::Today.Add([TimeSpan]::ParseExact($env:SPV_TASK_CLOCK,'hh\:mm',[Globalization.CultureInfo]::InvariantCulture))
if ($env:SPV_TASK_FREQ -eq 'weekdays') { $timer=New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At $at }
elseif ($env:SPV_TASK_FREQ -eq 'weekly') { $timer=New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At $at }
else { $timer=New-ScheduledTaskTrigger -Daily -At $at }
$action=New-ScheduledTaskAction -Execute $env:SPV_TASK_EXE -Argument ('"'+$env:SPV_TASK_FILE+'" --scheduled') -WorkingDirectory $env:SPV_TASK_DIR
$principal=New-ScheduledTaskPrincipal -UserId $id.Name -LogonType Interactive -RunLevel Limited
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($timer) -Principal $principal -Settings $settings -Force | Out-Null
$registered=Get-ScheduledTask -TaskName $name
$actual=[DateTimeOffset]::Parse($registered.Triggers[0].StartBoundary,[Globalization.CultureInfo]::InvariantCulture).LocalDateTime
if ($actual.ToString('HH:mm',[Globalization.CultureInfo]::InvariantCulture) -ne $env:SPV_TASK_CLOCK) { throw 'Registered trigger time mismatch' }
$info=Get-ScheduledTaskInfo -TaskName $name
Write-Output ('Saat: '+$actual.ToString('HH:mm')+' | NextRunTime: '+$info.NextRunTime.ToString('yyyy-MM-dd HH:mm:ss')+' | Ad: '+$name)
'''
PREFIX = 'SmartProjectVaultCommunity-'


class Code(IntEnum):
    OK = 0
    FAILED = 1
    PARTIAL = 2
    SCOPE = 3
    CAPACITY = 4
    CONNECTION = 5
    BUSY = 6
    NO_APPROVAL = 7
    SKIPPED = 8


class Result(NamedTuple):
    code: Code
    summary: str


def _run(mode, interval='daily', clock='18:00', prefix=PREFIX, script=None):
    if os.name != 'nt':
        raise RuntimeError('Windows görev zamanlayıcısı yalnızca Windows üzerinde kullanılabilir.')
    exe = Path(sys.executable).with_name('pythonw.exe')
    env = os.environ.copy()
    env.update(SPV_TASK_MODE=mode, SPV_TASK_FREQ=interval, SPV_TASK_CLOCK=clock, SPV_TASK_EXE=str(exe), SPV_TASK_PREFIX=prefix,
               SPV_TASK_FILE=str(script or (paths.APP_DIR / 'spv_app.py')), SPV_TASK_DIR=str(paths.APP_DIR))
    p = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', TASK_PS], env=env, capture_output=True, text=True,
                       errors='replace', timeout=60, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if p.returncode:
        raise RuntimeError('Windows görevi değiştirilemedi: ' + (p.stderr or p.stdout)[-600:])
    return p.stdout.strip()


def register(interval, clock, prefix=PREFIX):
    datetime.datetime.strptime(clock, '%H:%M')
    return _run('register', interval, clock, prefix)


def remove(prefix=PREFIX):
    return _run('remove', prefix=prefix)


def query(prefix=PREFIX):
    out = _run('query', prefix=prefix)
    if out == 'NONE':
        return None
    return dict(x.split('=', 1) for x in out.split('|'))


def next_due(interval, clock, now=None):
    now = now or datetime.datetime.now()
    h, m = map(int, clock.split(':'))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if interval == 'weekly':
        t += datetime.timedelta(days=(7 - t.weekday()) % 7)
    if t <= now:
        t += datetime.timedelta(days=7 if interval == 'weekly' else 1)
    if interval == 'weekdays' and t.weekday() >= 5:
        t += datetime.timedelta(days=7 - t.weekday())
    return t.timestamp()
