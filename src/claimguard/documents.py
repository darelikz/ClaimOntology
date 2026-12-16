"""Synthetic PDF documents and measured PDF-space evidence anchors."""
import hashlib
from pathlib import Path

import pdfplumber
from reportlab.pdfbase import pdfmetrics
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from .models import CaseInput

pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
FONT = "STSong-Light"


class DemoPdfWriter:
    def __init__(self, case_id):
        self.case_id = case_id
        self.anchors = []
        self.document_id = ""
        self.page = 1
        self.y = 0
        self.canvas = None

    def _wrap(self, text, max_width, size=10):
        lines, current = [], ""
        for char in str(text):
            candidate = current + char
            if current and pdfmetrics.stringWidth(candidate, FONT, size) > max_width:
                lines.append(current)
                current = char
            else:
                current = candidate
        lines.append(current or "—")
        return lines

    def _ensure_space(self, needed=24):
        if self.y - needed < 55:
            self.canvas.showPage()
            self.page += 1
            self.canvas.setFont(FONT, 10)
            self.y = 790
            self.canvas.drawString(50, self.y, f"{self.case_id} / {self.document_id} / 第{self.page}页")
            self.y -= 25

    def paragraph(self, text):
        lines = self._wrap(str(text), 495, 10)
        self._ensure_space(20 + 18 * len(lines))
        self.canvas.setFont(FONT, 10)
        for line in lines:
            self.canvas.drawString(50, self.y, line)
            self.y -= 18
        self.y -= 4

    def field(self, label, key, value):
        text = str(value)
        if not label:
            self.paragraph(text)
            return
        lines = self._wrap(text, 315, 10)
        self._ensure_space(22 + 18 * len(lines))
        start_y = self.y
        self.canvas.setFont(FONT, 10)
        self.canvas.drawString(50, self.y, f"{label}：")
        widths = []
        for line in lines:
            self.canvas.drawString(220, self.y, line)
            widths.append(pdfmetrics.stringWidth(line, FONT, 10))
            self.y -= 18
        if key:
            last_baseline = self.y + 18
            self.anchors.append({
                "document_id": self.document_id, "field": key, "text": text,
                "page": self.page,
                "bbox": [220.0, float(last_baseline - 2), float(220 + max(widths)), float(start_y + 12)],
                "coordinate_system": "pdf_bottom_up",
            })
        self.y -= 5

    def table(self, headers, rows, keys=None):
        self._ensure_space(35 + 20 * len(rows))
        widths = [90, 105, 75, 55, 75, 80]
        x_positions = [50]
        for width in widths[:len(headers) - 1]:
            x_positions.append(x_positions[-1] + width)
        self.canvas.setFont(FONT, 9)
        for x, header in zip(x_positions, headers):
            self.canvas.drawString(x, self.y, str(header))
        self.y -= 20
        for row_index, row in enumerate(rows):
            self._ensure_space(22)
            for column_index, (x, value) in enumerate(zip(x_positions, row)):
                text = str(value)
                if len(text) > 24:
                    text = text[:23] + "…"
                self.canvas.drawString(x, self.y, text)
                key = keys[row_index][column_index] if keys else None
                if key:
                    width = pdfmetrics.stringWidth(text, FONT, 9)
                    self.anchors.append({
                        "document_id": self.document_id, "field": key, "text": text,
                        "page": self.page,
                        "bbox": [float(x), float(self.y - 2), float(x + width), float(self.y + 11)],
                        "coordinate_system": "pdf_bottom_up",
                    })
            self.y -= 20
        self.y -= 8

    def render(self, path, document_id, title, fields, table_headers=None, table_rows=None, table_keys=None):
        self.document_id = document_id
        self.page = 1
        self.canvas = canvas.Canvas(str(path), pagesize=A4, invariant=1)
        self.canvas.setTitle(f"{self.case_id} {title} synthetic demo")
        self.canvas.setFont(FONT, 16)
        self.canvas.drawString(50, 795, title)
        self.canvas.setFont(FONT, 9)
        self.canvas.drawString(50, 775, f"案件：{self.case_id}｜全部内容为项目自编合成演示，不用于真实核赔")
        self.y = 748
        for label, key, value in fields:
            self.field(label, key, value)
        if table_headers:
            self.table(table_headers, table_rows, table_keys)
        self.canvas.setFont(FONT, 8)
        self.canvas.drawRightString(545, 35, f"SYNTHETIC DEMO / {self.case_id} / page {self.page}")
        self.canvas.save()


