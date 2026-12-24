import asyncio
import json
from types import SimpleNamespace

import pytest


def recognize_material(model, blocks, *, type_id=None, previous=None, suffix="pdf"):
    from app.agents.due_diligence.graph.credit_workflow import recognize

    async def parse(_material):
        return blocks

    async def run():
        material = {
            "id": "local-material-id",
            "file_name": f"local-file.{suffix}",
            "suffix": suffix,
            "type_id": type_id or previous,
            "type_manual": type_id is not None,
        }
        context = SimpleNamespace(
            resources=SimpleNamespace(parse_diligence=parse),
            model=model,
            stage=lambda _: None,
            model_slots=asyncio.Semaphore(2),
        )
        state = {
            "input": ({"company_name": "合成制造有限公司"}, [material], {material["id"]}, None)
        }
        return await recognize(state, SimpleNamespace(context=context))

    return asyncio.run(run(), loop_factory=asyncio.SelectorEventLoop)["changed"][0]


class Probe:
    structured_output_method = "json_mode"

    def __init__(self, respond):
        self.respond = respond
        self.calls = []
        self.prompts = []

    def with_structured_output(self, schema, **options):
        assert options == {"method": "json_mode"}
        return self

    async def ainvoke(self, messages, config):
        request = json.loads(messages[-1][1])
        self.calls.append((request, config))
        self.prompts.append(messages[0][1])
        assert config["callbacks"] == []
        if "blocks" in request:
            assert "quote" in messages[0][1]
        return self.respond(request)


def test_recognition_reads_original_charter_prose_and_keeps_evidence_location():
    from app.agents.due_diligence.credit import field_candidates

    company = "合成制造有限公司"
    page = "张合成持有本公司百分之六十的股份，李合成实际支配公司。"
    blocks = [
        {"locator": "第 1 页", "text": f"{company}章程"},
        {"locator": "第 2 页", "quality": "ocr", "text": page},
    ]

    def respond(request):
        assert [item["text"] for item in request["blocks"]] == [block["text"] for block in blocks]
        first, second = [item["ref"] for item in request["blocks"]]
        return {
            "fields": [
                {"field": "公司名称", "value": company, "ref": first, "quote": blocks[0]["text"]},
                {"field": "股东名称", "value": "张合成", "ref": second, "quote": page},
                {"field": "实际控制人", "value": "李合成", "ref": second, "quote": page},
                {"field": "实际控制人", "value": "虚构姓名", "ref": second, "quote": page},
                {
                    "field": "实际控制人",
                    "value": "张合成",
                    "ref": second,
                    "quote": "张合成持有本公司",
                },
                {"field": "出资比例", "value": "5%", "ref": second, "quote": page},
            ]
        }

    probe = Probe(respond)
    material = recognize_material(probe, blocks, type_id="M04")
    assert len(probe.calls) == 1
    payload = json.dumps(probe.calls, ensure_ascii=False)
    assert company in payload and "李合成" in payload
    assert "local-material-id" not in payload and "local-file.pdf" not in payload
    evidence = {row["source_field"]: row for row in material["evidence"]}
    assert {key: row["value"] for key, row in evidence.items()} == {
        "公司名称": company,
        "股东名称": "张合成",
        "实际控制人": "李合成",
    }
    assert evidence["实际控制人"]["locator"] == "第 2 页"
    assert evidence["实际控制人"]["quality"] == "ocr"
    assert evidence["实际控制人"]["text"] == page
    fields = field_candidates(material["evidence"], company_name=company)
    [controller] = [field for field in fields if field["field_key"] == "实际控制人"]
    assert controller["source"] == "model" and not controller["confirmed"]


