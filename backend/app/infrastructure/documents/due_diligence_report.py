"""Render the two bank Word forms from one confirmed, local case snapshot."""

import json
import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.parts.hdrftr import FooterPart, HeaderPart
from docx.shared import Pt
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError

from app.schemas.due_diligence import LOAN_TYPE

_ASSETS = json.loads(Path(__file__).with_name("due_diligence_template_manifest.json").read_bytes())
REFERENCE_COMMIT = _ASSETS["commit"]
CONTRACT_SHA256 = _ASSETS["installed_contract_sha256"]
TEMPLATE_CODES = ("template1", "template2", "template3")
TOKEN = re.compile(r"\{\{([^{}]+)\}\}")
TEMPLATE_LOAN_TITLE = re.compile(r"普惠小微流动资金类?贷款(?=调查报告)")
CASE_BINDINGS = {
    "授信单位": "company_name",
    "申请人名称": "company_name",
    "授信额度": "amount_wan",
    "申请授信额度": "amount_wan",
    "申请产品": "loan_type",
}


class TemplateError(ValueError):
    """Pinned assets are unavailable or do not satisfy their mapping contract."""


@dataclass(frozen=True)
class ReportDocuments:
    business: bytes
    provenance: bytes
    evidence: bytes
    template_sha256: str | None = None
    mapping_sha256: str | None = None
    contract_sha256: str | None = None


def _verified(path: Path, digest: str) -> bytes:
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise TemplateError("银行模板资产不可读") from exc
    if sha256(content).hexdigest() != digest:
        raise TemplateError("银行模板资产校验失败")
    return content


def _parts(doc):
    yield doc.part
    yield from (
        part for part in doc.part.package.parts if isinstance(part, (HeaderPart, FooterPart))
    )


def _set_text(node, value):
    # A raw newline in w:t is whitespace, while Word displays w:br as a line break.
    lines = value.split("\n")
    node.text = lines[0]
    node.set(qn("xml:space"), "preserve")
    previous = node
    for line in lines[1:]:
        br = OxmlElement("w:br")
        previous.addnext(br)
        previous = OxmlElement("w:t")
        previous.set(qn("xml:space"), "preserve")
        previous.text = line
        br.addnext(previous)


def _reference(paragraph, number):
    link = OxmlElement("w:hyperlink")
    link.set(qn("w:anchor"), f"DD_Source_{number}")
    run = paragraph.add_run(f"[{number}]")
    run.font.superscript = True
    run.underline = True
    link.append(run._r)
    paragraph._p.append(link)


def _bookmark(paragraph, number, bookmark_id):
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), f"DD_Source_{number}")
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.insert_element_before(start, "w:r")
    paragraph._p.append(end)


def _replace_range(runs, ends, match, value):
    start = bisect_right(ends, match.start())
    end = bisect_right(ends, match.end() - 1)
    left = match.start() - (ends[start - 1] if start else 0)
    right = match.end() - (ends[end - 1] if end else 0)
    remaining = runs[end][right:]
    runs[start] = runs[start][:left] + value
    if start == end:
        runs[start] += remaining
    else:
        runs[start + 1 : end] = [""] * (end - start - 1)
        runs[end] = remaining


def _normalize_template_titles(doc):
    for part in _parts(doc):
        for paragraph in part.element.xpath(".//w:p"):
            nodes = paragraph.xpath(".//w:t")
            runs = [node.text or "" for node in nodes]
            matches = list(TEMPLATE_LOAN_TITLE.finditer("".join(runs)))
            if not matches:
                continue
            ends = []
            offset = 0
            for run in runs:
                offset += len(run)
                ends.append(offset)
            for match in reversed(matches):
                _replace_range(runs, ends, match, LOAN_TYPE)
            for node, value in zip(nodes, runs, strict=True):
                if (node.text or "") != value:
                    _set_text(node, value)


