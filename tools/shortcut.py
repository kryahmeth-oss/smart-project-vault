"""Güncel SPV masaüstü kısayolunu oluşturur."""
import sys
from pathlib import Path
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spv.i18n import tr  # noqa: E402
APP = Path(__file__).resolve().parent.parent
import win32com.client  # noqa: E402

shell = win32com.client.Dispatch('WScript.Shell')
target = Path(shell.SpecialFolders('Desktop')) / 'Smart Project Vault Community.lnk'
link = shell.CreateShortcut(str(target))
link.TargetPath = str(APP / 'BASLAT.bat')
link.WorkingDirectory = str(APP)
link.IconLocation = str(APP / 'assets' / 'vault.ico') + ',0'
link.Description = tr('Smart Project Vault Community Edition — proje yönetimi ve kurtarma')
link.WindowStyle = 7
link.Save()
print(target)
