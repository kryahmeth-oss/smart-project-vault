"""Kapasite ve kota yönetimi.

Ayrı tutulan değerler: yerel kaynak, seçili profil, benzersiz içerik, tahmini bulut, gerçek kova kullanımı, son yedeğin
eklediği gerçek depolama (restic data_added_packed), diğer kovalar, hesap toplamı, tahmini kalan.
- Yerel tekrar bulut tasarrufu olarak gösterilmez (Restic zaten bir kez saklar).
- Sıkıştırma oranları yalnız TAHMİN için; güvenli üst tahmin sıkıştırma varsaymaz (ham boyut × 1,15 + 64 MB).
- Ölçüm belirsizse veya üst tahmin kullanıcının koruma sınırını aşarsa yükleme başlatılmaz.
- R2 ücretlendirmesi GB-ay ortalamasıdır; anlık kova boyutu ile aynı değildir. İşlem (Class A/B) ücretleri ayrıdır.
"""
import json, math, os
from . import paths
from .db import now

GB = 1_000_000_000
DEFAULT_LIMITS = {'warn_gb': 8.0, 'limit_gb': 9.0, 'free_gb': 10.0}
WARN, LIMIT, FREE = 8 * GB, 9 * GB, 10 * GB


def limits_file():
    return paths.STATE / 'limits.json'


def _check_limits(values):
    w, l, f = (float(values[k]) for k in ('warn_gb', 'limit_gb', 'free_gb'))
    if not all(math.isfinite(x) and 0 < x <= 1_000_000 for x in (w, l, f)) or w > l:
        raise ValueError('Sınırlar sıfırdan büyük olmalı ve uyarı sınırı koruma sınırını aşmamalı.')
    return w, l, f


def load_limits():
    """Kullanıcı sınırları; dosya yoksa varsayılan. Bozuk dosyada güvenli taraf: yükleme engellenir."""
    global WARN, LIMIT, FREE
    try:
        values = json.loads(limits_file().read_text(encoding='utf-8')) if limits_file().exists() else DEFAULT_LIMITS
        w, l, f = _check_limits(values)
    except (OSError, ValueError, KeyError, TypeError):
        w, l, f = 0, 0, DEFAULT_LIMITS['free_gb']
    WARN, LIMIT, FREE = int(w * GB), int(l * GB), int(f * GB)


def save_limits(warn_gb, limit_gb, free_gb):
    values = dict(zip(('warn_gb', 'limit_gb', 'free_gb'), _check_limits({'warn_gb': warn_gb, 'limit_gb': limit_gb, 'free_gb': free_gb})))
    paths.ensure()
    temp = limits_file().with_suffix('.tmp')
    temp.write_text(json.dumps(values), encoding='utf-8')
    os.replace(temp, limits_file())
    load_limits()


def gb(value):
    return f'{value / GB:g} GB'


load_limits()
TEXT = {'.py', '.js', '.json', '.md', '.txt', '.csv', '.html', '.css', '.xml', '.svg', '.ps1', '.bat', '.cmd', '.yml', '.yaml', '.toml', '.ini', '.ndjson', '.sql', '.ts', '.tsx', '.jsx', '.mjs', '.cjs'}
COMPRESSED = {'.mp4', '.mov', '.avi', '.mkv', '.webm', '.mp3', '.m4a', '.aac', '.jpg', '.jpeg', '.webp', '.gif', '.avif', '.heic', '.woff2', '.zip', '.rar', '.7z', '.gz', '.tgz'}


def factor(ext):
    if ext in COMPRESSED:
        return 0.99
    if ext in ('.png', '.docx', '.xlsx', '.pptx', '.kdbx', '.dmarka'):
        return 0.97
    if ext == '.pdf':
        return 0.9
    if ext in ('.exe', '.dll', '.msi', '.node', '.pyd', '.asar', '.bin', '.pak', '.dat'):
        return 0.55
    if ext in ('.db', '.sqlite', '.sqlite3'):
        return 0.4
    if ext in TEXT:
        return 0.3
    return 0.7


def estimate_rows(rows):
    """Manifest satırları → (seçili bayt, tahmini bulut, güvenli üst tahmin)."""
    sel = [r for r in rows if r['included']]
    local = sum(r['size'] for r in sel)
    est = sum(int(r['size'] * factor(('.' + r['rel'].rsplit('.', 1)[-1].lower()) if '.' in r['rel'] else '')) + 256 for r in sel)
    upper = (local * 115 + 99) // 100 + 64_000_000 if sel else 0
    return {'files': len(sel), 'local': local, 'cloud_est': est, 'upper': upper}