def test_model_classifies_and_extracts_application_without_a_standard_heading():
    from app.agents.due_diligence.credit import field_candidates

    text = "合成制造有限公司拟向贵行借款45.25万元，十二个月内归还，用于采购原料。"
    blocks = [{"locator": "图 1 OCR 行 1", "text": text, "quality": "ocr"}]

    def respond(request):
        if "type_options" in request:
            assert request["text"] == text
            return {"type_id": "M31"}
        assert request["type_hint"] == "M31"
        [row] = request["blocks"]
        assert row["text"] == text
        return {
            "fields": [
                {"field": field, "value": value, "ref": row["ref"], "quote": text}
                for field, value in (
                    ("申请人或借款人", "合成制造有限公司"),
                    ("申请金额", "45.25万元"),
                    ("用途", "采购原料"),
                )
            ],
        }

    received = recognize_material(Probe(respond), blocks)
    assert received["type_id"] == "M31"
    fields = field_candidates(received["evidence"], company_name="合成制造有限公司")
    assert {row["field_key"]: row["value"] for row in fields} == {
        "申请授信额度": "45.25万元",
        "授信用途_借款人申请": "采购原料",
    }


def test_model_extracts_split_license_ocr_and_rejects_invented_evidence():
    from app.agents.due_diligence.credit import assess_case, field_candidates

    lines = ["营 业 执 照", "名 称", "合成制造 有限公司", "统一社会信用代码", "91310000 MA1234567A"]
    blocks = [
        {"locator": f"图 1 OCR 行 {i}", "text": text, "quality": "ocr"}
        for i, text in enumerate(lines, 1)
    ]

    def respond(request):
        ref = [row["ref"] for row in request["blocks"]]
        return {
            "fields": [
                {
                    "field": "申请人名称",
                    "value": "合成制造有限公司",
                    "ref": ref[2],
                    "quote": "合成制造有限公司",
                },
                {
                    "field": "统一社会信用代码",
                    "value": "91310000MA1234567A",
                    "ref": ref[4],
                    "quote": lines[-1],
                },
                {"field": "法人代表", "value": "凭空生成", "ref": ref[0], "quote": "凭空生成"},
                {"field": "经营范围", "value": lines[2], "ref": "B999", "quote": lines[2]},
            ]
        }

    material = recognize_material(Probe(respond), blocks, type_id="M03")
    assert [(row["field_key"], row["locator"], row["text"]) for row in material["evidence"]] == [
        ("申请人名称", "图 1 OCR 行 3", lines[2]),
        ("统一社会信用代码", "图 1 OCR 行 5", lines[4]),
    ]
    company = "合成制造有限公司"
    fields = field_candidates(material["evidence"], company_name=company)
    assert not any(
        i["code"] == "SUBJECT_MISMATCH"
        for i in assess_case({"company_name": company}, [material], fields)["issues"]
    )


def test_model_extracts_identity_value_from_original_text():
    number = "110101199001010017"
    text = "居民身份证持证人张合成，公民身份号码" + number
    blocks = [{"locator": "图 1 OCR 行 1", "text": text, "quality": "ocr"}]

    def respond(request):
        [row] = request["blocks"]
        assert number in row["text"]
        return {
            "fields": [
                {"field": "姓名", "value": "张合成", "ref": row["ref"], "quote": text},
                {"field": "公民身份号码", "value": number, "ref": row["ref"], "quote": text},
            ]
        }

    received = recognize_material(Probe(respond), blocks, type_id="M05")
    assert any(
        row["value"] == number and row["subject"] == "张合成" for row in received["evidence"]
    )


def test_retry_classifies_spreadsheet_from_content_before_field_extraction():
    def respond(request):
        if "type_options" in request:
            return {"type_id": "M39"}
        return {"fields": []}

    probe = Probe(respond)
    blocks = [{"locator": "Sheet1!A1", "text": "公司章程附件：利润表"}]
    result = recognize_material(probe, blocks, previous="M04", suffix="xlsx")
    assert result["type_id"] == "M39"
    classification, extraction = [item for item, _ in probe.calls]
    assert classification["text"] == blocks[0]["text"]
    assert "利润表" in classification["type_options"]["M39"]["aliases"]
    assert extraction["type_hint"] == "M39" and "营业收入" in extraction["field_hints"]


