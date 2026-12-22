import json

from app.agents.due_diligence.nodes.disclosure import call_material_model
from app.agents.due_diligence.nodes.narrative import Commentary, verified_text

from ..prompts import INTERPRET


async def interpret(finance, context):
    if context.model is None:
        return
    for name, scope in finance["scopes"].items():
        metrics = {
            m["id"]: {k: m[k] for k in ("id", "label", "value", "period", "unit")}
            for m in scope["metrics"]
            if m["value"] is not None
        }
        targets = {m["name"]: m for m in scope["modules"] if m["metric_ids"] and not m["text"]}
        if not targets:
            continue
        allowed = {k: {i: metrics[i] for i in m["metric_ids"][:24]} for k, m in targets.items()}
        payload = dict(
            scope=name.split(":")[0],
            modules=allowed,
            missing=scope["missing"][:20],
            risks=[r["message"][:180] for r in scope["risks"][:12]],
        )
        try:
            async with context.model_slots:
                reply = await call_material_model(
                    context.model, Commentary, INTERPRET, json.dumps(payload, ensure_ascii=False)
                )
            for p in Commentary.model_validate(reply).paragraphs:
                if p.chapter in targets and (text := verified_text(p.text, allowed[p.chapter])):
                    targets[p.chapter].update(text=text, stale=False)
            scope["model_error"] = any(not m["text"] for m in targets.values())
        except Exception:
            scope["model_error"] = True
