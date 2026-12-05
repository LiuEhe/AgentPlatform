from decimal import Decimal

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
        {"company_name": COMPANY, "amount_wan": Decimal("25"), "template_code": "template2"},
        materials,
        fields,
    )


def test_authorization_and_misleading_filename_do_not_prove_credit_result():
    from app.agents.due_diligence.credit import classify_material

    blocks = [{"locator": "段落 1", "text": "征信查询授权书\n授权查询企业征信报告"}]
    assert classify_material(blocks, "征信报告.pdf") == "M32"
    assert classify_material([{"text": "本页模糊", "locator": "图 1"}], "营业执照.jpg") == "M99"
    assert classify_material([{"text": "民事判决书", "locator": "段落 2"}], "") == "M61"
    doc = material("M32", "授权查询企业征信报告\n征信结论：无逾期")
    assert not any(e["field_key"] == "借款人征信情况及不良记录" for e in doc["evidence"])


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
    assert partial["draft_ready"] and not partial["formal_ready"]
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
    assert not assessment(materials, confirmed=False)["formal_ready"]
    complete = assessment(materials)
    assert complete["formal_ready"], complete["issues"]
    assert not assessment([*materials, material("M35", "企业名称：另一测试有限公司")])[
        "draft_ready"
    ]
    assert not assessment(
        [*materials[:-1], material("M49", f"查询主体：{COMPANY}\n查询结果：暂无数据")]
    )["formal_ready"]


def test_manual_edit_rechecks_field_and_matching_source():
    from app.agents.due_diligence.credit import validate_review_value

    evidence = material("M31", "贷款申请书\n申请金额：25万元\n期限：12个月")["evidence"]
    amount = next(e for e in evidence if e["field_key"] == "申请授信额度")
    assert validate_review_value("申请授信额度", "25万元", [amount["id"]], evidence)
    assert not validate_review_value("申请授信额度", "250万元", [amount["id"]], evidence)
    assert not validate_review_value("利率_借款人申请", "25%", [amount["id"]], evidence)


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
    fields = {f["field_key"]: f for f in field_candidates(evidence, template_code="puhui")}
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
