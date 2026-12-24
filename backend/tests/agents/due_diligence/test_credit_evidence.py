import asyncio
from decimal import Decimal
from types import SimpleNamespace

COMPANY = "合成测试有限公司"


def material(type_id, content):
    from app.agents.due_diligence.credit import extract_evidence

    blocks = [{"locator": "第 1 页", "text": content}]
    return {
        "id": type_id,
        "type_id": type_id,
        "included": True,
        "status": "completed",
        "evidence": extract_evidence(type_id, type_id, blocks),
    }


def assessment(materials, confirmed=True):
    from app.agents.due_diligence.credit import assess_case, field_candidates

    evidence = [row for doc in materials for row in doc["evidence"]]
    fields = {
        row["field_key"]: {**row, "confirmed": confirmed} for row in field_candidates(evidence)
    }
    return assess_case(
        {"company_name": COMPANY, "amount_wan": Decimal("25")},
        materials,
        fields,
    )


def test_authorization_and_misleading_filename_do_not_prove_credit_result():
    doc = material("M32", "授权查询企业征信报告\n征信结论：无逾期")
    assert not any(e["field_key"] == "借款人征信情况及不良记录" for e in doc["evidence"])


def test_recognition_publishes_each_completion_before_the_batch_finishes():
    from app.agents.due_diligence.graph.credit_workflow import recognize
    from app.nodes.document.parse import DocumentParseError

    async def verify():
        release_slow = asyncio.Event()
        fast_reported = asyncio.Event()
        stages = []

        async def parse(item):
            if item["id"] == "slow":
                await release_slow.wait()
                return [{"locator": "段落 1", "text": "营业执照"}]
            raise DocumentParseError("DOCUMENT_NO_TEXT", "未读取到内容")

        def stage(message):
            stages.append(message)
            if message == "已处理 1/2 份材料":
                fast_reported.set()

        requested = {"slow", "fast"}
        files = [{"id": key, "type_id": None, "file_name": key} for key in ("slow", "fast")]
        context = SimpleNamespace(
            resources=SimpleNamespace(parse_diligence=parse),
            stage=stage,
            model=None,
        )
        state = {"input": ({"company_name": COMPANY}, files, requested, None)}
        running = asyncio.create_task(recognize(state, SimpleNamespace(context=context)))
        try:
            await asyncio.wait_for(fast_reported.wait(), 2)
            assert not running.done()
        finally:
            release_slow.set()
            outcome = await running
        assert stages == ["已处理 0/2 份材料", "已处理 1/2 份材料", "已处理 2/2 份材料"]
        assert [(row["id"], row["status"]) for row in outcome["changed"]] == [
            ("slow", "review"),
            ("fast", "failed"),
        ]

    asyncio.run(verify(), loop_factory=asyncio.SelectorEventLoop)


def test_batch_refills_ten_slots_without_waiting_for_the_slowest_file():
    from app.agents.due_diligence.graph.credit_workflow import recognize

    async def verify():
        started = []
        filled, release_fast, release_slow, last_started = (asyncio.Event() for _ in range(4))

        async def parse(item):
            started.append(item["id"])
            if len(started) == 10:
                filled.set()
            if item["id"] == "11":
                last_started.set()
            await (release_slow if item["id"] == "0" else release_fast).wait()
            return [{"locator": "段落 1", "text": "营业执照"}]

        files = [{"id": str(i), "file_name": f"材料{i}", "type_id": "M03"} for i in range(12)]
        context = SimpleNamespace(
            resources=SimpleNamespace(parse_diligence=parse),
            stage=lambda _: None,
            model=None,
        )
        state = {"input": ({}, files, {item["id"] for item in files}, None)}
        running = asyncio.create_task(recognize(state, SimpleNamespace(context=context)))
        try:
            await asyncio.wait_for(filled.wait(), 1)
            assert len(started) == 10
            release_fast.set()
            await asyncio.wait_for(last_started.wait(), 1)
            assert not running.done()
        finally:
            release_slow.set()
            release_fast.set()
            outcome = await running
        assert [item["id"] for item in outcome["changed"]] == [item["id"] for item in files]

    asyncio.run(verify(), loop_factory=asyncio.SelectorEventLoop)


def test_cpu_reads_continue_while_shared_model_gate_is_full(monkeypatch):
    from app.agents.due_diligence.graph import credit_workflow

    async def verify():
        reads = []
        calls = []
        all_read = asyncio.Event()
        release_model = asyncio.Event()

        async def parse(item):
            reads.append(item["id"])
            if len(reads) == 6:
                all_read.set()
            return [{"locator": "段落 1", "text": "营业执照"}]

        async def extract(model, type_id, blocks):
            calls.append(type_id)
            await release_model.wait()
            return type_id, [], False

        monkeypatch.setattr(credit_workflow, "extract_material_fields", extract)
        context = SimpleNamespace(
            resources=SimpleNamespace(parse_diligence=parse),
            stage=lambda _: None,
            model=object(),
            model_slots=asyncio.Semaphore(2),
        )

        def run(prefix):
            files = [
                {"id": f"{prefix}{i}", "file_name": "合成件", "type_id": "M03", "type_manual": True}
                for i in range(3)
            ]
            state = {"input": ({}, files, {item["id"] for item in files}, None)}
            return credit_workflow.recognize(state, SimpleNamespace(context=context))

        running = asyncio.gather(run("a"), run("b"))
        try:
            await asyncio.wait_for(all_read.wait(), 1)
            assert len(calls) == 2
        finally:
            release_model.set()
            await running
        assert len(calls) == 6

    asyncio.run(verify(), loop_factory=asyncio.SelectorEventLoop)


