import asyncio
import json


def test_model_only_receives_typed_facts_and_opaque_ids():
    from app.agents.due_diligence.credit import extract_evidence
    from app.agents.due_diligence.nodes.disclosure import suggest_fields

    source = extract_evidence(
        "private-file-id",
        "M31",
        [
            {
                "locator": "C:/个人/合成企业.docx",
                "text": "贷款申请书\n申请人名称：合成有限公司\n联系电话：13800138000\n"
                "地址：测试街1号\n实际控制人：张合成\n申请金额：25万元\n期限：12个月",
            }
        ],
    )
    calls = []

    class Probe:
        def with_structured_output(self, schema, **kwargs):
            return self

        async def ainvoke(self, messages, config=None):
            terms = json.loads(messages[-1][1])
            calls.append((messages, config))
            return {
                "candidates": [
                    terms[0],
                    {**terms[0], "evidence_id": "invented"},
                    {**terms[0], "value": "99万元"},
                    {**terms[0], "period": "2017"},
                ]
            }

    result = asyncio.run(suggest_fields(Probe(), source))
    payload = json.dumps(calls, ensure_ascii=False)
    for secret in (
        "C:/个人",
        ".docx",
        "合成有限公司",
        "13800138000",
        "测试街",
        "张合成",
        "private-file-id",
    ):
        assert secret not in payload
    assert calls and len(result) == 1 and result[0]["evidence_ids"][0] in {e["id"] for e in source}
    assert calls[0][1]["callbacks"] == []
