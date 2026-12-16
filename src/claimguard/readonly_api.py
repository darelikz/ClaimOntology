"""Read-only HTTP facade for external demos.

Only GET endpoints, no write routes and no role headers. It exposes the
already-persisted demo state: rules, certified releases, knowledge entries,
claims/runs and the two evaluation summaries. Uses the same data directory
as the workbench (CLAIMGUARD_DATA or build/web).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException

from .certified_release import list_certified_releases, load_certified_release
from .knowledge import CATEGORIES, KnowledgeStore
from .semantic import RELEASE, rulespecs
from .store import ClaimStore

ROOT = Path(__file__).resolve().parents[2]


def _strip_internal(manifest: dict) -> dict:
    return {k: v for k, v in manifest.items() if not k.startswith("_")}


def _evaluation_summary(*paths: Path) -> dict | None:
    for path in paths:
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if k not in {"records", "by_error_type"}}
    return None


def create_readonly_app(data_dir=None):
    data = Path(data_dir or os.getenv("CLAIMGUARD_DATA", ROOT / "build" / "web"))
    data.mkdir(parents=True, exist_ok=True)
    store = ClaimStore(data / "claimguard.sqlite3")
    knowledge = KnowledgeStore(data / "knowledge.sqlite3")
    knowledge.seed_if_empty()

    app = FastAPI(
        title="ClaimGuard 只读接口",
        version="0.1.0",
        description="只读演示面：无写接口、无需角色头；数据来自本地持久化目录。",
    )

    @app.get("/api/health")
    def health():
        return {"status": "ok", "mode": "readonly", "release": RELEASE}

    @app.get("/api/release")
    def release():
        specs = rulespecs()
        return {
            "release_id": RELEASE,
            "scope": "self_authored_synthetic_demo_not_real_insurance_terms",
            "rules": [s.model_dump(mode="json") for s in specs],
        }

    @app.get("/api/rules")
    def rules(rule_type: str = "", contract_version: str = ""):
        items = [s.model_dump(mode="json") for s in rulespecs()
                 if (not rule_type or s.rule_type == rule_type)
                 and (not contract_version or s.contract_version == contract_version)]
        return {"release": RELEASE, "items": items}

    @app.get("/api/certified-releases")
    def certified_releases():
        items = []
        for release_id, manifest_path in list_certified_releases():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            items.append({
                "release_id": manifest.get("release_id", release_id),
                "created_at": manifest.get("created_at"),
                "scope": manifest.get("scope"),
                "rule_count": len(manifest.get("rules", [])),
                "documents": manifest.get("documents", []),
            })
        return {"items": items}

    @app.get("/api/certified-releases/{release_id}")
    def certified_release_detail(release_id: str):
        try:
            manifest = load_certified_release(release_id)
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from error
        return _strip_internal(manifest)

    @app.get("/api/knowledge/categories")
    def knowledge_categories():
        return {"categories": {k: {"label": v["label"], "desc": v["desc"]} for k, v in CATEGORIES.items()}}

    @app.get("/api/knowledge")
    def knowledge_list(category: str = "", query: str = "", limit: int = 50):
        items = knowledge.list(category, query.strip(), "", min(limit, 5000))
        return {"items": items}

    @app.get("/api/claims")
    def claims(q: str = "", status: str = ""):
        return {"items": store.list_cases(q.strip(), status)}

    @app.get("/api/claims/{case_id}")
    def claim(case_id: str):
        value = store.get_case(case_id)
        if not value:
            raise HTTPException(404, "案件不存在")
        return value

    @app.get("/api/runs/{run_id}")
    def run(run_id: str):
        value = store.get_run(run_id)
        if not value:
            raise HTTPException(404, "运行记录不存在")
        return value

    @app.get("/api/evaluation")
    def evaluation():
        return {
            "demo": _evaluation_summary(
                ROOT / "build" / "evaluation" / "evaluation.json",
                ROOT / "docs" / "reports" / "evaluation-demo.json",
            ),
            "certified": _evaluation_summary(
                ROOT / "build" / "pingan-evaluation" / "evaluation.json",
                ROOT / "docs" / "reports" / "evaluation-certified.json",
            ),
        }

    return app
