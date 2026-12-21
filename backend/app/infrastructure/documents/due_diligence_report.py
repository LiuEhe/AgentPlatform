"""One pinned Word form. The editable layout and export traverse the same slots."""

import json
import re
from bisect import bisect_right
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from docx.table import Table
from docx.text.paragraph import Paragraph
from PIL import Image, ImageOps

from app.infrastructure.documents.due_diligence_materials import document_rgb
from app.schemas.due_diligence import LOAN_TYPE

_ASSETS = json.loads(Path(__file__).with_name("due_diligence_template_manifest.json").read_bytes())
CONTRACT_SHA256 = _ASSETS["installed_contract_sha256"]
TOKEN = re.compile(r"\{\{([^{}]+)\}\}")
PHOTOS = ("生产环境照片", "仓储环境照片", "厂区概览照片")
# Fixed labels without upstream tokens. Row and column numbers refer to physical cells.
EXTRA = {
    (9, 3): ["{{is_核心主业}}核心主业在经营范围内"],
    (47, 2): [
        "{{is_已提供报表}}已提供报表（{{is_近三年}}近三年　{{is_近三月}}近三月）　"
        "{{is_已提供银行流水}}已提供银行流水（近 12 个月）",
        "是否审计：{{is_未审计}}未审计　{{is_已审计}}已审计，审计意见　{{审计意见}}",
    ],
    (48, 2): ["{{is_无财务报表}}无财务报表，原因　{{无财务报表原因}}"],
    (73, 2): ["{{流水时间}}"],
    (73, 4): ["{{流量}}"],
    (73, 5): ["其他核实方式　{{其他核实方式}}"],
    (74, 2): ["{{收入走公司账户比例}}"],
    (74, 4): ["{{我行账户结算比例}}"],
    **{(86 + 2 * i, 1): ["{{" + key + "}}"] for i, key in enumerate(PHOTOS)},
}


def kind(key):
    if key in PHOTOS:
        return "photo"
    if key.startswith("is_") or key in {"自有", "租赁"}:
        return "check"
    return "text"


class TemplateError(ValueError):
    pass


def _verified(path: Path, digest: str) -> bytes:
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise TemplateError("银行模板资产不可读") from exc
    if sha256(content).hexdigest() != digest:
        raise TemplateError("银行模板资产校验失败")
    return content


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


def assets(root: Path):
    spec = json.loads(_verified(root / "template_contract.json", CONTRACT_SHA256))["templates"][
        "template3"
    ]
    return (
        _verified(root / "templates/template3.docx", spec["template_sha256"]),
        _verified(root / "template3.json", spec["mapping_sha256"]),
    )


def _prepare(data, mapping):
    doc = Document(BytesIO(data))
    # The pinned template anchors its logo in the first, otherwise empty paragraph.
    # Keep the paragraph so the cover fields retain their positions.
    logo = doc.paragraphs[0]
    for rel_id in logo._p.xpath(".//a:blip/@r:embed"):
        doc.part.drop_rel(rel_id)
    logo.clear()
    for index, value in [(3, LOAN_TYPE + "调查报告"), (4, "")]:
        nodes = doc.paragraphs[index]._p.xpath(".//w:t")
        for i, node in enumerate(nodes):
            node.text = value if i == 0 else ""
    lookup = {token: key for key, token in json.loads(mapping).items()}
    for (r, c), labels in EXTRA.items():
        cell = doc.tables[0]._tbl.tr_lst[r - 1].tc_lst[c - 1]
        for i, label in enumerate(labels):
            p = Paragraph(cell.p_lst[i], doc)
            p.text = label
            for key in TOKEN.findall(label):
                lookup[key] = key
    return doc, lookup


def _parts(p, lookup):
    result = []
    for i, value in enumerate(TOKEN.split(p.text.strip())):
        if not value:
            continue
        if i % 2:
            key = lookup[value]
            result.append({"key": key, "kind": kind(key)})
        else:
            result.append({"text": value})
    return result


def _table(table, lookup):
    rows = []
    starts = {}
    for row in table.rows:
        cells = []
        col = row.grid_cols_before
        for tc in row._tr.tc_lst:
            span = tc.grid_span
            if tc.vMerge == "continue":
                starts[col]["height"] += 1
            else:
                children = []
                for elem in tc.iterchildren():
                    if elem.tag == qn("w:p"):
                        parts = _parts(Paragraph(elem, table), lookup)
                        if parts:
                            children.append({"parts": parts})
                    elif elem.tag == qn("w:tbl"):
                        children.append({"table": _table(Table(elem, table), lookup)})
                starts[col] = {"width": span, "height": 1, "blocks": children}
                cells.append(starts[col])
            col += span
        rows.append(cells)
    return {"columns": [c.width or 1 for c in table.columns], "rows": rows}


@lru_cache(maxsize=2)
def layout(data, mapping):
    doc, lookup = _prepare(data, mapping)
    slots = {key: kind(key) for key in lookup.values()}
    if len(lookup) != 318 + sum(len(TOKEN.findall(p)) for v in EXTRA.values() for p in v):
        raise TemplateError("模板字段数量异常")
    return {
        "slots": slots,
        "cover": [_parts(p, lookup) for p in doc.paragraphs[:45]],
        "table": _table(doc.tables[0], lookup),
    }


def _picture(p, blob):
    with Image.open(BytesIO(blob), formats=["JPEG", "PNG"]) as image:
        if image.width * image.height > 40_000_000:
            raise ValueError("图片过大")
        image.thumbnail((1600, 1600))
        photo = document_rgb(ImageOps.exif_transpose(image))
        stream = BytesIO()
        photo.save(stream, format="JPEG", quality=88)
        p.clear()
        p.paragraph_format.line_spacing = 1.0
        p.alignment = 1
        p.add_run().add_picture(stream, width=Inches(min(6.0, 3.6 * photo.width / photo.height)))


def render_document(data, mapping, values, images):
    doc, lookup = _prepare(data, mapping)
    seen = set()
    for elem in doc.element.xpath(".//w:p"):
        nodes = elem.xpath(".//w:t")
        runs = [n.text or "" for n in nodes]
        matches = list(TOKEN.finditer("".join(runs)))
        if not matches:
            continue
        ends = []
        offset = 0
        for run in runs:
            offset += len(run)
            ends.append(offset)
        p = Paragraph(elem, doc)
        p.paragraph_format.line_spacing = 1.15
        for match in reversed(matches):
            key = lookup[match[1]]
            if key in seen:
                raise TemplateError("模板字段重复")
            seen.add(key)
            value = values.get(key, "")
            if kind(key) == "check":
                value = "☑" if value == "1" else "□"
            if key in PHOTOS:
                if value:
                    _picture(p, images[value])
                value = ""
            _replace_range(runs, ends, match, value)
        for node, value in zip(nodes, runs, strict=True):
            if node.text != value:
                _set_text(node, value)
    if seen != set(lookup.values()):
        raise TemplateError("模板字段位置不完整")
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()
