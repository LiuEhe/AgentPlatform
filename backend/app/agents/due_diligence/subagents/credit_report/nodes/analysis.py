from collections import Counter
from datetime import date
from decimal import Decimal

from ..calculations.metrics import scan
from ..calculations.reconcile import check
from ..calculations.report import project
from ..extraction.pages import rows
from ..schemas import SLOTS, fmt, key
from .subjects import groups

DEFAULTS = {
    "enterprise_days": 0,
    "personal_days": 0,
    "queries": 0,
    "institutions": 0,
    "window": 90,
    "concentration": 0,
    "tolerance_cents": 0,
}
KINDS = (
    "accounts",
    "months",
    "grid",
    "guarantees",
    "inquiries",
    "risks",
    "evidence",
    "checks",
    "reports",
)


def choice(reports, selected):
    valid = [r for _, r in reports if r["issued"] and r["issued"] <= date.today().isoformat()]
    if not valid:
        return None, False
    newest = max(r["issued"] for r in valid)
    peers = [r for r in valid if r["issued"] == newest]
    if selected and selected["versions"] == key(sorted(r["id"] for r in valid)):
        picked = next((r for r in valid if r["id"] == selected["id"]), None)
        if picked:
            return picked, False
    replaced = {r["replaces"] for r in peers if r["replaces"] and r["replaces"] != r["number"]}
    live = [r for r in peers if not r["number"] or r["number"] not in replaced]
    return (live or peers)[0], len(live) != 1


