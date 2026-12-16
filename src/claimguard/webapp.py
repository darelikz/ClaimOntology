"""FastAPI application for real claim intake, deterministic adjudication and audit queries."""
from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Iterator
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Body, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from .adjudicator import ReferenceAdjudicator
from .assistant import OpenAICompatibleGateway, load_local_env, privacy_context
from .baselines import DOCUMENTS, load_reviewed_baselines
from .batch import ingest_pdf_folder
from .case_factory import CaseFactory
from .clause_catalog import seed_clause_knowledge
from .drug_catalog import export_drugs_csv, parse_drug_pdf, seed_drug_knowledge
from .icd10_catalog import export_icd10_csv, parse_icd10, seed_icd10_knowledge
from .knowledge import CATEGORIES, KnowledgeStore
from .nhsa_catalog import export_catalog_csv, parse_nhsa_catalog, seed_catalog_knowledge, seed_commercial_knowledge
from .models import CaseInput
from .semantic import RELEASE, apply_certified_rules, case_abox, publish_release, rulespecs, validate_case_graph
from .store import ClaimStore
from .toolkit import ClauseEvidence, parse_pdf, verify_anchor

ROOT = Path(__file__).resolve().parents[2]
load_local_env(ROOT / ".env")


def _index_html():
    candidates = [ROOT / "web" / "index.html", Path(os.sys.prefix) / "web" / "index.html"]
    for path in candidates:
        if path.is_file():
            return path.read_text(encoding="utf-8")
    raise RuntimeError("Web template not found; run from the repository or install package data")


def _now():
    return datetime.now(timezone.utc).isoformat()


class ImportConfirmation(BaseModel):
    confirmed: bool = False
    case: CaseInput
    input_mode: str = "structured_json"


class ReviewRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected|returned)$")
    reviewer: str = Field(min_length=1, max_length=100)
    comment: str = Field(default="", max_length=2000)


class BatchFolderRequest(BaseModel):
    path: str
    recursive: bool = False


class AssistantRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    run_id: str | None = None


class RoleRequest(BaseModel):
    role: str = Field(pattern="^(administrator|risk|claims|customer)$")
    display_name: str = Field(default="", max_length=100)


class KnowledgeEntryRequest(BaseModel):
    category: str = Field(pattern="^(product|rule|medical|case)$")
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class CaseStageRequest(BaseModel):
    to_stage: str = Field(pattern="^(reported|filed|adjudicated|reviewed|closed|archived)$")
    note: str = Field(default="", max_length=1000)


# Local demo roles aligned with docs/antigravity/claimguard角色权限与知识库设计.md.
# Production SSO/RBAC is deliberately not delivered: this is a switch used to
# gate demo behavior and make permissions visible, not an authentication
# boundary. See /api/settings for the boundary statement.
ROLES = {
    "administrator": {"label": "管理员", "pages": "all", "actions": "all", "knowledge": True, "release": True, "user_management": True},
    "risk": {"label": "风控", "pages": "all", "actions": "review", "knowledge": True, "release": True, "user_management": False},
    "claims": {"label": "理赔", "pages": "intake,claims,audit,semantic,metrics,query-demo,assistant", "actions": "create,review", "knowledge": False, "release": False, "user_management": False},
    "customer": {"label": "客户", "pages": "intake,claims,query-demo,assistant", "actions": "report", "knowledge": False, "release": False, "user_management": False},
}
DEFAULT_ROLE = "administrator"


def _role_of(request) -> str:
    configured = os.getenv("CLAIMGUARD_ROLE")
    if configured in ROLES:
        return configured
    if request is None:
        return DEFAULT_ROLE
    return request.headers.get("X-ClaimGuard-Role", DEFAULT_ROLE)


def _forbidden(request: Request, action: str):
    raise HTTPException(403, f"当前角色({ROLES[_role_of(request)]['label']})没有{action}权限；这是本地演示权限门禁，不是生产SSO/RBAC")


