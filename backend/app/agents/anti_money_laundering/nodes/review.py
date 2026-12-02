"""按授权证据和待审核事项约束洗钱嫌疑研判。"""

import json
import re
import unicodedata
from collections import defaultdict

from langgraph.runtime import Runtime

from app.agents.anti_money_laundering.config import MAX_MODEL_MATERIAL_CHARS
from app.agents.anti_money_laundering.graph.state import AmlAssessmentContext, AmlAssessmentState
from app.agents.anti_money_laundering.nodes.transactions import customer_key
from app.agents.anti_money_laundering.prompts import AML_ASSESSMENT_PROMPT
from app.agents.anti_money_laundering.schemas import Finding, SuspicionReview
from app.core.errors import AppError
from app.nodes.llm.prompts import invoke_prompt

ACCOUNT_FIELD = re.compile(
    r"(?:^|[|。；])[\t ]*(?:调查主体账号|主账户(?:账号)?|开户账号|银行账号|"
    r"账户号码|账号(?:或卡号)?)\s*[:：]?\s*\|?\s*([0-9][0-9 \t]*)", re.MULTILINE,
)
BLOCKING_GAP = re.compile(r"(?:主账户|开户账号|客户身份|调查主体|调查期间|交易余额)"
                          r"[^。；]{0,30}(?:待核|无法核|无法确认|缺失|不一致)")
NAME_FIELD = re.compile(
    r"(?:^|[|。；])[\t ]*(?:客户姓名|客户名称|姓名|户名)\s*[:：]?\s*\|?\s*([^\n|。；,，]+)",
    re.MULTILINE,
)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _fold(text: str) -> str:
    return _compact(unicodedata.normalize("NFKC", text))


def _account_values(text: str) -> set[str]:
    return {_compact(match[1]) for match in ACCOUNT_FIELD.finditer(text)}


def _account_confirmed(state: AmlAssessmentState, reported: set[str]) -> bool:
    request = state["request"]
    target = request.scope.account
    sources = state["evidence"].values()
    primary = [item for item in sources if item.source_id == request.diligence.ref.id]
    trusted = set().union(*(_account_values(item.quote) for item in primary if not item.ocr))
    if trusted:
        return trusted == {target} and not (reported - {target})
    scanned = [item for item in primary if item.ocr]
    if not scanned:
        return False
    scanned_accounts = set().union(*(_account_values(item.quote) for item in scanned))
    if scanned_accounts == {target} and not (reported - {target}):
        return True
    names = {_fold(row.account_name) for row in state["ledger"].rows if row.account_name}
    if len(names) != 1:
        return False
    name = next(iter(names))
    if not any(name in _fold(item.quote) for item in scanned):
        return False
    supporting = defaultdict(list)
    for item in sources:
        if (
            item.kind in {"docx", "pdf"} and not item.ocr
            and item.source_id != request.diligence.ref.id
        ):
            supporting[item.source_id].append(item.quote)
    return any(
        set().union(*map(_account_values, texts)) == {target}
        and any(name in _fold(text) for text in texts)
        for texts in supporting.values()
    )


def _invalid() -> AppError:
    return AppError("AGENT_OUTPUT_INVALID", "反洗钱研判的事实或证据引用无效", 502)


def verify_evidence(state: AmlAssessmentState) -> AmlAssessmentState:
    request = state["request"]
    ledger = state["ledger"]
    evidence = state["evidence"]
    gaps = list(state["gaps"])
    findings = list(ledger.findings)
    facts = {}
    accounts = set()
    if not ledger.issues and not gaps:
        for fact in state["facts"]:
            source = evidence.get(fact.evidence_id)
            if (
                source is None or source.kind == "xlsx"
                or not _compact(fact.quote)
                or _compact(fact.quote) not in _compact(source.quote)
            ):
                continue
            if fact.category == "account" and source.source_id == request.diligence.ref.id:
                token = _compact(fact.value)
                if token not in _compact(fact.quote) or token not in _account_values(source.quote):
                    continue
                accounts.add(token)
            if source.kind == "user_message" and fact.category != "audit_opinion":
                continue
            if source.kind in {"pdf", "docx"} and source.source_id != request.diligence.ref.id:
                if fact.category in {"account", "identity"}:
                    continue
            key = (fact.category, fact.evidence_id, _compact(fact.quote))
            facts[key] = fact
        if not _account_confirmed(state, accounts):
            gaps.append("尽调材料的主账户与流水无法交叉核对")
        if request.scope.customer_name:
            names = {
                customer_key(match[1])
                for source in evidence.values() if source.source_id == request.diligence.ref.id
                for match in NAME_FIELD.finditer(source.quote)
            }
            if customer_key(request.scope.customer_name) not in names:
                gaps.append("尽调表的客户姓名无法与流水户名交叉核对")
        for fact in facts.values():
            if fact.category == "gap" and BLOCKING_GAP.search(_compact(fact.quote)):
                gaps.append("材料显示主体、范围或账户关键事实待核实")
            if fact.category == "concern":
                findings.append(Finding(
                    id=f"F{len(findings) + 1}", text=fact.quote, evidence_ids=(fact.evidence_id,),
                ))
    return {"findings": tuple(findings), "facts": tuple(facts.values()), "gaps": tuple(gaps)}