def analyze(p, decisions, finance, flow, policy):
    sid = p["id"]
    reports = p["reports"]
    available = p["authorized"]
    chosen, conflict = choice(reports, decisions.get("selected", {}).get(sid))
    title = p["name"]
    reason = (
        "主体身份或材料冲突"
        if p["conflict"]
        else "待核实主体"
        if not p["bound"]
        else "授权已撤销"
        if p["auth"].get("revoked")
        else "授权待核实或已失效"
        if not available
        else "报告出具日缺失或不合法"
        if not chosen
        else ""
    )
    view = dict(
        id=sid,
        name=title,
        roles=p["roles"],
        person=p["person"],
        bound=p["bound"],
        conflict=p["conflict"],
        authorized=available,
        reason=reason,
        eligible=False,
        metrics={},
        warnings=[],
        items=[],
        accounts=[],
        guarantees=[],
        confirmed=False,
        stale=False,
        section="",
        reports=[],
        choices=[r["id"] for r in p["options"]],
        version_conflict=conflict,
        external=available and p["auth"].get("external", False),
    )
    detail = {k: [] for k in KINDS}
    valid_ids = sorted(
        r["id"] for _, r in reports if r["issued"] and r["issued"] <= date.today().isoformat()
    )
    view["versions"] = key(valid_ids)
    snapshots = {}
    for m, r in sorted(reports, key=lambda pair: pair[1]["issued"], reverse=True):
        rid = r["id"]
        item = dict(
            id=rid,
            material_id=str(m["id"]),
            issued=r["issued"],
            as_of=r["as_of"],
            warnings=r["warnings"],
            selected=bool(chosen and not conflict and rid == chosen["id"]),
        )
        view["reports"].append(item)
        if not available or rid not in valid_ids:
            continue
        source = list(rows(m.get("blocks", []), rid))
        if r.get("model_basis") == key(p["auth"]):
            source.extend(r.get("model_rows", []))
            item["processing"] = r.get("processing", [])
        data = scan(r, source, decisions.get("edits", {}), policy)
        snapshots[rid] = data
        item["balance"] = data["metrics"]["balance"]
        item["limit"] = data["metrics"]["limit"]
        item["institutions"] = data["metrics"]["institutions"]
        for k, entries in data["lists"].items():
            if k in detail and k != "risks":
                detail[k].extend({**e, "report_id": rid} for e in entries)
    detail["reports"] = view["reports"]
    if reason:
        return view, detail
    rid = chosen["id"]
    current = snapshots[rid]
    view.update(
        report_id=rid,
        issued=chosen["issued"],
        as_of=chosen["as_of"],
        warnings=current["warnings"][:],
    )
    data = current["lists"]
    metrics = current["metrics"].copy()
    risks = data["risks"][:]
    if conflict:
        peers = [snapshots[r["id"]] for _, r in reports if r["issued"] == chosen["issued"]]
        for field in metrics:
            if any(q["metrics"][field] != metrics[field] for q in peers):
                metrics[field] = None
        view["reason"] = "同日版本待选择，冲突项暂不采用"
        view["warnings"].append(view["reason"])
        view["metrics"] = metrics
        view["report_id"] = None
        return view, detail
    days = policy["personal_days" if p["person"] else "enterprise_days"]
    overdue = (
        max(0, (date.today() - date.fromisoformat(chosen["issued"])).days - days) if days else 0
    )
    basis = key(rid, days, p["auth"])
    expired = bool(overdue and decisions.get("accepted", {}).get(rid) != basis)
    if overdue:
        view["warnings"].append(f"适用期限 {days} 天，超期 {overdue} 天")
    if expired:
        view["reason"] = "报告已超期，待确认采用"
    view.update(
        eligible=not expired,
        expired=expired,
        expiry_basis=basis,
        metrics=metrics,
        accounts=data["accounts"],
        guarantees=data["guarantees"],
    )
    for v in view["reports"]:
        if v["issued"] >= chosen["issued"] or not v.get("balance") or not metrics["balance"]:
            continue
        if not v["as_of"] or not chosen["as_of"] or v["as_of"] >= chosen["as_of"]:
            continue
        old = Decimal(v["balance"])
        delta = Decimal(metrics["balance"]) - old
        v.update(change=fmt(delta), rate=fmt(delta * 100 / old) if old else None)
    if not p["person"]:
        verified = check(finance, flow, chosen, current, decisions.get("payments", {}))
        detail["checks"].append(verified)
        view["check"] = {k: v for k, v in verified.items() if k != "changes"}
        tolerance = policy["tolerance_cents"]
        if (
            verified.get("difference")
            and tolerance
            and abs(Decimal(verified["difference"])) * 100 > tolerance
        ):
            risks.append(
                dict(
                    id=key(rid, verified),
                    rule="V01",
                    label="借款余额差额 " + verified["difference"] + " 元，待核实",
                    severity="medium",
                    evidence_ids=[a["id"] for a in data["accounts"]],
                )
            )
    for v in view["reports"]:
        if (
            v["issued"] < chosen["issued"]
            and v.get("limit")
            and metrics["limit"]
            and v.get("change") is not None
        ):
            if v["limit"] != metrics["limit"]:
                risks.append(
                    dict(
                        id=key("I01", rid, v["id"]),
                        rule="I01",
                        severity="info",
                        label=f"授信额度由 {v['limit']} 元变为 {metrics['limit']} 元",
                        evidence_ids=[a["id"] for a in data["accounts"]],
                    )
                )
            break
    for risk in risks:
        fid = risk["id"]
        version = key(
            sid,
            rid,
            risk,
            p["roles"],
            p["auth"],
            {
                k: policy[k]
                for k in {
                    "M02": ("institutions", "queries", "window"),
                    "M03": ("concentration",),
                    "V01": ("tolerance_cents",),
                }.get(risk["rule"], ())
            },
            [decisions.get("edits", {}).get(eid, {}) for eid in risk["evidence_ids"]],
        )
        saved = decisions.get("reviews", {}).get(fid, {})
        ok = saved.get("basis_version") == version
        view["items"].append(
            dict(
                **risk,
                basis_version=version,
                state="info" if risk["severity"] == "info" else "confirmed" if ok else "pending",
                opinion=saved.get("opinion", "") if ok else "",
            )
        )
    detail["risks"] = view["items"]
    view["pending"] = dict(Counter(r["severity"] for r in view["items"] if r["state"] == "pending"))
    decision = decisions.get("sections", {}).get(sid, {})
    view["basis_version"] = key(
        sid,
        rid,
        p["roles"],
        p["auth"],
        metrics,
        detail["checks"],
        view["items"],
        view["warnings"],
        data["evidence"],
    )
    view["section"] = "。".join(
        [f"报告出具日 {chosen['issued']}", *[r["label"] for r in view["items"]], *view["warnings"]]
    )
    view["confirmed"] = decision.get("basis_version") == view["basis_version"] and not expired
    view["stale"] = bool(decision and not view["confirmed"])
    if view["confirmed"]:
        view["section"] = decision["text"]
    elif view["stale"]:
        view["prior_section"] = decision["text"]
    return view, detail