def _assistant_reply(message, run_id, store, release):
    """Auditable support router over real APIs; never invents claim decisions."""
    text = message.strip()
    lower = text.lower()
    if any(k in text for k in ["怎么使用", "如何使用", "操作指引", "功能", "下一步"]):
        return {"answer": "推荐流程：1. 新建核赔并使用合成示例或下载JSON导入；2. 确认事实并运行核验；3. 查看底稿与人工审计；4. 在案件列表查询、追溯规则和语义血缘、下载底稿。运营看板查看工作量，人工审计处理待办，右下角我可以继续帮你查规则。",
                "action": {"type": "navigate", "view": "intake"}, "sources": ["/api/health"]}
    run = store.get_run(run_id) if run_id else None
    if any(k in text for k in ["复核", "人工", "审核", "底稿", "审计"]):
        return {"answer": "打开底稿后可以查看规则版本、SHACL结果、逐步理算和输入哈希。待复核案件还可在底稿底部填写复核人、动作与说明。",
                "action": {"type": "open_run", "run_id": run_id} if run else {"type": "navigate", "view": "claims"},
                "sources": [f"/api/runs/{run_id}"] if run else ["/api/claims"]}
    if any(k in text for k in ["规则", "条款", "等待期", "免赔", "比例", "医院", "除外", "限额"]):
        mapping = {"等待期": "waiting_period", "免赔": "deductible", "比例": "reimbursement_ratio", "医院": "hospital_scope", "除外": "exclusions", "限额": "annual_limit"}
        matches = [s for s in release.rules if not any(k in text for k in mapping) or s.rule_type in [v for k, v in mapping.items() if k in text]]
        if run:
            version = run["dossier"]["rule_set"][0]["contract_version"]
            matches = [s for s in matches if s.contract_version == version]
        summary = "；".join(f"{s.contract_version} {s.rule_type}: {s.source_text}" for s in matches[:5])
        return {"answer": summary or "没有找到对应规则。请尝试等待期、医院范围、免赔额、赔付比例、年度限额或责任免除。",
                "action": {"type": "navigate", "view": "rules"},
                "sources": ["/api/rules"], "rule_ids": [s.rule_id for s in matches[:5]]}
    if any(k in lower for k in ["run_", "cg_"]) or any(k in text for k in ["案件", "赔付", "核赔结果", "金额", "当前结果"]):
        if run:
            result = run["dossier"]["result"]
            answer = f"案件{run['case_id']}的状态是{result['status']}，核定金额为{result['payable_amount']}元。该结果使用{run['release_id']}合成演示规则包；完整依据请查看底稿。"
            if run["dossier"]["human_review_required"]:
                answer += " 当前仍需人工复核，金额不能视为最终理赔决定。"
            return {"answer": answer, "action": {"type": "open_run", "run_id": run_id}, "sources": [f"/api/runs/{run_id}"]}
        cases = store.list_cases()
        return {"answer": f"当前共有{len(cases)}笔已保存案件。请在“案件与结果”按案件号、被保险人、保单号或诊断搜索，点击案件号即可查看底稿。",
                "action": {"type": "navigate", "view": "claims"}, "sources": ["/api/claims"]}
    if any(k in text for k in ["语义", "血缘", "TBOX", "ABOX", "SHACL", "本体"]):
        return {"answer": "当前发布包含TBOX、ABOX、SHACL和RuleSpec四类资产，每项均提供下载与SHA-256。每次核赔另行生成案件ABOX和底稿。",
                "action": {"type": "navigate", "view": "semantic"}, "sources": ["/api/semantic"]}
    if any(k in text for k in ["导入", "上传", "JSON", "json", "PDF", "pdf", "新建"]):
        return {"answer": "推荐先点击“使用合成示例”，勾选事实确认后运行核验。也可以下载示例JSON再导入，保留完整费用明细。PDF目前只读取文本，仍需人工转录与确认，不会自动核赔。",
                "action": {"type": "navigate", "view": "intake"}, "sources": ["/api/sample"]}
    return {"answer": "我可以查询案件与结果、解释当前底稿、查询等待期／免赔额／医院范围等规则、定位语义资产，或引导核赔录入。不会代替人工作真实理赔决定。你可以问：“当前案件的免赔额是多少？”",
            "action": None, "sources": []}


class BaselineReviewRequest(BaseModel):
    expected_value: str = Field(min_length=1, max_length=5000)
    exact_source_text: str = Field(min_length=1, max_length=10000)
    reviewer: str = Field(min_length=1, max_length=100)
    review_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: str = Field(default="", max_length=5000)


def _baseline_dir(data):
    configured = os.getenv("CLAIMGUARD_BASELINES")
    return Path(configured) if configured else ROOT / "build" / "baselines"


def _baseline_entries(data, store):
    directory = _baseline_dir(data)
    if not directory.exists():
        raise HTTPException(503, "人工基线模板尚未生成，请先运行 claimguard prepare-baselines")
    saved = store.get_baseline_reviews()
    items = []
    for document_id in DOCUMENTS:
        document = json.loads((directory / f"{document_id}.json").read_text(encoding="utf-8"))
        for entry in document["entries"]:
            review = saved.get(entry["baseline_id"])
            if review:
                entry.update(expected_value=review["expected_value"], reviewer=review["reviewer"],
                             review_date=review["review_date"], notes=review["notes"], expected_status="reviewed")
            items.append(entry)
    return items