def _input(state: AmlAssessmentState) -> str:
    evidence = state["evidence"]
    ledger = state["ledger"]
    findings = []
    for item in state["findings"]:
        refs = item.evidence_ids
        if len(refs) > 4:
            refs = (*refs[:2], *refs[-2:])
        findings.append({
            "id": item.id, "text": item.text[:240], "signal": item.signal, "evidence_ids": refs,
        })
    used = {id_ for item in findings for id_ in item["evidence_ids"]}
    material = {
        "coverage": {"transactions": len(ledger.rows)},
        "fund_sources": [
            item.model_dump(exclude={"evidence_ids"}) for item in ledger.fund_sources[:5]
        ],
        "fund_destinations": [
            item.model_dump(exclude={"evidence_ids"}) for item in ledger.fund_destinations[:5]
        ],
        "findings": findings,
        "facts": [
            {"category": fact.category, "evidence_id": fact.evidence_id,
             "quote": fact.quote[:220], "value": fact.value[:120]}
            for fact in state["facts"] if fact.category not in {"account", "identity"}
        ],
        "evidence": [
            {"id": source.id, "location": source.location, "summary": source.quote}
            for source in evidence.values() if source.id in used and source.kind == "xlsx"
        ],
    }
    return json.dumps(material, ensure_ascii=False, separators=(",", ":"))


async def assess_suspicion(
    state: AmlAssessmentState, runtime: Runtime[AmlAssessmentContext],
) -> AmlAssessmentState:
    material = _input(state)
    if len(material) > MAX_MODEL_MATERIAL_CHARS:
        return {"gaps": (*state["gaps"], "待审核事项证据超过本轮研判额度")}
    try:
        output = await invoke_prompt(
            runtime.context.model, AML_ASSESSMENT_PROMPT, {"material": material},
            output_schema=SuspicionReview, max_input_chars=20_000,
        )
        review = SuspicionReview.model_validate(output)
    except (ValueError, TypeError) as exc:
        raise _invalid() from exc
    findings = {item.id: item for item in state["findings"]}
    evidence = state["evidence"]
    explanations = {
        fact.evidence_id for fact in state["facts"]
        if fact.category == "explanation" and not evidence[fact.evidence_id].ocr
    }
    seen = set()
    unresolved = False
    supported_concern = False
    for item in review.items:
        finding = findings.get(item.finding_id)
        refs = set(item.evidence_ids)
        if (
            finding is None or item.finding_id in seen
            or refs - evidence.keys() or refs - {
                *finding.evidence_ids, *(fact.evidence_id for fact in state["facts"])
            }
        ):
            raise _invalid()
        seen.add(item.finding_id)
        relevant = refs.intersection(finding.evidence_ids)
        if item.disposition != "explained" or not relevant or not (refs & explanations):
            unresolved = True
        if item.disposition == "unexplained" and any(
            evidence[ref].kind == "xlsx" for ref in relevant
        ):
            supported_concern = True
    if review.verdict == "suspected" and not supported_concern:
        return {"gaps": (*state["gaps"], "缺少能够支撑洗钱疑点的交易证据")}
    known_gaps = any(fact.category == "gap" for fact in state["facts"])
    if review.verdict == "no_clear_suspicion" and (
        unresolved or seen != findings.keys() or known_gaps
    ):
        return {"gaps": (*state["gaps"], "存在尚未逐项核验或缺少凭证的审核事项")}
    return {"review": review}
