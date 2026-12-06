"""Project workspace + SQLite state: inputs (with hashes), stages, artifacts, errors.

Resume rule: a stage is skipped when its recorded input fingerprint equals the current one
and its outputs still exist. Originals are referenced by path and never modified/deleted.
"""
from __future__ import annotations
import hashlib, json, sqlite3, time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS inputs(id INTEGER PRIMARY KEY, path TEXT UNIQUE, kind TEXT, role TEXT,
    sha TEXT, size INTEGER, added REAL);
CREATE TABLE IF NOT EXISTS stages(name TEXT PRIMARY KEY, status TEXT, fingerprint TEXT,
    started REAL, finished REAL, outputs TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS artifacts(path TEXT PRIMARY KEY, kind TEXT, stage TEXT, sha TEXT, created REAL);
CREATE TABLE IF NOT EXISTS errors(id INTEGER PRIMARY KEY, stage TEXT, message TEXT, at REAL);
"""

SUBDIRS = ["inputs", "media", "frames/thumbs", "frames/keyframes", "frames/sheets", "deck",
           "ocr", "transcript", "chunks", "analysis/chunks", "outputs"]


def file_fingerprint(path: Path, block=8 * 1024 * 1024) -> str:
    """Fast content hash: size + first/last 8 MB (videos can be many GB)."""
    path = Path(path)
    h = hashlib.sha256()
    size = path.stat().st_size
    h.update(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(block))
        if size > 2 * block:
            f.seek(-block, 2)
            h.update(f.read(block))
    return h.hexdigest()[:20]


def text_fingerprint(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:20]


class Project:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.db_path = self.root / "project.db"
        if not self.db_path.exists():
            raise FileNotFoundError(f"No project at {self.root} (run `vu.py init` first)")
        self.db = sqlite3.connect(self.db_path)
        self.db.row_factory = sqlite3.Row

    # ---------- creation ----------
    @classmethod
    def create(cls, root: Path, settings: dict) -> "Project":
        root = Path(root).resolve()
        root.mkdir(parents=True, exist_ok=True)
        for d in SUBDIRS:
            (root / d).mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(root / "project.db")
        db.executescript(SCHEMA)
        db.commit(); db.close()
        p = cls(root)
        for k, v in settings.items():
            p.set_meta(k, v)
        p.set_meta("created", time.strftime("%Y-%m-%d %H:%M:%S"))
        return p

    # ---------- paths ----------
    def path(self, *parts) -> Path:
        return self.root.joinpath(*parts)

    def read_json(self, *parts, default=None):
        p = self.path(*parts)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    def write_json(self, rel: str, data, stage: str | None = None):
        p = self.path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.add_artifact(rel, "json", stage)
        return p

    # ---------- meta ----------
    def set_meta(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, json.dumps(value)))
        self.db.commit()

    def meta(self, key, default=None):
        r = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default

    def all_meta(self) -> dict:
        return {r[0]: json.loads(r[1]) for r in self.db.execute("SELECT key,value FROM meta")}

    # ---------- inputs ----------
    def add_input(self, path: str, kind: str, role: str = "primary"):
        sha, size = None, None
        pp = Path(path)
        if pp.exists():
            sha, size = file_fingerprint(pp), pp.stat().st_size
        self.db.execute("INSERT OR REPLACE INTO inputs(path,kind,role,sha,size,added) VALUES(?,?,?,?,?,?)",
                        (str(path), kind, role, sha, size, time.time()))
        self.db.commit()

    def inputs(self, kind: str | None = None) -> list[dict]:
        q, a = "SELECT * FROM inputs", ()
        if kind:
            q, a = q + " WHERE kind=?", (kind,)
        return [dict(r) for r in self.db.execute(q + " ORDER BY id", a)]

    def refresh_input_hashes(self) -> list[str]:
        """Re-hash inputs; returns paths whose content changed since registration."""
        changed = []
        for i in self.inputs():
            p = Path(i["path"])
            if p.exists():
                sha = file_fingerprint(p)
                if sha != i["sha"]:
                    changed.append(i["path"])
                    self.db.execute("UPDATE inputs SET sha=?, size=? WHERE id=?", (sha, p.stat().st_size, i["id"]))
        self.db.commit()
        return changed

    # ---------- stages ----------
    def stage(self, name) -> dict | None:
        r = self.db.execute("SELECT * FROM stages WHERE name=?", (name,)).fetchone()
        return dict(r) if r else None

    def stages(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM stages ORDER BY started")]

    def is_fresh(self, name, fingerprint) -> bool:
        s = self.stage(name)
        if not s or s["status"] != "done" or s["fingerprint"] != fingerprint:
            return False
        outs = json.loads(s["outputs"] or "[]")
        return all(self.path(o).exists() for o in outs)

    def start(self, name, fingerprint):
        self.db.execute("INSERT OR REPLACE INTO stages(name,status,fingerprint,started) VALUES(?,?,?,?)",
                        (name, "running", fingerprint, time.time()))
        self.db.commit()

    def finish(self, name, outputs: list[str], note: str = "", status="done"):
        self.db.execute("UPDATE stages SET status=?, finished=?, outputs=?, note=? WHERE name=?",
                        (status, time.time(), json.dumps(outputs), note, name))
        self.db.commit()

    def fail(self, name, message):
        self.db.execute("UPDATE stages SET status='failed', finished=?, note=? WHERE name=?",
                        (time.time(), message[:2000], name))
        self.db.execute("INSERT INTO errors(stage,message,at) VALUES(?,?,?)", (name, message[:4000], time.time()))
        self.db.commit()

    def errors(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM errors ORDER BY id")]

    # ---------- artifacts ----------
    def add_artifact(self, rel, kind, stage=None):
        self.db.execute("INSERT OR REPLACE INTO artifacts VALUES(?,?,?,?,?)",
                        (str(rel), kind, stage, None, time.time()))
        self.db.commit()

    def artifacts(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM artifacts ORDER BY created")]