def test_unlinked_identity_does_not_block_a_draft_with_matching_company_evidence():
    licence = material("M03", f"营业执照\n名称：{COMPANY}\n统一社会信用代码：91310000MA1234567A")
    identity = material("M05", "居民身份证\n姓名：张合成\n公民身份号码：110101199001010017")
    result = assessment([licence, identity])
    assert any(
        issue["code"] == "SUBJECT_UNVERIFIED" and issue.get("material_id") == "M05"
        for issue in result["issues"]
    )


def test_identity_ocr_extracts_inline_name_and_number_without_colons():
    from app.agents.due_diligence.credit import extract_evidence, field_candidates

    lines = ["姓 名张合成", "出生1990年1月1日", "公民身份号码 110101 199001010017"]
    blocks = [
        {"locator": f"图 1 OCR 行 {index}", "text": line, "quality": "ocr"}
        for index, line in enumerate(lines, 1)
    ]
    evidence = extract_evidence("synthetic-id", "M05", blocks)
    assert [(row["source_field"], row["field_key"], row["value"]) for row in evidence] == [
        ("姓名", "", "张合成"),
        ("公民身份号码", "身份证号", "110101199001010017"),
    ]
    assert [(row["locator"], row["text"]) for row in evidence] == [
        ("图 1 OCR 行 1", lines[0]),
        ("图 1 OCR 行 3", lines[2]),
    ]
    assert all(row["subject"] == "张合成" and row["quality"] == "ocr" for row in evidence)
    assert not field_candidates(evidence, company_name=COMPANY)
    assert not extract_evidence("other-material", "M03", blocks)


def test_identity_ocr_ignores_unlabelled_numbers_and_invalid_values():
    from app.agents.due_diligence.credit import extract_evidence

    blocks = [
        {"locator": f"图 1 OCR 行 {index}", "text": line, "quality": "ocr"}
        for index, line in enumerate(
            ["姓名", "张合成", "110101199001010017", "证件号码123456", "姓名19900101"], 1
        )
    ]
    assert not extract_evidence("synthetic-id", "M05", blocks)


def test_governance_finance_and_public_risk_required_for_formal_only():
    licence = material("M03", f"营业执照\n名称：{COMPANY}\n统一社会信用代码：91310000MA1234567A")
    partial = assessment([licence])
    assert any("司法" in i["message"] for i in partial["issues"])
    materials = [
        licence,
        material("M04", f"公司章程\n公司名称：{COMPANY}\n实际控制人：张合成\n股东名称：张合成"),
        material("M05", "居民身份证\n姓名：张合成\n公民身份号码：110101199001010017"),
        material(
            "M31",
            f"贷款申请书\n客户名称：{COMPANY}\n申请金额：25万元\n期限：12个月\n用途：采购原材料\n利率：3.20%",
        ),
        material("M39", f"财务报表\n企业名称：{COMPANY}\n报表期间：2025年\n营业收入：36.00万元"),
        material(
            "M21", f"企业征信报告\n主体名称：{COMPANY}\n报告日期：2025-06-30\n征信结论：无逾期记录"
        ),
        material(
            "M49",
            f"司法查询回执\n查询主体：{COMPANY}\n查询日期：2025-06-30\n查询范围：全国执行记录\n查询结果：未查询到执行记录",
        ),
    ]
    assert assessment(materials, confirmed=False)["issues"]
    complete = assessment(materials)
    assert not any(i["blocking"] for i in complete["issues"])

    mismatch = assessment([*materials, material("M35", "企业名称：另一测试有限公司")])
    assert any(i["code"] == "SUBJECT_MISMATCH" for i in mismatch["issues"])
    assert assessment(
        [*materials[:-1], material("M49", f"查询主体：{COMPANY}\n查询结果：暂无数据")]
    )["issues"]


def test_utility_records_and_operating_invoices_support_distinct_checks():
    electric = f"电费账单\n用电户名：{COMPANY}\n计费期间：2026年1月\n用电量：1200千瓦时"
    water = f"水费账单\n用水户名：{COMPANY}\n计费期间：2026年1月\n用水量：18立方米"
    invoice = f"销售发票\n经营主体：{COMPANY}\n统计期间：2026年1月\n金额：3600元"
    examples = [("M67", electric), ("M68", water), ("M69", invoice)]
    utility_only = [material(kind, text) for kind, text in examples[:2]]
    mixed = [*utility_only, material("M69", invoice)]
    assert any(issue["code"] == "MISSING_FINANCIAL" for issue in assessment(utility_only)["issues"])
    assert all(issue["code"] != "MISSING_FINANCIAL" for issue in assessment(mixed)["issues"])


