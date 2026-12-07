"""Ortak, sürümlendirilmiş SQLite proje veritabanı. Tüm modüller bunu kullanır."""
import json, sqlite3, datetime, uuid, threading
from contextlib import contextmanager
from pathlib import Path
from . import paths

SCHEMA_VERSION = 1
MIGRATIONS = {
1: r"""
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE projects(
  project_id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT, group_name TEXT,
  status TEXT DEFAULT 'planning', importance INTEGER, urgency INTEGER, deadline TEXT, pinned_urgent INTEGER DEFAULT 0,
  description TEXT, goals TEXT, why_started TEXT, manual_progress REAL, manual_progress_note TEXT,
  remaining_hours REAL, agent_quota_state TEXT, inventory_json TEXT, protocol_dir TEXT,
  include_git TEXT DEFAULT 'auto', created TEXT, updated TEXT, last_work TEXT);
CREATE TABLE sources(id INTEGER PRIMARY KEY, project_id TEXT REFERENCES projects, path TEXT NOT NULL, role TEXT,
  label TEXT, kind TEXT DEFAULT 'dir', in_backup INTEGER DEFAULT 1, note TEXT, UNIQUE(project_id, path));
CREATE TABLE relations(id INTEGER PRIMARY KEY, a TEXT, b TEXT, kind TEXT, note TEXT, state TEXT DEFAULT 'suggested', created TEXT);
CREATE TABLE versions(id INTEGER PRIMARY KEY, project_id TEXT, kind TEXT, label TEXT, path TEXT, note TEXT,
  evidence TEXT, confidence TEXT, run_verified INTEGER DEFAULT 0, recorded TEXT, source TEXT);
CREATE TABLE profiles(project_id TEXT, profile TEXT, rules_json TEXT, rules_version INTEGER, origin TEXT, updated TEXT,
  PRIMARY KEY(project_id, profile));
CREATE TABLE plans(id INTEGER PRIMARY KEY, kind TEXT, name TEXT, created TEXT, approved_at TEXT, source TEXT, data_json TEXT);
CREATE TABLE plan_items(plan_id INTEGER, project_id TEXT, option TEXT, est_local INTEGER, est_cloud INTEGER, manifest_hash TEXT,
  review TEXT, PRIMARY KEY(plan_id, project_id));
CREATE TABLE tasks(task_id TEXT PRIMARY KEY, project_id TEXT, title TEXT, weight REAL DEFAULT 1, status TEXT DEFAULT 'planned',
  acceptance TEXT, gate INTEGER DEFAULT 0, phase TEXT, created TEXT, updated TEXT, source TEXT);
CREATE TABLE evidence(id INTEGER PRIMARY KEY, task_id TEXT, project_id TEXT, kind TEXT, result TEXT, version TEXT,
  path TEXT, detail TEXT, source TEXT, agent TEXT, independent INTEGER DEFAULT 0, time TEXT);
CREATE TABLE issues(issue_id TEXT PRIMARY KEY, project_id TEXT, title TEXT, severity TEXT, status TEXT DEFAULT 'open',
  related_tasks TEXT, created TEXT, resolved TEXT, detail TEXT, source TEXT);
CREATE TABLE sessions(session_id TEXT PRIMARY KEY, project_id TEXT, agent TEXT, started TEXT, ended TEXT,
  active_seconds INTEGER, status TEXT DEFAULT 'open', summary TEXT, next_task TEXT);
CREATE TABLE events(id INTEGER PRIMARY KEY, project_id TEXT, time TEXT, type TEXT, agent TEXT, session_id TEXT,
  task_id TEXT, payload_json TEXT, dedupe_key TEXT UNIQUE, source TEXT);
CREATE TABLE backups(id INTEGER PRIMARY KEY, project_id TEXT, profile TEXT, snapshot_id TEXT, source_path TEXT, time TEXT,
  files INTEGER, bytes INTEGER, added_bytes INTEGER, manifest_hash TEXT, verified INTEGER, repo_scope TEXT, detail TEXT);
CREATE TABLE capacity(id INTEGER PRIMARY KEY, time TEXT, bucket_bytes INTEGER, objects INTEGER, other_bytes INTEGER,
  other_source TEXT, repo_scope TEXT);
CREATE TABLE progress_history(id INTEGER PRIMARY KEY, project_id TEXT, time TEXT, dev REAL, verified REAL, readiness REAL,
  total_weight REAL, reason TEXT);
CREATE TABLE notifications(id INTEGER PRIMARY KEY, time TEXT, level TEXT, project_id TEXT, text TEXT, seen INTEGER DEFAULT 0);
CREATE TABLE history(id INTEGER PRIMARY KEY, time TEXT, name TEXT, result TEXT, detail TEXT, origin TEXT);
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE baseline(key TEXT PRIMARY KEY, value TEXT, measured TEXT);
CREATE INDEX ix_ev_p ON events(project_id, time);
CREATE INDEX ix_task_p ON tasks(project_id);
"""}

_lock = threading.RLock()


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def new_id(prefix):
    return f'{prefix}-{uuid.uuid4().hex[:12]}'


class DB:
    @classmethod
    def readonly(cls, path=None):
        obj = cls.__new__(cls)
        obj.path = Path(path or paths.DB_PATH).resolve(strict=True)
        obj.con = sqlite3.connect(obj.path.as_uri() + '?mode=ro', uri=True, timeout=30, check_same_thread=False)
        obj.con.row_factory = sqlite3.Row
        return obj

    def __init__(self, path=None):
        self.path = Path(path or paths.DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(self.path), timeout=30, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.execute('PRAGMA journal_mode=WAL')
        self.con.execute('PRAGMA foreign_keys=OFF')
        self.migrate()

    # --- şema
    def version(self):
        try:
            r = self.con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            return int(r[0]) if r else 0
        except sqlite3.OperationalError:
            return 0

    def migrate(self):
        with _lock:
            v = self.version()
            for n in sorted(k for k in MIGRATIONS if k > v):
                with self.con:
                    self.con.executescript(MIGRATIONS[n])
                    self.con.execute("INSERT OR REPLACE INTO meta VALUES('schema_version',?)", (str(n),))

    # --- yardımcılar
    def q(self, sql, args=()):
        with _lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def x(self, sql, args=()):
        with _lock, self.con:
            return self.con.execute(sql, args)

    def many(self, sql, rows):
        with _lock, self.con:
            self.con.executemany(sql, rows)

    @contextmanager
    def write_transaction(self):
        with _lock, self.con:
            self.con.execute('BEGIN IMMEDIATE')
            yield self.con

    def setting(self, key, default=None):
        r = self.one('SELECT value FROM settings WHERE key=?', (key,))
        return json.loads(r['value']) if r else default

    def set_setting(self, key, value):
        self.x('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, json.dumps(value, ensure_ascii=False)))

    def record(self, name, result, detail='', origin='v14'):
        self.x('INSERT INTO history(time,name,result,detail,origin) VALUES(?,?,?,?,?)', (now(), name, result, str(detail), origin))

    def notify(self, text, level='info', project_id=None):
        self.x('INSERT INTO notifications(time,level,project_id,text) VALUES(?,?,?,?)', (now(), level, project_id, text))

    def project(self, project_id):
        return self.one('SELECT * FROM projects WHERE project_id=?', (project_id,))

    def projects(self):
        return self.q('SELECT * FROM projects ORDER BY name COLLATE NOCASE')

    def sources(self, project_id):
        return self.q('SELECT * FROM sources WHERE project_id=? ORDER BY id', (project_id,))

    def close(self):
        self.con.close()
