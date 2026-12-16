"""End-to-end synthetic case assembly with strict input/gold separation."""
import csv
import json
from pathlib import Path

from pydantic import BaseModel

from .adjudicator import ReferenceAdjudicator
from .case_factory import CaseFactory
from .documents import render_case_documents, verify_anchors, verify_pdf_contains
from .error_injector import inject_errors
from .models import CaseInput, GoldStandard
from .scenarios import SCENARIOS


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _write_bill_csv(case: CaseInput, path: Path):
    columns = ["item_code", "name", "category", "quantity", "unit_price", "amount", "contract_eligible", "exclusion_reason"]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for item in case.bill.items:
            writer.writerow({k: str(v) for k, v in item.model_dump(mode="json").items()})


def validate_case(clean: CaseInput, observed: CaseInput, gold: GoldStandard, case_dir: Path):
    assert clean.bill.reported_total == clean.bill.computed_total()
    assert clean.claim_notice.approved_amount == gold.expected_adjudication.payable_amount
    assert clean.claim_notice.claimed_amount == clean.bill.reported_total
    steps = gold.expected_adjudication.calculation_steps
    assert steps and steps[-1].output_amount == gold.expected_adjudication.payable_amount
    if gold.expected_clean:
        assert not gold.injected_errors
        assert observed.claim_notice == clean.claim_notice
        assert observed.bill == clean.bill
    else:
        assert gold.injected_errors
        assert gold.expected_error_types == [e.error_type for e in gold.injected_errors]
    if observed.scenario != "BILL_TOTAL_MISMATCH":
        assert observed.bill.reported_total == observed.bill.computed_total()
    for anchor_path in [case_dir / "gold" / "evidence_anchors.json"]:
        anchors = json.loads(anchor_path.read_text(encoding="utf-8"))
        assert anchors
        for anchor in anchors:
            box = anchor["bbox"]
            assert len(box) == 4 and box[2] >= box[0] and box[3] >= box[1]
            assert anchor["text"]
        verify_anchors(case_dir, anchors)
    input_text = (case_dir / "input" / "case_input.json").read_text(encoding="utf-8")
    assert '"scenario": "BLINDED"' in input_text
    assert "expected_adjudication" not in input_text
    assert "injected_errors" not in input_text
    assert "差错副本" not in input_text
    manifest = json.loads((case_dir / "input" / "document_manifest.json").read_text(encoding="utf-8"))
    for doc in manifest:
        path = case_dir / "input" / doc["path"]
        assert path.read_bytes().startswith(b"%PDF-")
        assert path.stat().st_size == doc["bytes"]
    notice = case_dir / "input" / "documents" / "claim_notice.pdf"
    verify_pdf_contains(notice, [observed.case_id, str(observed.claim_notice.approved_amount)])


def generate_case(scenario: str, index: int, seed: int, output_root: Path):
    clean = CaseFactory().build_clean(scenario, index, seed)
    result = ReferenceAdjudicator().adjudicate(clean)
    observed, errors = inject_errors(clean, result)
    gold = GoldStandard(
        case_id=clean.case_id, expected_clean=scenario.startswith("CLEAN"),
        expected_adjudication=result, clean_claim_notice=clean.claim_notice,
        injected_errors=errors, expected_error_types=[e.error_type for e in errors],
    )
    case_dir = output_root / "cases" / clean.case_id
    input_dir = case_dir / "input"
    gold_dir = case_dir / "gold"
    input_dir.mkdir(parents=True, exist_ok=False)
    gold_dir.mkdir(parents=True, exist_ok=False)

    blinded = observed.model_copy(deep=True)
    blinded.scenario = "BLINDED"
    blinded.seed = None
    blinded.source_notes = ["全部内容为项目自编合成演示，不代表真实保险产品、市场价格或行业统一规则。"]
    write_json(input_dir / "case_input.json", blinded)
    write_json(input_dir / "policy.json", observed.policy)
    write_json(input_dir / "health_disclosure.json", observed.health_disclosure)
    write_json(input_dir / "bill.json", observed.bill)
    write_json(input_dir / "claim_notice.json", observed.claim_notice)
    write_json(input_dir / "medical_record.json", {
        "patient": observed.patient.model_dump(mode="json"),
        "hospitalization": observed.hospitalization.model_dump(mode="json"),
        "hospital": observed.hospital.model_dump(mode="json"),
    })
    _write_bill_csv(observed, input_dir / "bill_items.csv")

    manifest, anchors = render_case_documents(blinded, input_dir)
    write_json(input_dir / "document_manifest.json", manifest)
    write_json(gold_dir / "clean_case_input.json", clean)
    write_json(gold_dir / "gold_standard.json", gold)
    write_json(gold_dir / "injected_errors.json", [e.model_dump(mode="json") for e in errors])
    write_json(gold_dir / "evidence_anchors.json", anchors)
    validate_case(clean, observed, gold, case_dir)
    return {
        "case_id": clean.case_id, "scenario": scenario, "expected_clean": gold.expected_clean,
        "error_types": gold.expected_error_types,
        "expected_status": result.status, "expected_payable": str(result.payable_amount),
        "observed_status": observed.claim_notice.decision,
        "observed_approved": str(observed.claim_notice.approved_amount),
    }


def generate_demo(output_dir, count=20, seed=42):
    output = Path(output_dir)
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Output is not empty: {output}")
    output.mkdir(parents=True, exist_ok=True)
    if count < 1:
        raise ValueError("count must be positive")
    scenarios = [SCENARIOS[i % len(SCENARIOS)] for i in range(count)]
    evaluation_entries = [
        generate_case(scenario, i, seed + i, output) for i, scenario in enumerate(scenarios)
    ]
    write_json(output / "manifest.json", {
        "schema_version": "1.0", "generator_version": "0.1.0",
        "case_count": count, "synthetic_demo": True,
        "business_input_glob": "cases/*/input",
        "evaluation_gold_glob": "cases/*/gold",
        "cases": [{"case_id": e["case_id"], "path": f"cases/{e['case_id']}"} for e in evaluation_entries],
    })
    write_json(output / "evaluation_manifest.json", {
        "evaluation_only": True, "generation_seed": seed, "cases": evaluation_entries,
        "clean_cases": sum(e["expected_clean"] for e in evaluation_entries),
        "error_cases": sum(not e["expected_clean"] for e in evaluation_entries),
    })
    (output / "README.md").write_text(f"""# ClaimGuard 合成演示案件

本数据包由 ClaimGuard {count} 案生成器产生，共 {count} 个案件。合同、患者、机构、费用和文书均为项目自编合成内容，不包含中保协或 T2ER 原始数据，不用于真实核赔。

## 使用方式

- 业务系统只读取 `cases/*/input/`；其中场景为 `BLINDED`，不含生成种子、预期结论或注入错误清单。
- 评测程序另行读取 `cases/*/gold/` 和 `evaluation_manifest.json`。进行盲测时，不得把这些文件提供给被评测系统。
- 每案含保单、健康告知、病历、费用清单和理赔通知书 5 份数字版 PDF，以及 JSON／CSV 结构化输入。
- `gold/` 含正确理算轨迹、干净通知书、注入错误和已回读验证的 PDF 证据锚点。
- 所有金额为 CNY 字符串化 Decimal；费用价格是演示值，不代表真实市场费率。
- 既往症与健康告知仅产生审核／人工回溯状态，不自动推定故意隐瞒或合同解除。

本包为生成器自测数据，不构成对真实保险产品或临床分布的外部验证。
""", encoding="utf-8")
    return evaluation_entries
