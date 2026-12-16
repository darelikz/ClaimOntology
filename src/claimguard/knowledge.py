"""Versioned local knowledge base: products, rules, medical and case libraries.

Aligned with docs/antigravity/claimguard待开发功能.md section 二: administrator and
risk-role users maintain entries; every role may query. This is local demo data
with SHA-256 versioning — not a production knowledge platform.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


CATEGORIES = {
    "product": {"label": "产品知识库", "desc": "保险条款、产品方案", "maintainers": {"administrator", "risk"}},
    "rule": {"label": "规则知识库", "desc": "核赔规则、审核要点", "maintainers": {"administrator", "risk"}},
    "medical": {"label": "医疗知识库", "desc": "ICD编码、药品目录", "maintainers": {"administrator", "risk"}},
    "case": {"label": "案例知识库", "desc": "历史案件可查询", "maintainers": {"administrator", "risk"}},
}


def _now():
    return datetime.now(timezone.utc).isoformat()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class KnowledgeStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._initialize()

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self):
        with self.connect() as db:
            db.executescript("""
CREATE TABLE IF NOT EXISTS knowledge_entries (
 id TEXT PRIMARY KEY, category TEXT NOT NULL, title TEXT NOT NULL,
 content TEXT NOT NULL, tags TEXT NOT NULL DEFAULT '[]',
 version INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL DEFAULT 'draft',
 author TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 content_sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge_versions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, entry_id TEXT NOT NULL,
 version INTEGER NOT NULL, content TEXT NOT NULL, author TEXT NOT NULL,
 created_at TEXT NOT NULL, content_sha256 TEXT NOT NULL
);
""")

    def seed_if_empty(self):
        with self._lock, self.connect() as db:
            if db.execute("SELECT COUNT(*) AS c FROM knowledge_entries").fetchone()["c"]:
                return
            now = _now()
            seeds = [
                ("product", "商业健康险合成演示条款", "本条款仅用于ClaimGuard合成演示，不构成真实保险产品条款。等待期、免赔额、赔付比例以服务端认证规则包为准。", ["合成演示", "条款"], "管理员"),
                ("rule", "账单总额一致性门禁", "申报合计必须与明细合计一致；不一致时案件进入待人工复核，不得自动出具金额。", ["核赔", "门禁"], "管理员"),
                ("medical", "ICD-10 J18.9 不明病原体肺炎", "合成演示诊断编码；真实药品目录与诊疗规范需另行人工维护。", ["ICD-10"], "管理员"),
                ("case", "合成演示案件模板", "历史合成案件可查询，用于理算与审计对照，不含真实客户信息。", ["合成演示", "案例"], "管理员"),
            ]
            for category, title, content, tags, author in seeds:
                self._insert(db, category, title, content, tags, author, now, status="published")

    def _insert(self, db, category, title, content, tags, author, timestamp, status="draft", version=1):
        entry_id = "KB_" + hashlib.sha256(f"{category}|{title}|{timestamp}".encode()).hexdigest()[:12].upper()
        tags_json = json.dumps(tags, ensure_ascii=False)
        digest = sha256_text(content)
        db.execute("INSERT INTO knowledge_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (entry_id, category, title, content, tags_json, version, status, author,
                    timestamp, timestamp, digest))
        db.execute("INSERT INTO knowledge_versions VALUES (NULL,?,?,?,?,?,?)",
                   (entry_id, version, content, author, timestamp, digest))
        return entry_id

    def add(self, category, title, content, tags, author, timestamp):
        if category not in CATEGORIES:
            raise ValueError(f"未知知识类别：{category}")
        with self._lock, self.connect() as db:
            return self._insert(db, category, title, content, tags, author, timestamp, status="draft")

    def add_many(self, category, items, author, timestamp):
        """Batch-insert entries [(title, content, tags)] in one transaction."""
        if category not in CATEGORIES:
            raise ValueError(f"未知知识类别：{category}")
        with self._lock, self.connect() as db:
            for title, content, tags in items:
                self._insert(db, category, title, content, tags, author, timestamp, status="draft")

    def update(self, entry_id, content, author, timestamp):
        with self._lock, self.connect() as db:
            row = db.execute("SELECT * FROM knowledge_entries WHERE id=?", (entry_id,)).fetchone()
            if not row:
                raise KeyError(entry_id)
            new_version = row["version"] + 1
            digest = sha256_text(content)
            db.execute("UPDATE knowledge_entries SET content=?, version=?, updated_at=?, content_sha256=? WHERE id=?",
                       (content, new_version, timestamp, digest, entry_id))
            db.execute("INSERT INTO knowledge_versions VALUES (NULL,?,?,?,?,?,?)",
                       (entry_id, new_version, content, author, timestamp, digest))
            return new_version

    def set_status(self, entry_id, status, author, timestamp):
        if status not in {"draft", "published", "archived"}:
            raise ValueError(f"未知状态：{status}")
        with self._lock, self.connect() as db:
            row = db.execute("SELECT 1 FROM knowledge_entries WHERE id=?", (entry_id,)).fetchone()
            if not row:
                raise KeyError(entry_id)
            db.execute("UPDATE knowledge_entries SET status=?, updated_at=? WHERE id=?",
                       (status, timestamp, entry_id))

    def list(self, category="", query="", status="", limit=100):
        sql = "SELECT * FROM knowledge_entries WHERE 1=1"
        params = []
        if category:
            sql += " AND category=?"
            params.append(category)
        if status:
            sql += " AND status=?"
            params.append(status)
        if query:
            sql += " AND (title LIKE ? OR content LIKE ? OR tags LIKE ?)"
            params.extend([f"%{query}%"] * 3)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, params)]

    def get(self, entry_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM knowledge_entries WHERE id=?", (entry_id,)).fetchone()
            if not row:
                return None
            item = dict(row)
            item["tags"] = json.loads(item["tags"])
            versions = [dict(v) for v in db.execute(
                "SELECT * FROM knowledge_versions WHERE entry_id=? ORDER BY version DESC", (entry_id,))]
            item["versions"] = versions
            return item
