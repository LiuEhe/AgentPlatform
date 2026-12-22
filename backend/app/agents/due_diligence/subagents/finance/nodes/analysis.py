"""One deterministic path for graph execution, saved edits and report rendering."""

import hashlib
import json
from collections import defaultdict

from ...contracts import ModuleResult
from ..calculations.checks import checks
from ..calculations.inputs import collect
from ..calculations.metrics import financial
from ..schemas import DISCLOSURES, FINANCIAL, FLOW_ITEMS, MODULES, STATEMENTS, TYPES


class FinanceResult(ModuleResult):
    scopes: dict
    report_scope: str | None
    unassigned: list[str]
    unbound_edits: dict


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def module_index(label):
    if "增长率" in label or label in {"营业收入增减额", "净利润增减额"}:
        return 5
    if "周转" in label:
        return 4
    if label in FLOW_ITEMS or label.startswith("经营现金"):
        return 6
    if label in {"速动比率", "流动比率", "利息保障倍数"}:
        return 3
    if label in STATEMENTS["利润表"] or label in {"ROE", "ROA", "毛利率", "净利率"}:
        return 2
    if any(w in label for w in ("负债", "应付", "借款", "债券")):
        return 1
    return 0


def analyze_scope(scope, rows, decisions, prior, warnings):
    periods, cells, data = collect(scope, rows, decisions)
    sources = {r["id"]: r for r in rows}
    metrics = financial(data)
    for m in metrics:
        m.update(
            id="m" + fingerprint([scope, m["period"], m["label"]])[:12],
            scope=scope,
            version=1,
            module=MODULES[module_index(m["label"])],
        )
    risks, missing = checks(periods, cells, data, sources, metrics)
    disclosures = [r for r in rows if r["source_field"] in DISCLOSURES]
    for r in disclosures:
        if r["source_field"] in {
            "审计意见",
            "审计意见类型",
            "保留事项",
            "强调事项",
            "或有事项",
            "受限资产",
            "重述",
        }:
            risks.append(
                dict(
                    period=r["period"],
                    message=r["source_field"] + "：" + r["value"],
                    labels=[],
                    affected=[],
                    severity="提示",
                    difference=None,
                    action="核对披露范围和影响。",
                    evidence_ids=[r["id"]],
                )
            )
    findings = "；".join([*warnings, *[r["period"] + " " + r["message"] for r in risks]])
    if missing:
        findings += (
            ("。" if findings else "")
            + "请补充"
            + "、".join(missing)
            + "，相关指标仅按已披露资料评价。"
        )
    modules = []
    previous = {m["name"]: m for m in prior.get("modules", [])}
    for i, name in enumerate(MODULES):
        chosen = [
            m
            for m in metrics
            if m["value"] is not None
            and (
                m["module"] == name
                or i == 8
                and m["label"]
                in {"营业收入", "毛利率", "净利润", "资产负债率", "经营活动产生的现金流量净额"}
                or i == 7
                and any(m["label"] in r["affected"] for r in risks)
            )
        ]
        summary = "；".join(
            f"{m['period']} {m['label']} {m['value']}{m['unit']}" for m in chosen[:6]
        )
        if i >= 7:
            summary = "。".join(filter(None, [summary, findings]))
        if not summary:
            summary = "未发现可核验的差异。" if i == 7 else "现有资料不足，请补充相关科目。"
        signature = fingerprint([name, chosen, summary, risks if i >= 7 else []])
        before = previous.get(name, {})
        text = before.get("text", "") if before.get("signature") == signature else ""
        modules.append(
            dict(
                name=name,
                summary=summary,
                metric_ids=[m["id"] for m in chosen],
                text=text,
                signature=signature,
                stale=not text and bool(before.get("text") or before.get("stale")),
            )
        )
    return dict(
        periods=periods,
        cells=cells,
        metrics=metrics,
        risks=risks,
        missing=missing,
        modules=modules,
        disclosures=[r["id"] for r in disclosures],
        summary=modules[-1]["summary"],
        warnings=warnings,
        model_error=prior.get("model_error", False),
    )


def recalculate_finance(evidence, materials, previous) -> FinanceResult:
    decisions = previous["decisions"]
    prior = previous["prior"]
    groups = defaultdict(list)
    unassigned = []
    warnings = []
    active = [m for m in materials if m["included"] and m.get("type_id") in TYPES]
    for material in active:
        skipped = [b["locator"] for b in material.get("blocks", []) if b.get("finance_skipped")]
        if skipped:
            positions = "、".join(skipped[:4])
            warnings.append(
                f"{material['file_name']} {positions} 等 {len(skipped)} 处未获模型完整复核，"
                "保留本地提取结果。"
            )
        for b in material.get("blocks", []):
            if b.get("quality") == "partial":
                warnings.append(f"{material['file_name']} {b['locator']} 未能完整读取")
        if material.get("error") or not material.get("evidence"):
            warnings.append(material["file_name"] + " 尚未取得可核验的财务数据")
    for row in evidence:
        if row["type_id"] not in TYPES:
            continue
        if not row["reviewable"] or not row["field_key"] and row.get("statement"):
            unassigned.append(row["id"])
            continue
        if row["field_key"] in FINANCIAL or row["source_field"] in DISCLOSURES:
            scope = row["scope"]
            if scope == "未标明":
                scope += ":" + row["material_id"]
            groups[scope].append(row)
    if unassigned:
        warnings.append("部分证据的主体、币种、表种或期间待核实，未参与计算。")
    scopes = {}
    for scope, rows in groups.items():
        notes = list(warnings)
        if not any(row["field_key"] for row in rows):
            notes.append("未识别到正式报表金额，请补充三大报表。")
        if scope.startswith("未标明"):
            notes.append("口径待核实，仅使用本文件数据。")
        scopes[scope] = analyze_scope(
            scope, rows, decisions.get("values", {}), prior.get("scopes", {}).get(scope, {}), notes
        )
    selected = decisions.get("report_scope")
    available = [k for k, s in scopes.items() if s["periods"]]
    if not selected and len(available) == 1 and prior.get("report_scope") in {None, available[0]}:
        selected = available[0]
    if selected not in available:
        selected = None
    if not selected and available:
        warnings.append("请先选择报告采用的口径。")
    missing = [f"{k} {p}" for k, s in scopes.items() for p in s["missing"]]
    return FinanceResult(
        status="empty"
        if not active
        else "review"
        if warnings or missing or not available or any(v["risks"] for v in scopes.values())
        else "complete",
        report_scope=selected,
        scopes=scopes,
        unassigned=unassigned,
        unbound_edits={},
        warnings=warnings,
        missing=missing if available or not active else list(STATEMENTS),
    )
