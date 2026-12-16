"""Local SQLite persistence for cases, reviewable runs and released semantic assets."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path


class ClaimStore:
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
CREATE TABLE IF NOT EXISTS cases (
 case_id TEXT PRIMARY KEY, patient_name TEXT NOT NULL, policy_id TEXT NOT NULL,
 admission_date TEXT NOT NULL, diagnosis TEXT NOT NULL, input_json TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
 run_id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(case_id),
 release_id TEXT NOT NULL, status TEXT NOT NULL, payable_amount TEXT NOT NULL,
 elapsed_ms REAL NOT NULL, created_at TEXT NOT NULL, dossier_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
 review_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
 decision TEXT NOT NULL, reviewer TEXT NOT NULL, comment TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS baseline_reviews (
 baseline_id TEXT PRIMARY KEY, document_id TEXT NOT NULL, rule_type TEXT NOT NULL,
 expected_value TEXT NOT NULL, reviewer TEXT NOT NULL, review_date TEXT NOT NULL,
 notes TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS case_status (
 case_id TEXT PRIMARY KEY REFERENCES cases(case_id),
 stage TEXT NOT NULL, assigned_to TEXT NOT NULL DEFAULT '',
 updated_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS status_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL REFERENCES cases(case_id),
 from_stage TEXT NOT NULL, to_stage TEXT NOT NULL, actor TEXT NOT NULL,
 created_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit_log (
 id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, role TEXT NOT NULL,
 action TEXT NOT NULL, target TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL
);
""")

    def get_baseline_reviews(self):
        with self.connect() as db:
            return {row["baseline_id"]: dict(row) for row in db.execute("SELECT * FROM baseline_reviews")}

    def save_baseline_review(self, baseline_id, document_id, rule_type, expected_value, reviewer, review_date, notes, timestamp):
        with self._lock, self.connect() as db:
            db.execute("""INSERT INTO baseline_reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(baseline_id) DO UPDATE SET expected_value=excluded.expected_value, reviewer=excluded.reviewer,
review_date=excluded.review_date, notes=excluded.notes, updated_at=excluded.updated_at""", (
                baseline_id, document_id, rule_type, expected_value, reviewer, review_date, notes, timestamp,
            ))

    # --- Claim lifecycle state machine and audit log ---
    def init_case_status(self, case_id, timestamp):
        with self._lock, self.connect() as db:
            db.execute("INSERT OR IGNORE INTO case_status VALUES (?, 'reported', '', ?, '报案登记')",
                       (case_id, timestamp))
            db.execute("INSERT INTO status_events VALUES (NULL,?, '', 'reported', '系统', ?, '报案登记')",
                       (case_id, timestamp))

    def transition_case(self, case_id, to_stage, actor, timestamp, note=""):
        with self._lock, self.connect() as db:
            row = db.execute("SELECT stage FROM case_status WHERE case_id=?", (case_id,)).fetchone()
            if not row:
                raise KeyError(case_id)
            from_stage = row["stage"]
            if from_stage == to_stage:
                return from_stage
            db.execute("UPDATE case_status SET stage=?, assigned_to=?, updated_at=?, note=? WHERE case_id=?",
                       (to_stage, actor, timestamp, note, case_id))
            db.execute("INSERT INTO status_events VALUES (NULL,?,?,?,?,?,?)",
                       (case_id, from_stage, to_stage, actor, timestamp, note))
            return to_stage

    def case_status(self, case_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM case_status WHERE case_id=?", (case_id,)).fetchone()
            return dict(row) if row else None

    def status_events(self, case_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM status_events WHERE case_id=? ORDER BY id", (case_id,))]

    def audit(self, actor, role, action, target, detail, timestamp):
        with self._lock, self.connect() as db:
            db.execute("INSERT INTO audit_log VALUES (NULL,?,?,?,?,?,?)",
                       (actor, role, action, target, detail, timestamp))

    def audit_list(self, action="", limit=200):
        sql = "SELECT * FROM audit_log"
        params = []
        if action:
            sql += " WHERE action=?"
            params.append(action)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, params)]

    def save_case(self, case, timestamp):
        with self._lock, self.connect() as db:
            db.execute("""INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(case_id) DO UPDATE SET patient_name=excluded.patient_name, policy_id=excluded.policy_id,
admission_date=excluded.admission_date, diagnosis=excluded.diagnosis, input_json=excluded.input_json,
updated_at=excluded.updated_at""", (
                case.case_id, case.patient.display_name, case.policy.policy_id,
                case.hospitalization.admission_date.isoformat(), case.hospitalization.primary_diagnosis_text,
                case.model_dump_json(), timestamp, timestamp,
            ))

    def save_run(self, run_id, case_id, release_id, result, elapsed_ms, timestamp, dossier):
        with self._lock, self.connect() as db:
            db.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                run_id, case_id, release_id, result.status, str(result.payable_amount),
                elapsed_ms, timestamp, json.dumps(dossier, ensure_ascii=False),
            ))

    def get_case(self, case_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
            if not row:
                return None
            runs = [self._run(r) for r in db.execute("SELECT * FROM runs WHERE case_id=? ORDER BY created_at DESC", (case_id,))]
            return {**dict(row), "runs": runs}

    def list_cases(self, query="", status=""):
        sql = """SELECT c.*, r.run_id, r.release_id, r.status, r.payable_amount, r.created_at AS run_created_at
FROM cases c JOIN runs r ON c.case_id=r.case_id
WHERE r.run_id=(SELECT run_id FROM runs WHERE case_id=c.case_id ORDER BY created_at DESC LIMIT 1)"""
        params = []
        if query:
            sql += " AND (c.case_id LIKE ? OR c.patient_name LIKE ? OR c.policy_id LIKE ? OR c.diagnosis LIKE ?)"
            params.extend([f"%{query}%"] * 4)
        if status:
            sql += " AND r.status=?"
            params.append(status)
        sql += " ORDER BY c.updated_at DESC LIMIT 200"
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql, params)]

    def get_run(self, run_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            return self._run(row) if row else None

    def _run(self, row):
        result = dict(row)
        result["dossier"] = json.loads(result.pop("dossier_json"))
        return result

    def add_review(self, review_id, run_id, decision, reviewer, comment, timestamp):
        with self._lock, self.connect() as db:
            if not db.execute("SELECT 1 FROM runs WHERE run_id=?", (run_id,)).fetchone():
                raise KeyError(run_id)
            db.execute("INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?)", (
                review_id, run_id, decision, reviewer, comment, timestamp,
            ))

    def audit_queue(self, decision="pending"):
        with self.connect() as db:
            rows = db.execute("""SELECT c.case_id,c.patient_name,c.diagnosis,r.run_id,r.status,r.payable_amount,r.created_at,
 (SELECT decision FROM reviews WHERE run_id=r.run_id ORDER BY created_at DESC LIMIT 1) AS review_decision,
 (SELECT reviewer FROM reviews WHERE run_id=r.run_id ORDER BY created_at DESC LIMIT 1) AS reviewer,
 (SELECT created_at FROM reviews WHERE run_id=r.run_id ORDER BY created_at DESC LIMIT 1) AS reviewed_at
 FROM runs r JOIN cases c ON c.case_id=r.case_id
 WHERE r.run_id=(SELECT run_id FROM runs WHERE case_id=c.case_id ORDER BY created_at DESC LIMIT 1)
 ORDER BY r.created_at DESC""").fetchall()
            items = []
            for row in rows:
                item = dict(row)
                dossier = json.loads(db.execute("SELECT dossier_json FROM runs WHERE run_id=?", (item["run_id"],)).fetchone()["dossier_json"])
                item["review_reasons"] = dossier["result"]["review_reasons"]
                item["audit_required"] = dossier["human_review_required"]
                item["audit_status"] = item["review_decision"] or ("pending" if item["audit_required"] else "not_required")
                if decision == "pending" and item["audit_status"] != "pending":
                    continue
                if decision not in {"", "pending", "all"} and item["audit_status"] != decision:
                    continue
                items.append(item)
            return items

    def review_history(self, run_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM reviews WHERE run_id=? ORDER BY created_at DESC", (run_id,))]

    def metrics(self):
        with self.connect() as db:
            statuses = [dict(r) for r in db.execute("SELECT status, COUNT(*) AS count FROM runs GROUP BY status")]
            totals = db.execute("SELECT COUNT(*) AS runs, COUNT(DISTINCT case_id) AS cases, COALESCE(AVG(elapsed_ms), 0) AS avg_ms FROM runs").fetchone()
            reviews = db.execute("SELECT COUNT(*) AS count FROM reviews").fetchone()["count"]
            return {**dict(totals), "avg_elapsed_ms": round(totals["avg_ms"], 2),
                    "human_reviews": reviews, "status_counts": statuses,
                    "model_runs": 0, "note": "当前Web核验只使用确定性规则；模型运行数为0，不代表抽取评测已完成。"}

    def dashboard(self):
        queue = self.audit_queue("all")
        with self.connect() as db:
            recent = [dict(r) for r in db.execute("""SELECT r.run_id,r.case_id,r.status,r.payable_amount,r.created_at,c.patient_name
 FROM runs r JOIN cases c ON c.case_id=r.case_id ORDER BY r.created_at DESC LIMIT 8""")]
            history = [dict(r) for r in db.execute("SELECT * FROM reviews ORDER BY created_at DESC LIMIT 8")]
        status_counts = {}
        for item in queue:
            status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1
        return {"cases": len(queue), "pending_audits": sum(i["audit_status"] == "pending" for i in queue),
                "approved_audits": sum(i["audit_status"] == "approved" for i in queue),
                "returned_audits": sum(i["audit_status"] == "returned" for i in queue),
                "rejected_audits": sum(i["audit_status"] == "rejected" for i in queue),
                "not_required": sum(i["audit_status"] == "not_required" for i in queue),
                "status_counts": [{"status": k, "count": v} for k, v in status_counts.items()],
                "recent_runs": recent, "recent_reviews": history}
        with self.connect() as db:
            statuses = [dict(r) for r in db.execute("SELECT status, COUNT(*) AS count FROM runs GROUP BY status")]
            totals = db.execute("SELECT COUNT(*) AS runs, COUNT(DISTINCT case_id) AS cases, COALESCE(AVG(elapsed_ms), 0) AS avg_ms FROM runs").fetchone()
            reviews = db.execute("SELECT COUNT(*) AS count FROM reviews").fetchone()["count"]
            return {**dict(totals), "avg_elapsed_ms": round(totals["avg_ms"], 2),
                    "human_reviews": reviews, "status_counts": statuses,
                    "model_runs": 0, "note": "当前Web核验只使用确定性规则；模型运行数为0，不代表抽取评测已完成。"}