def create_app(data_dir=None):
    data = Path(data_dir or os.getenv("CLAIMGUARD_DATA", ROOT / "build" / "web"))
    data.mkdir(parents=True, exist_ok=True)
    release_dir = data / "releases" / RELEASE
    release = publish_release(release_dir)
    store = ClaimStore(data / "claimguard.sqlite3")
    knowledge = KnowledgeStore(data / "knowledge.sqlite3")
    knowledge.seed_if_empty()
    try:
        seeded = seed_drug_knowledge(knowledge)
        if seeded:
            print(f"[knowledge] 特药清单已入库 {seeded} 条")
            export_drugs_csv(parse_drug_pdf(), data / "drug_catalog.csv")
    except Exception as exc:  # demo data must never block startup
        print(f"[knowledge] 特药清单解析失败：{exc}")
    try:
        clauses = seed_clause_knowledge(knowledge)
        if clauses:
            print(f"[knowledge] 示范条款已入库 {clauses} 条")
    except Exception as exc:
        print(f"[knowledge] 示范条款解析失败：{exc}")
    # heavy catalogs (医保目录 ~23s parse+seed) are seeded lazily on first
    # knowledge query so app startup stays fast; idempotent when re-run
    catalog_state = {"done": False}

    def seed_heavy_catalogs():
        if catalog_state["done"]:
            return
        catalog_state["done"] = True
        try:
            catalog = parse_nhsa_catalog()
            rows = export_catalog_csv(catalog, data / "nhsa_drug_catalog.csv")
            seeded = seed_catalog_knowledge(knowledge, catalog)
            commercial = seed_commercial_knowledge(knowledge)
            icd10 = seed_icd10_knowledge(knowledge)
            if seeded or commercial or icd10:
                print(f"[knowledge] 医保目录已入库 {seeded} 条 + 商保创新药 {commercial} 条 + ICD-10 {icd10} 条（CSV {rows} 行）")
            export_icd10_csv(parse_icd10(), data / "icd10_codes.csv")
        except Exception as exc:
            print(f"[knowledge] 医保目录解析失败：{exc}")
            catalog_state["done"] = False
    llm = OpenAICompatibleGateway()
    app = FastAPI(title="ClaimGuard 核赔工作台", version="0.3.0")
    app.state.store = store
    app.state.data = data
    app.state.knowledge = knowledge

    @app.get("/", response_class=HTMLResponse)
    @app.get("/dashboard", response_class=HTMLResponse)
    @app.get("/claims", response_class=HTMLResponse)
    @app.get("/audit", response_class=HTMLResponse)
    @app.get("/rules", response_class=HTMLResponse)
    @app.get("/lineage", response_class=HTMLResponse)
    @app.get("/metrics", response_class=HTMLResponse)
    @app.get("/assistant", response_class=HTMLResponse)
    @app.get("/settings", response_class=HTMLResponse)
    @app.get("/tasks", response_class=HTMLResponse)
    @app.get("/notifications", response_class=HTMLResponse)
    def index():
        return _index_html()

    @app.get("/assets/{filename}")
    def asset(filename: str):
        if filename not in {"app.css", "workflows.css", "assistant.css", "icons.svg"}:
            raise HTTPException(404, "静态资源不存在")
        return FileResponse(ROOT / "web" / filename)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "release": RELEASE, "scope": release.scope}

    @app.get("/api/sample")
    def sample(download: bool = False):
        case = CaseFactory().build_clean("CLEAN_2025", 1, 42)
        content = case.model_dump_json(indent=2)
        if download:
            return Response(content, media_type="application/json",
                            headers={"Content-Disposition": 'attachment; filename="claimguard-sample-claim.json"'})
        return json.loads(content)

    @app.post("/api/claims/import")
    async def import_claim(file: UploadFile = File(...)):
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in {".json", ".pdf"}:
            raise HTTPException(415, "只支持JSON核赔单或数字版PDF；PDF需人工确认后运行。")
        contents = await file.read(10 * 1024 * 1024 + 1)
        if len(contents) > 10 * 1024 * 1024:
            raise HTTPException(413, "单个上传文件不能超过10MB")
        import_id = uuid.uuid4().hex
        target = data / "uploads" / f"{import_id}{suffix}"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents)
        if suffix == ".json":
            try:
                case = CaseInput.model_validate_json(contents)
            except ValueError as error:
                raise HTTPException(422, f"核赔单Schema校验失败：{error}") from error
            return {"status": "parsed", "requires_confirmation": True, "case": json.loads(case.model_dump_json())}
        document = parse_pdf(target)
        return {
            "status": "needs_field_confirmation", "requires_confirmation": True,
            "document_id": document.document_id, "sha256": document.sha256,
            "pages": [{"page": p["page"], "text": p["text"]} for p in document.pages],
            "message": "PDF仅完成确定性文本读取。请转录并确认结构化核赔事实后，再运行核验。",
        }

    @app.get("/api/roles")
    def roles(request: Request):
        return {"current": _role_of(request), "default": DEFAULT_ROLE, "definition": ROLES,
                "note": "本地演示角色，非生产SSO/RBAC；生产环境需接入统一身份认证。"}

    # --- Knowledge base (docs/antigravity 待开发功能 section 二) ---
    @app.get("/api/knowledge/categories")
    def knowledge_categories():
        seed_heavy_catalogs()
        return {"categories": [{k: {"label": v["label"], "desc": v["desc"]} for k, v in CATEGORIES.items()}]}

    @app.get("/api/knowledge")
    def knowledge_list(category: str = "", query: str = "", status: str = "", limit: int = 100, request: Request = None):
        seed_heavy_catalogs()
        items = knowledge.list(category, query.strip(), status, min(limit, 50000))
        role = _role_of(request) if request else os.getenv("CLAIMGUARD_ROLE", DEFAULT_ROLE)
        for item in items:
            item["readable"] = True
            item["mutable"] = role in CATEGORIES.get(item["category"], {}).get("maintainers", set())
        return {"items": items, "role": role}

    @app.get("/api/knowledge/{entry_id}")
    def knowledge_entry(entry_id: str):
        item = knowledge.get(entry_id)
        if not item:
            raise HTTPException(404, "知识条目不存在")
        return item

    @app.post("/api/knowledge")
    def knowledge_create(entry: KnowledgeEntryRequest = Body(...), request: Request = None):
        if _role_of(request) not in {"administrator", "risk"}:
            _forbidden(request, "维护知识库")
        actor = request.headers.get("X-ClaimGuard-Actor", "演示用户")
        entry_id = knowledge.add(entry.category, entry.title, entry.content, entry.tags, actor, _now())
        store.audit(actor, _role_of(request), "knowledge_create", entry_id, entry.title, _now())
        return {"status": "created", "entry_id": entry_id, "execution_status": "draft"}

    @app.put("/api/knowledge/{entry_id}")
    def knowledge_update(entry_id: str, entry: KnowledgeEntryRequest, request: Request):
        if _role_of(request) not in {"administrator", "risk"}:
            _forbidden(request, "维护知识库")
        actor = request.headers.get("X-ClaimGuard-Actor", "演示用户")
        try:
            version = knowledge.update(entry_id, entry.content, actor, _now())
        except KeyError:
            raise HTTPException(404, "知识条目不存在")
        store.audit(actor, _role_of(request), "knowledge_update", entry_id, f"version={version}", _now())
        return {"status": "updated", "version": version}

    @app.post("/api/knowledge/{entry_id}/status")
    def knowledge_status(entry_id: str, request: Request, status: str = Body(..., embed=True)):
        if _role_of(request) not in {"administrator", "risk"}:
            _forbidden(request, "发布知识库")
        if status not in {"draft", "published", "archived"}:
            raise HTTPException(422, "状态必须是 draft / published / archived")
        try:
            knowledge.set_status(entry_id, status, request.headers.get("X-ClaimGuard-Actor", "演示用户"), _now())
        except KeyError:
            raise HTTPException(404, "知识条目不存在")
        return {"status": status}

    # --- Claim lifecycle (docs/antigravity P0-1 理赔全流程状态机) ---
    @app.get("/api/cases/{case_id}/lifecycle")
    def case_lifecycle(case_id: str):
        state = store.case_status(case_id)
        if not state:
            raise HTTPException(404, "案件不存在")
        return {"case_id": case_id, "stage": state["stage"], "events": store.status_events(case_id)}

    @app.post("/api/cases/{case_id}/lifecycle")
    def case_transition(case_id: str, request: CaseStageRequest, http_request: Request):
        role = _role_of(http_request)
        can_claims = role in {"administrator", "risk", "claims"}
        can_customer = role in {"administrator", "risk", "claims", "customer"}
        if request.to_stage == "reported" and not can_customer:
            _forbidden(http_request, "报案登记")
        if request.to_stage != "reported" and not can_claims:
            _forbidden(http_request, "推进案件流程")
        if store.get_case(case_id) is None:
            raise HTTPException(404, "案件不存在")
        actor = http_request.headers.get("X-ClaimGuard-Actor", ROLES[role]["label"])
        store.transition_case(case_id, request.to_stage, actor, _now(), request.note)
        store.audit(actor, role, "case_transition", case_id, f"{request.to_stage}: {request.note}", _now())
        return {"case_id": case_id, "stage": request.to_stage}

    @app.get("/api/audit-log")
    def audit_log(action: str = "", request: Request = None):
        role = _role_of(request) if request else os.getenv("CLAIMGUARD_ROLE", DEFAULT_ROLE)
        if role not in {"administrator", "risk"}:
            _forbidden(request, "查看操作日志")
        return {"items": store.audit_list(action)}

    @app.post("/api/claims")
    def create_claim(confirmation: ImportConfirmation, request: Request):
        if _role_of(request) not in {"administrator", "risk", "claims"}:
            _forbidden(request, "新建核赔")
        if not confirmation.confirmed:
            raise HTTPException(409, "请先确认核赔事实；未确认的材料不能进入核赔。")
        case = confirmation.case
        if case.bill.reported_total != case.bill.computed_total():
            raise HTTPException(422, "账单申报合计与明细合计不一致，请先核对费用明细。")
        try:
            case, contract = apply_certified_rules(case)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        timestamp = _now()
        store.save_case(case, timestamp)
        store.init_case_status(case.case_id, timestamp)
        run_id = "RUN_" + uuid.uuid4().hex[:16].upper()
        started = time.perf_counter()
        result = ReferenceAdjudicator().adjudicate(case)
        if not result.status.startswith(("PENDING", "REJECTED")) and confirmation.input_mode == "quick_form":
            result = result.model_copy(update={
                "status": "PENDING_BILL_CLASSIFICATION_REVIEW",
                "payable_amount": Decimal("0.00"),
                "review_reasons": result.review_reasons + ["快速表单只有汇总费用，尚无逐项条款分类证据；请上传完整明细或人工审核后出具金额"],
            })
        elapsed = (time.perf_counter() - started) * 1000
        shacl = validate_case_graph(case)
        if not shacl["conforms"]:
            raise HTTPException(422, {"message": "案件未通过SHACL准入门禁", "validation": shacl})
        graph = case_abox(case)
        run_dir = data / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        abox_path = run_dir / "abox.ttl"
        graph.serialize(abox_path, format="turtle")
        # determine rule source for dossier provenance
        rule_source = os.getenv("CLAIMGUARD_RULE_SOURCE", "demo")
        if contract.certified_real_terms:
            dossier_release_id = contract.version
            dossier_notice = "基于人工审核认证的真实条款规则进行核验；真实规则仍非生产理赔决定。"
            from .certified_release import load_certified_release
            certified_manifest = load_certified_release(dossier_release_id)
            rule_refs = [
                {
                    "rule_type": rule["rule_type"],
                    "rule_id": rule["rule_id"],
                    "source_page": rule["source_page"],
                    "source_sha256": rule["source_sha256"],
                    "normalized_value": rule["normalized_value"],
                }
                for rule in certified_manifest["rules"]
            ]
            rule_set = rule_refs
        else:
            dossier_release_id = RELEASE
            dossier_notice = "合成演示合同的确定性核验，不构成真实保险理赔决定。"
            rule_refs = []
            rule_set = [s.model_dump(mode="json") for s in release.rules if s.contract_version == case.contract.version]
        dossier = {
            "run_id": run_id, "case_id": case.case_id, "release_id": dossier_release_id,
            "rule_source": rule_source, "created_at": timestamp,
            "result": json.loads(result.model_dump_json()),
            "shacl": shacl, "rule_set": rule_set,
            "artifacts": {"case_abox": {"path": str(abox_path.relative_to(data)), "sha256": hashlib.sha256(abox_path.read_bytes()).hexdigest()}},
            "input_sha256": hashlib.sha256(case.model_dump_json().encode()).hexdigest(),
            "human_review_required": result.status.startswith("PENDING"),
            "notice": dossier_notice,
        }
        if rule_refs:
            dossier["rule_refs"] = rule_refs
        (run_dir / "dossier.json").write_text(json.dumps(dossier, ensure_ascii=False, indent=2), encoding="utf-8")
        store.save_run(run_id, case.case_id, dossier_release_id, result, elapsed, timestamp, dossier)
        return dossier

    @app.post("/api/batches/pdf-folder")
    def batch_pdf_folder(request: BatchFolderRequest):
        try:
            report = ingest_pdf_folder(Path(request.path).expanduser(), data / "batches" / uuid.uuid4().hex, recursive=request.recursive)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return report

    @app.post("/api/batches/pdf-upload")
    async def batch_pdf_upload(files: list[UploadFile] = File(...)):
        if len(files) > 50:
            raise HTTPException(413, "单批最多50份PDF")
        batch_dir = data / "batches" / uuid.uuid4().hex / "input"
        batch_dir.mkdir(parents=True, exist_ok=True)
        for file in files:
            if Path(file.filename or "").suffix.lower() != ".pdf":
                raise HTTPException(415, "批量导入只接受PDF")
            contents = await file.read(10 * 1024 * 1024 + 1)
            if len(contents) > 10 * 1024 * 1024:
                raise HTTPException(413, "单份PDF不能超过10MB")
            (batch_dir / f"{uuid.uuid4().hex}.pdf").write_bytes(contents)
        report = ingest_pdf_folder(batch_dir, batch_dir.parent / "parsed")
        return report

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

    @app.get("/api/runs/{run_id}/download")
    def download_run(run_id: str, artifact: str = "dossier"):
        value = store.get_run(run_id)
        if not value:
            raise HTTPException(404, "运行记录不存在")
        if artifact == "dossier":
            path = data / "runs" / run_id / "dossier.json"
        elif artifact == "abox":
            path = data / "runs" / run_id / "abox.ttl"
        else:
            raise HTTPException(404, "只支持下载dossier或abox")
        if not path.is_file():
            raise HTTPException(404, "底稿文件不存在")
        return FileResponse(path, filename=f"{run_id}-{path.name}")

    @app.post("/api/runs/{run_id}/reviews")
    def review(run_id: str, request: ReviewRequest, http_request: Request):
        if _role_of(http_request) not in {"administrator", "risk", "claims"}:
            _forbidden(http_request, "保存审计决定")
        try:
            store.add_review("REV_" + uuid.uuid4().hex[:12], run_id, request.decision, request.reviewer, request.comment, _now())
        except KeyError as error:
            raise HTTPException(404, "运行记录不存在") from error
        return {"status": "recorded", "decision": request.decision}

    @app.get("/api/rules")
    def rules(rule_type: str = "", contract_version: str = ""):
        items = [s for s in release.rules if (not rule_type or s.rule_type == rule_type) and (not contract_version or s.contract_version == contract_version)]
        return {"release": RELEASE, "items": [s.model_dump(mode="json") for s in items]}

    @app.get("/api/baselines")
    def baselines(document_id: str = ""):
        items = _baseline_entries(data, store)
        return {"items": [i for i in items if not document_id or i["document_id"] == document_id],
                "ready_for_accuracy_metrics": len(items) == 15 and all(i["expected_status"] == "reviewed" for i in items)}

    @app.post("/api/baselines/{baseline_id}/review")
    def review_baseline(baseline_id: str, request: BaselineReviewRequest = Body(...), http_request: Request = None):
        if _role_of(http_request) not in {"administrator", "reviewer"}:
            _forbidden(http_request, "维护人工基线知识")
        entry = next((i for i in _baseline_entries(data, store) if i["baseline_id"] == baseline_id), None)
        if not entry:
            raise HTTPException(404, "基线条目不存在")
        evidence = ClauseEvidence(document_id=entry["document_id"], page=entry["source_page"],
                                  text=request.exact_source_text, bbox=entry["source_bbox"])
        try:
            valid = verify_anchor(ROOT / "download" / DOCUMENTS[entry["document_id"]], evidence)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if not valid:
            raise HTTPException(422, "原文无法在指定PDF页码与坐标回读，请从原文复制完整片段")
        store.save_baseline_review(baseline_id, entry["document_id"], entry["rule_type"],
                                   request.expected_value, request.reviewer, request.review_date, request.notes, _now())
        return {"status": "reviewed", "baseline_id": baseline_id, "execution_status": "not_published"}

    @app.get("/api/artifacts/{artifact_type}/preview")
    def artifact_preview(artifact_type: str):
        if artifact_type not in {"TBOX", "ABOX", "SHACL", "RuleSpec"}:
            raise HTTPException(404, "未知语义资产类型")
        item = next(a for a in release.artifacts if a.artifact_type == artifact_type)
        content = (release_dir / item.path).read_text(encoding="utf-8")
        if len(content) > 200_000:
            raise HTTPException(413, "资产过大，请使用下载")
        return {"type": artifact_type, "filename": item.path, "format": "turtle" if item.path.endswith(".ttl") else "json",
                "bytes": len(content.encode()), "sha256": item.sha256, "content": content}

    @app.get("/api/semantic")
    def semantic():
        graph = _semantic_summary(release_dir, release)
        return graph

    @app.get("/api/artifacts/{artifact_type}")
    def artifact(artifact_type: str):
        if artifact_type not in {"TBOX", "ABOX", "SHACL", "RuleSpec"}:
            raise HTTPException(404, "未知语义资产类型")
        item = next(a for a in release.artifacts if a.artifact_type == artifact_type)
        return FileResponse(release_dir / item.path, filename=item.path)

    @app.get("/api/assistant")
    def assistant_info():
        return {"mode": "llm_with_deterministic_tools" if llm.configured else "auditable_query_router",
                "model_required": False, "llm": llm.public_config(),
                "capabilities": ["案件与底稿", "规则查询", "人工审计引导", "语义追溯"]}

    @app.post("/api/assistant")
    def assistant(request: AssistantRequest):
        if not llm.configured:
            result = _assistant_reply(request.message, request.run_id, store, release)
            result["mode"] = "auditable_query_router"
            return result
        run = store.get_run(request.run_id) if request.run_id else None
        try:
            plan = llm.plan(request.message, privacy_context(run))
            mapped = {"case_result": "当前案件的结果和金额", "rule_query": "查询规则",
                      "audit_help": "如何人工审计", "lineage": "语义血缘", "intake_help": "如何新建和导入",
                      "dashboard": "运营看板", "general": request.message}
            if plan.intent == "dashboard":
                result = {"answer": "打开运营看板可查看待审计、状态分布和最近运行。", "action": {"type": "navigate", "view": "dashboard"}, "sources": ["/api/dashboard"]}
            else:
                result = _assistant_reply(mapped[plan.intent], request.run_id, store, release)
            result["mode"] = "llm_with_deterministic_tools"
            result["llm_intent"] = plan.intent
            result["llm_summary"] = plan.answer
            return result
        except RuntimeError as error:
            result = _assistant_reply(request.message, request.run_id, store, release)
            result["mode"] = "deterministic_fallback"
            result["llm_error"] = str(error)
            return result

    @app.post("/api/assistant/stream")
    def assistant_stream(request: AssistantRequest):
        run = store.get_run(request.run_id) if request.run_id else None

        def generate() -> Iterator[str]:
            def event(kind, **data):
                return json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n"
            yield event("status", stage="understanding", message="正在理解问题…")
            if not llm.configured:
                yield event("status", stage="query", message="大模型未配置，使用确定性查询工具…")
                result = _assistant_reply(request.message, request.run_id, store, release)
                result["mode"] = "auditable_query_router"
                yield event("result", data=result)
                return
            try:
                plan = llm.plan(request.message, privacy_context(run))
                yield event("status", stage="query", message="正在查询真实案件与规则…")
                mapped = {"case_result": "当前案件的结果和金额", "rule_query": "查询规则",
                          "audit_help": "如何人工审计", "lineage": "语义血缘", "intake_help": "如何新建和导入",
                          "dashboard": "运营看板", "general": request.message}
                if plan.intent == "dashboard":
                    result = {"answer": "打开运营看板可查看待审计、状态分布和最近运行。", "action": {"type": "navigate", "view": "dashboard"}, "sources": ["/api/dashboard"]}
                else:
                    result = _assistant_reply(mapped[plan.intent], request.run_id, store, release)
                result.update(mode="llm_with_deterministic_tools", llm_intent=plan.intent)
                yield event("status", stage="answer", message="正在生成答复…")
                for index in range(0, len(plan.answer), 24):
                    yield event("chunk", text=plan.answer[index:index + 24])
                yield event("result", data=result)
            except RuntimeError as error:
                yield event("status", stage="query", message="模型不可用，切换到确定性查询…")
                result = _assistant_reply(request.message, request.run_id, store, release)
                result.update(mode="deterministic_fallback", llm_error=str(error))
                yield event("result", data=result)
        return StreamingResponse(generate(), media_type="application/x-ndjson")

    @app.get("/api/audit")
    def audit(decision: str = "pending"):
        return {"items": store.audit_queue(decision)}

    @app.get("/api/runs/{run_id}/reviews")
    def reviews(run_id: str):
        if not store.get_run(run_id):
            raise HTTPException(404, "运行记录不存在")
        return {"items": store.review_history(run_id)}

    @app.get("/api/dashboard")
    def dashboard():
        return store.dashboard()

    @app.get("/api/lineage")
    def lineage(run_id: str = ""):
        nodes = [
            {"id": "contract", "kind": "contract", "label": "自编合成合同", "detail": "来源与有效区间"},
            {"id": "release", "kind": "release", "label": RELEASE, "detail": "已发布语义规则包"},
            *[{"id": f"artifact:{a.artifact_type}", "kind": "artifact", "label": a.artifact_type,
               "detail": a.sha256, "href": f"/api/artifacts/{a.artifact_type}"} for a in release.artifacts],
        ]
        edges = [{"source": "contract", "target": "release", "label": "版本化发布"}]
        edges += [{"source": "release", "target": f"artifact:{a.artifact_type}", "label": "生成"} for a in release.artifacts]
        if run_id:
            value = store.get_run(run_id)
            if not value:
                raise HTTPException(404, "运行记录不存在")
            dossier = value["dossier"]
            nodes.append({"id": f"run:{run_id}", "kind": "run", "label": value["case_id"], "detail": run_id})
            edges += [
                {"source": f"run:{run_id}", "target": "release", "label": "使用版本"},
                {"source": f"run:{run_id}", "target": "artifact:SHACL", "label": "事实校验"},
                {"source": f"run:{run_id}", "target": "artifact:ABOX", "label": "案件事实"},
            ]
            for spec in dossier["rule_set"]:
                rule = dict(spec)
                rule.setdefault("parameters", {})
                rule.setdefault("source_anchor", f"p{spec.get('source_page', '')}")
                rule.setdefault("review_status", "certified_real_terms" if "source_sha256" in spec else "synthetic_fixture_approved")
                detail = spec.get("source_text") or spec.get("normalized_value") or ""
                nodes.append({"id": f"rule:{spec['rule_id']}", "kind": "rule", "label": spec["rule_id"],
                              "detail": detail, "rule": rule})
                edges.append({"source": f"run:{run_id}", "target": f"rule:{spec['rule_id']}", "label": spec["rule_type"]})
            nodes.append({"id": f"run-abox:{run_id}", "kind": "artifact", "label": "案件ABOX",
                          "detail": dossier["artifacts"]["case_abox"]["sha256"], "href": f"/api/runs/{run_id}/download?artifact=abox"})
            edges.append({"source": f"run:{run_id}", "target": f"run-abox:{run_id}", "label": "生成底稿事实"})
        return {"nodes": nodes, "edges": edges, "run_id": run_id or None}

    @app.get("/api/settings")
    def settings():
        return {"environment": "local_research_demo", "persistence": "SQLite + versioned files",
                "llm": llm.public_config(), "features": {
                    "multi_page_navigation": True, "deterministic_adjudication": True,
                    "human_audit": True, "interactive_lineage": True,
                    "production_sso": False, "production_rbac": False,
                    "production_ocr": False, "multi_tenant": False},
                "secret_policy": "密钥仅从本地环境变量读取；API不返回密钥；模型不执行理算、审计或发布。"}

    @app.get("/api/notifications")
    def notifications():
        dashboard = store.dashboard()
        items = []
        if dashboard["pending_audits"]:
            items.append({"kind": "audit", "title": f"{dashboard['pending_audits']}笔案件等待人工审计",
                          "message": "请核对证据与理算轨迹后保存审计决定。", "href": "/audit", "level": "warning"})
        if not llm.configured:
            items.append({"kind": "configuration", "title": "大模型助手尚未配置",
                          "message": "可使用确定性查询；在系统设置中查看安全的本地环境变量配置方法。", "href": "/settings", "level": "info"})
        if not items:
            items.append({"kind": "ok", "title": "当前没有待处理通知", "message": "新的审计任务或运行异常会在这里显示。", "href": "/dashboard", "level": "info"})
        return {"items": items, "unread": len(items)}

    @app.get("/api/metrics")
    def metrics():
        result = store.metrics()
        try:
            baseline_items = _baseline_entries(data, store)
            result["baseline_reviewed"] = sum(i["expected_status"] == "reviewed" for i in baseline_items)
            result["baseline_total"] = len(baseline_items)
        except HTTPException:
            result["baseline_reviewed"] = 0
            result["baseline_total"] = 15
        evaluation_path = ROOT / "build" / "evaluation" / "evaluation.json"
        result["evaluation_available"] = evaluation_path.exists()
        result["evaluation_independent"] = False
        result["evaluation_summary"] = None
        if evaluation_path.exists():
            evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
            result["evaluation_summary"] = {
                "cases": evaluation["cases"], "injected_discrepancies_detected": evaluation["notice_discrepancy_detected"],
                "clean_false_alarms": evaluation["clean_case_false_alarms"],
                "status_match": evaluation["status_match"], "amount_match": evaluation["amount_match"],
                "note": evaluation["note"],
            }
        return result

    return app


def _semantic_summary(directory, release):
    return {
        "release_id": release.release_id, "created_at": release.created_at, "scope": release.scope,
        "artifacts": [a.model_dump() for a in release.artifacts],
        "nodes": [
            {"id": "source", "type": "source", "label": "自编合成合同"},
            {"id": "rules", "type": "RuleSpec", "label": f"RuleSpec · {len(release.rules)}条"},
            *[{"id": a.artifact_type, "type": a.artifact_type, "label": a.artifact_type} for a in release.artifacts],
            {"id": "runs", "type": "ABOX", "label": "案件ABOX与理算底稿"},
        ],
        "edges": [
            {"source": "source", "target": "rules", "label": "合同参数与原文"},
            {"source": "rules", "target": "RuleSpec", "label": "版本化发布"},
            {"source": "rules", "target": "ABOX", "label": "规则事实"},
            {"source": "rules", "target": "SHACL", "label": "准入门禁"},
            {"source": "rules", "target": "TBOX", "label": "概念约束"},
            {"source": "RuleSpec", "target": "runs", "label": "确定性理算"},
        ],
        "download_base": "/api/artifacts/",
    }
