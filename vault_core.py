"""Smart Project Vault: explicit R2 access and Restic execution."""
import os, json, re, subprocess, shutil, tempfile, base64, hashlib, stat, fnmatch
from pathlib import Path
from dataclasses import dataclass

EXCLUDES=['node_modules','.venv','venv','__pycache__','.pytest_cache','.mypy_cache','.git','.env','.env.*','*.pem','*.key','*.pfx','*.p12','id_rsa','id_ed25519','credentials.json','secrets.json','smart_vault_store.sqlite3*','settings.dpapi','*.pyc']
@dataclass(repr=False)
class Credentials:
    endpoint:str
    bucket:str
    access:str
    secret:str
    password:str
    def validate(self):
        if not re.fullmatch(r'https://[a-fA-F0-9]{32}(?:\.(?:eu|fedramp))?\.r2\.cloudflarestorage\.com',self.endpoint):
            raise ValueError('Cloudflare R2 S3 HTTPS adresini girin (sonunda / olmadan).')
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]',self.bucket): raise ValueError('Bucket adı geçersiz.')
        if not self.access or not self.secret or len(self.password)<12: raise ValueError('Anahtarlar ve en az 12 karakterli arşiv parolası gerekli.')
    def env(self):
        self.validate()
        return {'RESTIC_REPOSITORY':f's3:{self.endpoint}/{self.bucket}', 'RESTIC_PASSWORD':self.password,'AWS_ACCESS_KEY_ID':self.access,'AWS_SECRET_ACCESS_KEY':self.secret,'AWS_DEFAULT_REGION':'auto','AWS_REGION':'auto'}

class SecretStore:
    def __init__(self,path=None):
        self.path=Path(path or (Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'SmartProjectVaultCommunity'/'settings.dpapi'))
    def save(self,c):
        if os.name!='nt': raise RuntimeError('Gizli bilgi saklama yalnızca Windows DPAPI ile kullanılabilir.')
        import win32crypt
        c.validate(); payload=json.dumps(vars(c),ensure_ascii=False).encode('utf-8')
        encrypted=win32crypt.CryptProtectData(payload,'SmartProjectVaultCommunity',None,None,None,1)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=self.path.parent,prefix='vault-')
        try:
            with os.fdopen(fd,'wb') as f: f.write(encrypted)
            os.replace(tmp,self.path)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
    def load(self):
        if not self.path.exists(): return None
        if os.name!='nt': raise RuntimeError('DPAPI kaydı bu ortamda açılamaz.')
        import win32crypt
        _,data=win32crypt.CryptUnprotectData(self.path.read_bytes(),None,None,None,1)
        c=Credentials(**json.loads(data.decode('utf-8'))); c.validate(); return c

class R2:
    def __init__(self,c):
        import boto3
        from botocore.config import Config
        c.validate(); self.c=c
        self.client=boto3.client('s3',endpoint_url=c.endpoint,region_name='auto',aws_access_key_id=c.access,aws_secret_access_key=c.secret,config=Config(connect_timeout=10,read_timeout=30,retries={'max_attempts':2,'mode':'standard'},s3={'addressing_style':'path'}))
    def usage(self):
        total=count=0; config=False
        for page in self.client.get_paginator('list_objects_v2').paginate(Bucket=self.c.bucket):
            for item in page.get('Contents',[]):
                total+=item['Size']; count+=1; config|=item['Key']=='config'
        return total,count,config