def _fill(doc, mapping, positions, fields, numbers):
    key_for = {token: key for key, token in mapping.items()}
    found = defaultdict(list)
    if len(key_for) != len(mapping) or set(mapping) != set(positions):
        raise TemplateError("银行模板的字段映射不完整")
    for part in _parts(doc):
        for paragraph in part.element.xpath(".//w:p"):
            nodes = paragraph.xpath(".//w:t")
            original = [node.text or "" for node in nodes]
            text = "".join(original)
            matches = list(TOKEN.finditer(text))
            literal = TOKEN.sub("", text)
            if "{{" in literal or "}}" in literal:
                raise TemplateError("银行模板含残缺占位符")
            if not matches:
                continue
            ends = []
            offset = 0
            for value in original:
                offset += len(value)
                ends.append(offset)
            updated = original.copy()
            paragraph_numbers = []
            location = {
                "part": str(part.partname)[1:],
                "xpath": paragraph.getroottree().getpath(paragraph),
            }
            for match in matches:
                key = key_for.get(match[1])
                if key is None:
                    raise TemplateError("银行模板含未绑定的占位符")
                found[key].append(location)
                if key in numbers and numbers[key] not in paragraph_numbers:
                    paragraph_numbers.append(numbers[key])
            # Replacing from the end preserves the offsets of earlier tokens in the same run.
            for match in reversed(matches):
                field = fields.get(key_for[match[1]])
                _replace_range(updated, ends, match, str(field["value"]) if field else "")
            for node, before, after in zip(nodes, original, updated, strict=True):
                if before != after:
                    _set_text(node, after)
            for number in paragraph_numbers:
                _reference(Paragraph(paragraph, part), number)
    if dict(found) != positions:
        raise TemplateError("银行模板中占位符的数量或位置与契约不符")


def _heading(doc, text, size):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(text)
    run.bold = True
    run.font.size = Pt(size)


def _clear_template3_examples(doc):
    # Literal examples in the pinned original have no field mapping or customer evidence.
    for row, cell, paragraph, sample in (
        (47, 2, 2, "XX"),
        (48, 2, 1, "XXX"),
        (73, 2, 1, "2020、12-2021、6"),
        (73, 4, 1, "2300万元"),
        (74, 2, 1, "60%"),
    ):
        location = f"./w:body/w:tbl/w:tr[{row}]/w:tc[{cell}]/w:p[{paragraph}]"
        nodes = doc.element.xpath(f"{location}//w:t[normalize-space(.)='{sample}']")
        if len(nodes) != 1:
            raise TemplateError("银行模板内置样例的位置与版本不符")
        nodes[0].text = nodes[0].text.replace(sample, "")


def _add_appendix(doc, snapshot, fields, numbers):
    doc.add_page_break()
    _heading(doc, "证据溯源附录", 16)
    doc.add_paragraph(f"报告版本 {snapshot['version']}　确认修订 {snapshot['revision']}")
    bookmark_id = max(
        (int(x.get(qn("w:id"))) for x in doc.element.xpath(".//w:bookmarkStart")), default=0
    )
    for key, number in numbers.items():
        field = fields[key]
        title = doc.add_paragraph(f"[{number}] {key}")
        _bookmark(title, number, bookmark_id + number)
        source = {"manual": "人工核验", "local": "本地抽取", "model": "模型候选"}.get(
            field["source"], field["source"]
        )
        if field["source"] == "manual" and not field["evidence_ids"]:
            source = "手工填写，待补证据"
        doc.add_paragraph(f"确认来源　{source}")
        if field["evidence_ids"]:
            doc.add_paragraph("证据编号　" + "、".join(field["evidence_ids"]))
    if snapshot["evidence"]:
        _heading(doc, "原件与定位", 13)
        for evidence in snapshot["evidence"]:
            doc.add_paragraph(
                f"{evidence['evidence_id']}　{evidence['file_name']}　{evidence['locator']}"
            )
            if evidence["text"]:
                doc.add_paragraph(evidence["text"])
    if snapshot["issues"]:
        _heading(doc, "核验事项", 13)
        for issue in snapshot["issues"]:
            doc.add_paragraph(issue["message"])


