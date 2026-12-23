import json

from ....nodes.disclosure import call_material_model
from ....nodes.narrative import Commentary, verified_text
from ..prompts import INTERPRET
from ..schemas import signature


async def interpret(tax, context):
    if context.model is None or tax["text"] or not tax["selection"]["subject_ids"]:
        return
    metrics = {}
    selection = tax["selection"]
    if len(selection["subject_ids"]) == 1:
        for m in tax["indicators"]:
            if m["subject_id"] not in selection["subject_ids"] or m["end"][:4] != str(
                selection["year"]
            ):
                continue
            ref = "m" + signature(m)[:12]
            metrics[ref] = dict(
                id=ref,
                period=m["start"] + " 至 " + m["end"],
                label=m["category"] + m["label"],
                value=m["value"],
                unit=m["unit"],
            )
            if len(metrics) >= 20:
                break
    for key, label in (("gross", "入库合计"), ("refund", "退税合计"), ("net", "实缴净额")):
        if tax["amount"] is None:
            break
        ref = "m" + signature([tax["signature"], key])[:12]
        metrics[ref] = dict(
            id=ref, period=str(tax["selection"]["year"]), label=label, value=tax[key], unit="元"
        )
    if not metrics:
        return
    payload = dict(metrics=list(metrics.values()), partial=bool(tax["missing"]), basis=tax["label"])
    try:
        async with context.model_slots:
            answer = await call_material_model(
                context.model, Commentary, INTERPRET, json.dumps(payload, ensure_ascii=False)
            )
        for p in Commentary.model_validate(answer).paragraphs:
            if p.chapter == "税务分析" and (text := verified_text(p.text, metrics)):
                tax.update(text=text, stale=False, model_error=False)
                return
    except Exception:
        pass
    tax["model_error"] = True
