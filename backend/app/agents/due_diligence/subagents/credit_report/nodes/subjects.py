import re
from datetime import date

from ..extraction.pages import documents
from ..schemas import ROLES, key, mask, norm


def full_id(raw):
    return bool(re.fullmatch(r"[0-9a-z]{18}", norm(raw)))


def groups(materials, company, decisions):
    """Resolve only independent role and identity evidence. Never match by suffix."""
    roles = {}
    identities = {}
    codes = set()
    for m in materials:
        if not m.get("included", True) or m.get("status") not in {"complete", "review"}:
            continue
        entries = m.get("evidence", [])
        for e in entries:
            if norm(e.get("subject")) != company:
                continue
            label = e.get("source_field")
            if label == "统一社会信用代码" and full_id(e["value"]):
                codes.add(norm(e["value"]))
            role = {"法人代表": "法定代表人", "股东": "自然人股东", "股东名称": "自然人股东"}.get(
                label, label
            )
            if role in ROLES[1:]:
                roles.setdefault(norm(e["value"]), set()).add(role)
        if m.get("type_id") == "M05":
            names = {norm(e["value"]) for e in entries if e.get("source_field") == "姓名"}
            ids = {
                norm(e["value"])
                for e in entries
                if e.get("field_key") == "身份证号" and full_id(e["value"])
            }
            if len(names) == len(ids) == 1:
                identities.setdefault(names.pop(), set()).update(ids)
    docs = list(documents(materials))
    auth_files = {r["id"]: r for m, r in docs if m["type_id"] == "M32" and not r["mixed"]}
    people = {}
    for m, r in docs:
        if m["type_id"] != "M21":
            continue
        name = norm(r["name"])
        identity = r["identity"]
        binding = decisions.get("bindings", {}).get(r["id"], {})
        personal = r["person"]
        known = identities.get(name, set()) if personal else codes
        conflict = bool(full_id(identity) and known and identity not in known)
        if not personal and name and name != company:
            conflict = True
        allowed = not (r["mixed"] or conflict or not name)
        auto = bool(
            allowed
            and (
                not personal
                and name == company
                or personal
                and full_id(identity)
                and known == {identity}
                and roles.get(name)
            )
        )
        bound = allowed and (auto or bool(binding))
        if binding:
            personal = binding["personal"]
        sid = (
            key(company, "applicant")
            if bound and not personal
            else key(company, identity)
            if bound and full_id(identity)
            else key(company, binding.get("target") or r["id"])
        )
        if binding.get("target"):
            sid = binding["target"]
        assigned = binding.get("roles") or (
            sorted(roles.get(name, ())) if personal else ["申请企业"]
        )
        p = people.setdefault(
            sid,
            dict(
                id=sid,
                name=mask(r["name"]) if personal else r["name"] or "待核实",
                person=personal,
                roles=[],
                reports=[],
                bound=bound,
                conflict=not allowed,
                identity=identity,
                raw_name=name,
            ),
        )
        if (
            not allowed
            or p["person"] != personal
            or p["raw_name"]
            and name
            and p["raw_name"] != name
            or full_id(p["identity"])
            and full_id(identity)
            and identity != p["identity"]
        ):
            p.update(conflict=True, bound=False)
        if full_id(identity) and not full_id(p["identity"]):
            p["identity"] = identity
        p["roles"] = sorted(set(p["roles"] + assigned))
        p["reports"].append((m, r))
    for sid, p in people.items():
        a = decisions.get("auth", {}).get(sid, {})
        options = [
            r
            for r in auth_files.values()
            if (not r["name"] or norm(r["name"]) == p["raw_name"])
            and (
                not full_id(r["identity"])
                or not full_id(p["identity"])
                or r["identity"] == p["identity"]
            )
        ]
        p["options"] = options
        p["authorized"] = bool(
            p["bound"]
            and not p["conflict"]
            and a
            and not a.get("revoked")
            and a.get("identity") == key(p["raw_name"], p["identity"])
            and a["until"] >= date.today().isoformat() >= a["since"]
            and (not a["document"] or a["document"] in [o["id"] for o in options])
        )
        p["auth"] = a
    return people, auth_files