def _document_bytes(doc):
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def _render_draft(snapshot, fields):
    numbers = {key: number for number, key in enumerate(fields, 1)}

    def render(provenance):
        doc = Document()
        doc.add_heading("授信尽调报告（草稿）", 0)
        doc.add_heading("申请概况", 1)
        doc.add_paragraph(f"客户名称　{snapshot['company_name']}")
        doc.add_paragraph(f"建档申请金额　{snapshot['amount_wan']} 万元")
        doc.add_paragraph(f"贷款类型　{snapshot['loan_type']}")
        if fields:
            doc.add_heading("调查信息", 1)
            for key, field in fields.items():
                label = "申请金额" if key == "申请授信额度" else key.removesuffix("_借款人申请")
                paragraph = doc.add_paragraph()
                paragraph.add_run(label).bold = True
                paragraph.add_run(f"　{field['value']}")
                if field["source"] == "manual" and not field["evidence_ids"]:
                    paragraph.add_run("（手工填写，待补证据）")
                if provenance:
                    _reference(paragraph, numbers[key])
        if provenance:
            _add_appendix(doc, snapshot, fields, numbers)
        return _document_bytes(doc)

    manifest = {**snapshot, "layout": "compact"}
    return ReportDocuments(
        business=render(False),
        provenance=render(True),
        evidence=json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
    )


def render_documents(snapshot: dict, template_root: Path) -> ReportDocuments:
    fields = dict(snapshot["fields"])
    evidence_ids = {e["evidence_id"] for e in snapshot["evidence"]}
    for field in fields.values():
        if not set(field["evidence_ids"]) <= evidence_ids:
            raise ValueError("报告字段引用了快照之外的证据")
    if snapshot["kind"] == "draft":
        return _render_draft(snapshot, fields)
    if snapshot["kind"] != "formal":
        raise ValueError("未知的报告类型")
    code = snapshot["template_code"]
    if code not in TEMPLATE_CODES:
        raise TemplateError("未知的银行模板")
    contract = json.loads(_verified(template_root / "template_contract.json", CONTRACT_SHA256))
    entry = contract["templates"][code]
    template = _verified(template_root / "templates" / f"{code}.docx", entry["template_sha256"])
    mapping = json.loads(_verified(template_root / f"{code}.json", entry["mapping_sha256"]))
    for key, case_key in CASE_BINDINGS.items():
        if case_key == "loan_type":
            if key in mapping or key in fields:
                source = fields.get(key, {"source": "已确认建档信息", "evidence_ids": []})
                fields[key] = {**source, "value": LOAN_TYPE}
        elif key in mapping and not fields.get(key, {}).get("value"):
            value = str(snapshot[case_key])
            if key == "授信额度":
                value += "万元"
            fields[key] = {"value": value, "source": "已确认建档信息", "evidence_ids": []}
    extra = [key for key, field in fields.items() if key not in mapping and field["value"]]
    ordered = [key for key in mapping if fields.get(key, {}).get("value")] + extra
    numbers = {key: n for n, key in enumerate(ordered, 1)}

    def render(provenance):
        try:
            doc = Document(BytesIO(template))
        except (ValueError, KeyError, BadZipFile, XMLSyntaxError) as exc:
            raise TemplateError("银行模板的 DOCX 结构无效") from exc
        if code == "template3":
            _clear_template3_examples(doc)
        _normalize_template_titles(doc)
        _fill(doc, mapping, entry["positions"], fields, numbers if provenance else {})
        if extra:
            doc.add_page_break()
            _heading(doc, "补充核验字段", 16)
            for key in extra:
                paragraph = doc.add_paragraph(f"{key}　{fields[key]['value']}")
                if provenance:
                    _reference(paragraph, numbers[key])
        if provenance:
            _add_appendix(doc, snapshot, fields, numbers)
        for part in _parts(doc):
            for paragraph in part.element.xpath(".//w:p"):
                text = "".join(node.text or "" for node in paragraph.xpath(".//w:t"))
                if "{{" in text or "}}" in text:
                    raise TemplateError("生成报告含残余占位符")
        return _document_bytes(doc)

    manifest = dict(
        snapshot,
        reference_commit=REFERENCE_COMMIT,
        template_version=contract["version"],
        template_sha256=entry["template_sha256"],
        mapping_sha256=entry["mapping_sha256"],
        contract_sha256=CONTRACT_SHA256,
    )
    return ReportDocuments(
        business=render(False),
        provenance=render(True),
        evidence=json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        template_sha256=entry["template_sha256"],
        mapping_sha256=entry["mapping_sha256"],
        contract_sha256=CONTRACT_SHA256,
    )