def test_manual_edit_rechecks_field_and_matching_source():
    from app.agents.due_diligence.credit import validate_review_value

    evidence = material("M31", "贷款申请书\n申请金额：25万元\n期限：12个月")["evidence"]
    amount = next(e for e in evidence if e["field_key"] == "申请授信额度")
    assert validate_review_value("申请授信额度", "25万元", [amount["id"]], evidence)
    assert not validate_review_value("申请授信额度", "250万元", [amount["id"]], evidence)
    assert not validate_review_value("利率_借款人申请", "25%", [amount["id"]], evidence)


def test_confirmed_candidate_does_not_leave_its_unused_ocr_source_pending():
    from app.agents.due_diligence.credit import assess_case, extract_evidence, field_candidates

    key = "统一社会信用代码"
    licence = material("M03", f"营业执照\n名称：{COMPANY}\n{key}：91310000MA1234567A")
    scan = {
        **licence,
        "id": "scan",
        "evidence": extract_evidence(
            "scan",
            "M03",
            [
                {
                    "locator": "第 1 页 OCR",
                    "text": f"统一社会信用代码：91310000MA1234567B\n名称：{COMPANY}",
                    "quality": "ocr",
                }
            ],
        ),
    }
    fields = {
        item["field_key"]: item for item in field_candidates(licence["evidence"] + scan["evidence"])
    }
    assert fields[key]["source"] == "conflict"
    case = {"company_name": COMPANY, "amount_wan": Decimal("25")}
    assert any(
        issue["code"] == "OCR_REVIEW_REQUIRED"
        for issue in assess_case(case, [licence, scan], fields)["issues"]
    )
    for item in field_candidates(licence["evidence"]):
        fields[item["field_key"]] = {**item, "confirmed": True, "source": "manual"}
    assert all(
        issue["code"] not in {"FIELD_CONFLICT", "OCR_REVIEW_REQUIRED"}
        for issue in assess_case(case, [licence, scan], fields)["issues"]
    )


def test_confirmed_field_is_distinct_from_missing_formal_report_support():
    key = "借款人征信情况及不良记录"
    report = material("M21", f"企业征信报告\n主体名称：{COMPANY}\n征信结论：无逾期记录")
    result = assessment([report])
    # General field review cannot certify credit. The subject workflow owns this check.
    assert not any(issue.get("field_key") == key for issue in result["issues"])
    assert report["evidence"][0]["credit"]["issued"] == ""
    assert not report["evidence"][0]["field_key"]


def test_financial_identity_conflict_is_period_and_unit_aware():
    rows = material(
        "M39",
        f"企业名称：{COMPANY}\n报表期间：2025年\n资产总计：35万元\n负债合计：12万元\n所有者权益合计：25万元",
    )
    assert any(i["code"] == "BALANCE_MISMATCH" for i in assessment([rows])["issues"])


def test_workbook_financial_columns_require_time_unit_and_matching_subject():
    from app.agents.due_diligence.credit import (
        extract_evidence,
        field_candidates,
        validate_review_value,
    )

    blocks = [
        {"locator": "利润!A1:B1", "text": f"企业名称\t{COMPANY}"},
        {"locator": "利润!A2:B2", "text": "单位\t万元"},
        {"locator": "利润!A3:C3", "text": "报表项目\t2025年\t2024年"},
        {"locator": "利润!A4:C4", "text": "营业收入\t36.00\t29.00"},
    ]
    evidence = extract_evidence("synthetic", "M39", blocks)
    fields = {f["field_key"]: f for f in field_candidates(evidence)}
    assert fields["营业收入（本期）"]["value"] == "36.00万元"
    assert fields["营业收入（上期）"]["value"] == "29.00万元"
    assert not validate_review_value(
        "营业收入（本期）", "29.00万元", fields["营业收入（上期）"]["evidence_ids"], evidence
    )
    assert not field_candidates(evidence, company_name="其他有限公司")


def test_financial_evidence_never_crosses_a_sheet_with_the_same_row_number():
    from app.agents.due_diligence.credit import extract_evidence, field_candidates

    blocks = [
        {"locator": "表一!A1", "text": "单位：元"},
        {"locator": "表一!A2:B2", "text": "报表项目\t2024年"},
        {"locator": "表二!A3:B3", "text": "营业收入\t10"},
    ]
    assert not field_candidates(extract_evidence("synthetic", "M39", blocks))


def test_financial_sheet_matches_printed_income_statement_labels():
    from app.agents.due_diligence.credit import extract_evidence, field_candidates

    blocks = [
        {"locator": f"利润!A{i}:B{i}", "text": row}
        for i, row in enumerate(
            [
                f"企业名称\t{COMPANY}",
                "单位\t元",
                "项目\t2025年",
                "减：营业成本\t38000",
                "三、营业利润\t9200",
            ],
            1,
        )
    ]
    fields = field_candidates(extract_evidence("synthetic", "M39", blocks), company_name=COMPANY)
    assert {f["field_key"]: f["value"] for f in fields} == {
        "营业成本（本期）": "38000元",
        "营业利润（本期）": "9200元",
    }