def _write(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def render_case_documents(case: CaseInput, input_dir: Path):
    docs = _write(input_dir / "documents" / "policy.pdf").parent
    writer = DemoPdfWriter(case.case_id)
    paths = {}

    paths["policy"] = docs / "policy.pdf"
    writer.render(paths["policy"], "POLICY", "演示保险合同／保单摘要", [
        ("保单号", "policy.policy_id", case.policy.policy_id),
        ("合同版本", "policy.contract_version", case.policy.contract_version),
        ("投保日期", "policy.application_date", case.policy.application_date),
        ("生效日期", "policy.effective_date", case.policy.effective_date),
        ("终止日期", "policy.expiry_date", case.policy.expiry_date),
        ("年度免赔额", "policy.annual_deductible", case.policy.annual_deductible),
        ("年度限额", "policy.annual_limit", case.policy.annual_limit),
        ("赔付比例", "policy.reimbursement_ratio", case.policy.reimbursement_ratio),
        ("已赔付金额", "policy.prior_paid_amount", case.policy.prior_paid_amount),
        ("批单", "policy.endorsements", ",".join(case.policy.endorsements) or "无"),
        ("医院约定", "contract.eligible_hospital_text", case.contract.eligible_hospital_text),
        ("等待期天数", "contract.waiting_period_days", case.contract.waiting_period_days),
    ])

    fields = []
    for question in case.health_disclosure.questions:
        fields.append(("", None, question.question_text))
        fields.append(("投保人回答", f"health_disclosure.{question.question_id}.answer", "是" if question.answer else "否"))
    paths["health_disclosure"] = docs / "health_disclosure.pdf"
    writer.render(paths["health_disclosure"], "HEALTH_DISCLOSURE", "演示健康告知书", fields)

    h = case.hospitalization
    provider = case.hospital
    paths["medical_record"] = docs / "medical_record.pdf"
    writer.render(paths["medical_record"], "MEDICAL_RECORD", "演示住院病历摘要", [
        ("患者", "patient.display_name", case.patient.display_name),
        ("入院日期", "hospitalization.admission_date", h.admission_date),
        ("出院日期", "hospitalization.discharge_date", h.discharge_date),
        ("主要诊断", "hospitalization.primary_diagnosis", f"{h.primary_diagnosis_text} / {h.primary_diagnosis_code}"),
        ("病史摘要", "hospitalization.history_notes", h.history_notes),
        ("医院", "hospital.name", provider.name),
        ("医院等级", "hospital.level", provider.level),
        ("医院性质", "hospital.is_public", "公立" if provider.is_public else "私立"),
        ("就诊部门", "hospital.department", provider.department),
        ("现有材料", "hospitalization.present_documents", ",".join(h.present_documents)),
    ])

    paths["bill"] = docs / "bill.pdf"
    writer.render(paths["bill"], "BILL", "演示住院费用明细单", [
        ("账单号", "bill.bill_id", case.bill.bill_id),
        ("币种", "bill.currency", case.bill.currency),
        ("申报总额", "bill.reported_total", case.bill.reported_total),
        ("价格来源", "bill.price_source", "项目自编合成价格，不代表真实市场费率"),
    ], ["项目代码", "项目名称", "类别", "数量", "单价", "金额"], [
        [i.item_code, i.name, i.category, i.quantity, i.unit_price, i.amount]
        for i in case.bill.items
    ], [
        [f"bill.items[{i.item_code}].item_code", f"bill.items[{i.item_code}].name",
         f"bill.items[{i.item_code}].category", f"bill.items[{i.item_code}].quantity",
         f"bill.items[{i.item_code}].unit_price", f"bill.items[{i.item_code}].amount"]
        for i in case.bill.items
    ])

    n = case.claim_notice
    paths["claim_notice"] = docs / "claim_notice.pdf"
    writer.render(paths["claim_notice"], "CLAIM_NOTICE", "演示理赔结果通知书", [
        ("理赔号", "claim_notice.claim_id", n.claim_id),
        ("审核结论", "claim_notice.decision", n.decision),
        ("申报金额", "claim_notice.claimed_amount", n.claimed_amount),
        ("批准金额", "claim_notice.approved_amount", n.approved_amount),
        ("适用免赔额", "claim_notice.applied_deductible", n.applied_deductible),
        ("适用比例", "claim_notice.applied_ratio", n.applied_ratio),
        ("结论说明", "claim_notice.rationale", n.rationale),
    ], ["项目代码", "扣减项目", "", "", "扣减金额", "依据"], [
        [d.item_code, d.item_name, "", "", d.amount, d.rule_id] for d in n.deductions
    ] if n.deductions else [], [
        [f"claim_notice.deductions[{d.item_code}].item_code",
         f"claim_notice.deductions[{d.item_code}].item_name", None, None,
         f"claim_notice.deductions[{d.item_code}].amount",
         f"claim_notice.deductions[{d.item_code}].rule_id"]
        for d in n.deductions
    ])

    manifest = []
    for kind, path in paths.items():
        data = path.read_bytes()
        manifest.append({
            "document_kind": kind, "path": f"documents/{path.name}",
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "synthetic_demo": True,
        })
    return manifest, writer.anchors


def verify_pdf_contains(path: Path, tokens):
    with pdfplumber.open(path) as pdf:
        text = "".join(page.extract_text() or "" for page in pdf.pages)
    compact = "".join(text.split())
    missing = [token for token in tokens if "".join(str(token).split()) not in compact]
    if missing:
        raise AssertionError(f"{path.name}: PDF text tokens not found: {missing}")


def verify_anchors(case_dir: Path, anchors):
    filenames = {
        "POLICY": "policy.pdf", "HEALTH_DISCLOSURE": "health_disclosure.pdf",
        "MEDICAL_RECORD": "medical_record.pdf", "BILL": "bill.pdf",
        "CLAIM_NOTICE": "claim_notice.pdf",
    }
    grouped = {}
    for anchor in anchors:
        grouped.setdefault(anchor["document_id"], []).append(anchor)
    for document_id, items in grouped.items():
        path = case_dir / "input" / "documents" / filenames[document_id]
        with pdfplumber.open(path) as pdf:
            for anchor in items:
                page = pdf.pages[anchor["page"] - 1]
                x0, y0, x1, y1 = anchor["bbox"]
                cropped = page.crop((x0, page.height - y1, x1, page.height - y0))
                actual = "".join((cropped.extract_text() or "").split())
                expected = "".join(anchor["text"].split())
                if expected not in actual:
                    raise AssertionError(f"Anchor {anchor['field']}: expected {expected!r}, got {actual!r}")