class Restic:
    def __init__(self,exe,settings):
        self.exe=str(Path(exe).resolve()); self.settings=settings
    def run(self,args,timeout=600,cwd=None):
        if not Path(self.exe).is_file(): raise RuntimeError('Restic çalıştırılabilir dosyası bulunamadı.')
        # Isolate provider/repository variables, never put secrets in command arguments.
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('RESTIC_','AWS_'))}
        env.update(self.settings)
        try:
            p=subprocess.run([self.exe,*args],env=env,capture_output=True,encoding='utf-8',errors='replace',timeout=timeout,cwd=cwd,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except subprocess.TimeoutExpired: raise RuntimeError('Restic zaman aşımına uğradı. Yedek başarılı sayılmadı.') from None
        if p.returncode!=0:
            err=(p.stderr or p.stdout)[-1800:]
            for k,v in self.settings.items():
                if ('KEY' in k or 'PASSWORD' in k) and v: err=err.replace(v,'[gizli]')
            raise RuntimeError(f'Restic hata kodu {p.returncode}: {err}')
        return p.stdout
    def version(self): return self.run(['version'],20).strip()
    def init(self): self.run(['init'])
    def snapshots(self):
        result=json.loads(self.run(['--json','snapshots']))
        if result is None: return []
        if not isinstance(result,list): raise RuntimeError('Snapshot listesi okunamadı.')
        return result
    def backup(self,path,tag='project'):
        args=['--json','backup','--tag',tag]
        for pat in EXCLUDES: args+=['--iexclude',pat]
        # Relative source avoids restoring system ancestor directories and their ACLs.
        source=Path(path).resolve()
        if not source.is_dir() or source.parent==source:
            raise ValueError('Yedekleme için sürücü kökü yerine bir proje klasörü seçin.')
        args+=['--',source.name]
        result=self.run(args,3600,cwd=str(source.parent)); snapshot=None
        for line in result.splitlines():
            try: obj=json.loads(line)
            except ValueError: continue
            if obj.get('message_type')=='summary': snapshot=obj.get('snapshot_id')
        if not snapshot or not any(s.get('id','').startswith(snapshot) for s in self.snapshots()):
            raise RuntimeError('Yedek komutu bitti ancak snapshot doğrulanamadı.')
        return snapshot
    def restore(self,snapshot,target):
        if not re.fullmatch(r'[a-f0-9]{8,64}',snapshot): raise ValueError('Snapshot kimliği geçersiz.')
        target=Path(target).resolve()
        if target.exists() and (not target.is_dir() or any(target.iterdir())): raise ValueError('Geri yükleme hedefi boş bir klasör olmalıdır.')
        target.mkdir(parents=True,exist_ok=True)
        return self.run(['restore',snapshot,'--target',str(target),'--verify'],3600)


def excluded(name): return any(fnmatch.fnmatch(name.lower(),p.lower()) for p in EXCLUDES)
def is_link(p):
    s=p.lstat(); return p.is_symlink() or bool(getattr(s,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024))
def scan(path):
    path=Path(path)
    if is_link(path): raise ValueError('Kaynak klasör bağlantı/junction olamaz.')
    path=path.resolve(strict=True); size=count=skipped=0
    def fail(e): raise e
    for root,dirs,files in os.walk(path,followlinks=False,onerror=fail):
        for d in dirs[:]:
            if excluded(d): dirs.remove(d); skipped+=1
            elif is_link(Path(root)/d): raise ValueError('Bağlantı/junction içeren proje: önce ayrı bir temiz kaynak klasörü seçin.')
        for f in files:
            if excluded(f): skipped+=1; continue
            p=Path(root)/f
            if is_link(p): raise ValueError('Sembolik bağlantı içeren proje desteklenmiyor.')
            st=p.stat(); size+=st.st_size; count+=1
    return size,count,skipped

def local_test(exe):
    with tempfile.TemporaryDirectory(prefix='spv-test-') as temp:
        root=Path(temp); source=root/'sample'; source.mkdir(); data=b'Smart Project Vault local restore test\n'; (source/'sample.txt').write_bytes(data)
        (source/'.env').write_text('dummy-not-a-secret',encoding='utf8')
        restic=Restic(exe,{'RESTIC_REPOSITORY':str(root/'repo'),'RESTIC_PASSWORD':'local-test-only-12345'})
        restic.init(); sid=restic.backup(source,'local-test'); target=root/'restore'; restic.restore(sid,target)
        restored=target/'sample'/'sample.txt'
        if not restored.is_file() or hashlib.sha256(restored.read_bytes()).digest()!=hashlib.sha256(data).digest() or (target/'sample'/'.env').exists() or {p.name for p in target.iterdir()}!={'sample'}:
            raise RuntimeError('Geri yükleme, göreceli klasör yapısı veya dışlama doğrulanamadı.')
        return 'Yerel yedekleme, snapshot, geri yükleme, SHA-256 ve .env dışlama testi başarılı.'