def recalculate(result, materials, previous, finance, flow):
    company = result["subject_key"]
    result["credit_decisions"] = previous.get("credit_decisions", {})
    decisions = result["credit_decisions"].get(company, {})
    policy = DEFAULTS | decisions.get("policy", {})
    people, files = groups(materials, company, decisions)
    # The bank UI redacts long serials. Match against the original evidence
    # transiently and keep both raw serials and PII out of the case projection.
    serials = {
        e["id"]: e["detail"].get("number", "")
        for e in result["evidence"]
        if e.get("type_id") == "M11" and e.get("detail")
    }
    if people and serials:
        flow = {
            **flow,
            "transactions": [
                {**t, "number": serials.get(t["id"], t["number"])} for t in flow["transactions"]
            ],
        }
    detail = {}
    subjects = []
    for sid, p in people.items():
        view, detail[sid] = analyze(p, decisions, finance, flow, policy)
        subjects.append(view)
    projection = project(subjects)
    # A manual slot may refer to a specific person or report. Keep it out of
    # unrelated overrides so changing the applicant cannot reintroduce it.
    slot_versions = {}
    for slot in SLOTS:
        relevant = [v for v in subjects if slot in project([v])["slots"]]
        slot_versions[slot] = key(company, slot, [(v["id"], v["basis_version"]) for v in relevant])
    stale_slots = []
    for slot, edit in decisions.get("manual_slots", {}).items():
        if slot_versions.get(slot) == edit["version"]:
            result.setdefault("scope_overrides", {})[slot] = edit["value"]
            if slot in projection["slots"]:
                projection["notes"].append(slot + "已人工修改，请对照征信分析核实")
        else:
            stale_slots.append(slot)
            projection["notes"].append(slot + "的人工内容依据已变，暂未采用")
    if any(k in projection["slots"] for k in decisions.get("manual_slots", {})):
        for v in subjects:
            if v["eligible"]:
                projection["notes"].extend(v["warnings"])
                projection["notes"].extend(
                    "【待复核】" + i["label"] for i in v["items"] if i["state"] == "pending"
                )
        projection["notes"] = list(dict.fromkeys(projection["notes"]))
    counts = Counter()
    for v in subjects:
        counts.update(v.get("pending", {}))
        for k in ("accounts", "guarantees", "items"):
            v.pop(k)
        cached = previous.get("modules", {}).get("credit_report", {}).get("subjects", [])
        prior = next(
            (
                x
                for x in cached
                if x.get("basis_version") and x["basis_version"] == v.get("basis_version")
            ),
            None,
        )
        if prior and prior.get("evaluation"):
            v["evaluation"] = prior["evaluation"]
    # Keep the enterprise identifier server-side for the same authorized snapshot.
    for subject in subjects:
        if subject["eligible"] and subject["authorized"] and not subject["person"]:
            sid = subject["id"]
            detail[sid]["enterprise_code"] = people[sid]["identity"]
    result["credit_detail"] = detail
    result["modules"]["credit_report"] = dict(
        subjects=subjects,
        policy=policy,
        slot_versions=slot_versions,
        stale_slots=stale_slots,
        risk_counts=dict(counts),
        status="empty"
        if not subjects
        else "partial"
        if any(not s["eligible"] or s["warnings"] for s in subjects)
        else "ready",
        authorizations=[
            dict(id=r["id"], material_id=r["material_id"], fields=r["authorization"])
            for r in files.values()
        ],
        **projection,
    )
    if not any(not x["person"] and x["eligible"] for x in subjects):
        result["issues"].append(
            dict(
                code="MISSING_CREDIT",
                message="请核实申请企业的征信报告和授权。",
                blocking=True,
                label="征信及负债风险",
            )
        )
