import shutil
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image

from app.infrastructure.documents.due_diligence_report import (
    PHOTOS,
    TemplateError,
    assets,
    layout,
    render_document,
)

ROOT = Path(__file__).parents[1] / "data/due-diligence/bank-forms"


def test_complete_form_and_blank_export():
    data = assets(ROOT)
    form = layout(*data)
    assert "logo" not in form
    assert len(form["slots"]) == 336
    assert len(form["table"]["rows"]) == 90

    def keys(value):
        if isinstance(value, dict):
            if "key" in value:
                yield value["key"]
            for child in value.values():
                yield from keys(child)
        elif isinstance(value, list):
            for child in value:
                yield from keys(child)

    assert sorted(keys(form)) == sorted(form["slots"])
    output = render_document(*data, {}, {})
    with ZipFile(BytesIO(output)) as archive:
        assert not any(name.startswith("word/media/") for name in archive.namelist())
    doc = Document(BytesIO(output))
    assert not doc.paragraphs[0]._p.xpath(".//w:drawing")
    assert len(doc.tables[0].rows) == 90
    assert len(doc.element.xpath(".//w:tbl")) == 3
    assert doc.paragraphs[3].text == "流动资金贷款调查报告"
    assert not doc.paragraphs[4].text.strip()
    assert "郑重声明" in doc.paragraphs[35].text
    for marker in ("{{", "}}", "待补充", "资料不足", "尚待调查人核实"):
        assert marker not in doc.element.xml


def test_every_position_filled_with_merged_cells_checkboxes_and_photos():
    data = assets(ROOT)
    values = {
        k: "1" if t == "check" else k if t == "photo" else f"填写{i}号"
        for i, (k, t) in enumerate(layout(*data)["slots"].items())
    }
    stream = BytesIO()
    Image.new("RGB", (48, 32), "red").save(stream, format="JPEG")
    values["风险分析"] = "一行\n二行"
    doc = Document(
        BytesIO(render_document(*data, values, dict.fromkeys(PHOTOS, stream.getvalue())))
    )
    xml = doc.element.xml
    assert "一行" in xml and "二行" in xml and "☑" in xml
    assert len(doc.inline_shapes) == len(PHOTOS)
    assert not doc.paragraphs[0]._p.xpath(".//w:drawing")
    assert all(v in xml for v in values.values() if v.startswith("填写"))


@pytest.mark.parametrize(
    "asset", ["template_contract.json", "templates/template3.docx", "template3.json"]
)
def test_reject_changed_assets(tmp_path, asset):
    shutil.copytree(ROOT, tmp_path, dirs_exist_ok=True)
    (tmp_path / asset).write_bytes(b"changed")
    with pytest.raises(TemplateError):
        assets(tmp_path)