def test_unresolved_model_classification_does_not_guess_from_title():
    probe = Probe(lambda _: {"type_id": "M99"})
    blocks = [{"locator": "段落 1", "text": "营业执照"}]
    result = recognize_material(probe, blocks)
    assert len(probe.calls) == 1
    assert result["type_id"] == "M99" and result["status"] == "review"


def test_charter_prompts_cover_verification_header_and_shareholder_table():
    def respond(request):
        if "type_options" in request:
            return {"type_id": "M04"}
        assert request["type_hint"] == "M04"
        return {"fields": []}

    probe = Probe(respond)
    blocks = [
        {
            "locator": "第 1 页",
            "quality": "ocr",
            "text": (
                "防伪码：合成\n查询时间：2025年\n示例有限公司章程\n"
                "股东姓名\n证件号码\n股东会职权\n公司营业执照签发日期"
            ),
        }
    ]
    result = recognize_material(probe, blocks)
    assert result["type_id"] == "M04"
    assert "防伪码" in probe.prompts[0] and "M04" in probe.prompts[0]
    assert "认缴" in probe.prompts[1] and "实缴" in probe.prompts[1]


def test_charter_title_and_punctuated_company_clause_are_one_subject():
    from app.agents.due_diligence.credit import extract_evidence

    text = "示例有限公司章程\n公司名称：示例有限公司。\n住所：示例路一号"
    evidence = extract_evidence(
        "charter",
        "M04",
        [{"text": text, "locator": "第 1 页"}],
        model_entries=[(0, "公司名称", "示例有限公司章程", "示例有限公司章程")],
    )
    assert {e["subject"] for e in evidence} == {"示例有限公司"}
    assert {e["field_key"] for e in evidence} == {"申请人名称", "经营地址"}
    assert evidence[0]["text"] == "公司名称：示例有限公司。"


def test_ambiguous_certificate_is_not_sent_to_model_on_partial_read():
    probe = Probe(lambda _: pytest.fail("an unreadable page requires manual review"))
    result = recognize_material(
        probe, [{"locator": "第 1 页", "quality": "partial", "text": "未读全"}]
    )
    assert result["status"] == "review" and not probe.calls


@pytest.mark.parametrize(
    "text", ["无法确定的扫描页", "个人信用报告\\n姓名：示例", "征信查询授权书"]
)
def test_unknown_and_credit_skip_generic_model(text):
    probe = Probe(lambda _: pytest.fail("credit pages require local checks"))
    result = recognize_material(probe, [{"locator": "图 1", "quality": "ocr", "text": text}])
    assert not probe.calls and result["type_id"] in {"M99", "M21", "M32"}


@pytest.mark.parametrize("kind", ["M03", "M05", "M08", "M09"])
@pytest.mark.parametrize("manual", [True, False])
def test_certificate_model_routing(kind, manual):
    from app.agents.due_diligence.graph.credit_workflow import recognize

    calls = []

    async def parse(item):
        calls.append(item["vision"])
        return [{"locator": "图 1 OCR 行 1", "quality": "ocr", "text": "合成营业执照材料"}]

    def respond(request):
        if "type_options" in request:
            assert kind in request["type_options"]
            return {"type_id": kind}
        assert request["type_hint"] == kind
        return {"fields": []}

    model = Probe(respond)
    ctx = SimpleNamespace(
        resources=SimpleNamespace(parse_diligence=parse, diligence_vision=True),
        model=model,
        model_slots=asyncio.Semaphore(1),
        stage=lambda _: None,
    )
    item = {
        "id": "test",
        "suffix": "png",
        "file_name": "身份证.png",
        "type_id": kind,
        "type_manual": manual,
    }
    state = {"input": ({}, [item], {"test"}, None)}
    result = asyncio.run(
        recognize(state, SimpleNamespace(context=ctx)), loop_factory=asyncio.SelectorEventLoop
    )
    assert calls == ([False] if manual and kind == "M05" else [False, True])
    assert len(model.calls) == (1 if manual else 2)
    assert model.calls[-1][0]["type_hint"] == kind
    assert result["changed"][0]["type_id"] == kind