def account(db):
    """Hesap durumunu derler. other_buckets: [{name, bytes, source: 'ölçüldü'|'kullanıcı'|'analiz tahmini'}]."""
    last = db.one('SELECT * FROM capacity WHERE bucket_bytes IS NOT NULL ORDER BY time DESC LIMIT 1')
    others = db.setting('other_buckets', None) or []
    same = [o for o in others if o.get('same_account') is not False]
    unknown = [o for o in same if not isinstance(o.get('bytes'), (int, float)) or isinstance(o['bytes'], bool) or (isinstance(o['bytes'], float) and not math.isfinite(o['bytes'])) or o['bytes'] < 0]
    other_bytes = sum(o['bytes'] for o in same if o not in unknown)
    unverified = [o for o in same if o.get('same_account') is None or 'tahmin' in o.get('source', '')]
    last_b = db.one('SELECT * FROM backups WHERE added_bytes IS NOT NULL ORDER BY time DESC LIMIT 1')
    bucket = last['bucket_bytes'] if last else None
    total = (bucket or 0) + other_bytes
    return {'bucket': bucket, 'bucket_objects': last['objects'] if last else None, 'bucket_measured': last['time'] if last else None,
            'others': others, 'other_bytes': other_bytes, 'unknown_buckets': [o['name'] for o in unknown], 'others_unverified': bool(unverified), 'account_total': total if bucket is not None and not unknown else None,
            'remaining_to_limit': (LIMIT - total) if bucket is not None and not unknown else None, 'last_backup_added': last_b['added_bytes'] if last_b else None,
            'last_backup_time': last_b['time'] if last_b else None, 'warn': WARN, 'limit': LIMIT, 'free': FREE}


def preflight(acc, upper_add):
    """Yükleme öncesi karar: ('ok'|'warn'|'block', gerekçe)."""
    if not isinstance(upper_add, int) or isinstance(upper_add, bool) or upper_add < 0:
        return 'block', 'Geçersiz üst kapasite tahmini.'
    if acc['bucket'] is None:
        return 'block', 'R2 kova kullanımı henüz ölçülmedi — ölçüm belirsizken yükleme başlatılmaz.'
    if acc.get('unknown_buckets') or acc.get('account_total') is None:
        return 'block', 'Diğer kova boyutu bilinmiyor — önce ölçün veya doğrulanmış boyut girin.'
    if acc['others_unverified']:
        note = ' (diğer kova değerleri doğrulanmamış; güvenli tarafta hesaba katıldı)'
    else:
        note = ''
    projected = acc['account_total'] + upper_add
    if projected >= LIMIT:
        return 'block', f'Güvenli üst tahmin hesap toplamını {projected / GB:.2f} GB yapar ≥ {gb(LIMIT)} koruma sınırı — yükleme başlatılmadı{note}.'
    if projected >= WARN:
        return 'warn', f'Güvenli üst tahmin {projected / GB:.2f} GB ≥ {gb(WARN)} uyarı seviyesi{note}.'
    return 'ok', f'Güvenli üst tahmin {projected / GB:.2f} GB — sınırların altında{note}.'


def measure_other_buckets(creds, own_bucket):
    """Aynı hesaptaki diğer kovaları salt okunur ölçmeyi dener. Kova kapsamlı anahtarla genelde YETKİSİZDİR → None."""
    try:
        import boto3
        from botocore.config import Config
        c = boto3.client('s3', endpoint_url=creds.endpoint, region_name='auto', aws_access_key_id=creds.access, aws_secret_access_key=creds.secret,
                         config=Config(connect_timeout=10, read_timeout=30, retries={'max_attempts': 2}))
        names = [b['Name'] for b in c.list_buckets().get('Buckets', [])]
    except Exception as e:  # noqa: BLE001
        return None, f'Hesap düzeyi liste yetkisi yok ({type(e).__name__}); diğer kovaları elle girin.'
    out = []
    for n in names:
        if n == own_bucket:
            continue
        tot = 0
        try:
            for page in c.get_paginator('list_objects_v2').paginate(Bucket=n):
                tot += sum(o['Size'] for o in page.get('Contents', []))
            out.append({'name': n, 'bytes': tot, 'source': 'ölçüldü ' + now(), 'same_account': True})
        except Exception as e:  # noqa: BLE001
            out.append({'name': n, 'bytes': None, 'source': f'ölçülemedi ({type(e).__name__})', 'same_account': True})
    return out, 'ok'


def nice_scale(v):
    """Yakın görünüm grafiği için otomatik birim/ölçek (KB/MB/GB)."""
    v = max(v or 0, 1)
    for unit, div in (('GB', GB), ('MB', 1_000_000), ('KB', 1_000)):
        if v >= div:
            return unit, div
    return 'B', 1
