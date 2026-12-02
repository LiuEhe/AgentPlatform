"""供目录展示的反洗钱流程。"""

AML_NODE_SPECS = (
    ("prepare_turn", "发起审核或补件"),
    ("extract_and_reconcile", "提取材料并复算流水"),
    ("verify_evidence", "核验证据及调查范围"),
    ("assess_suspicion", "AI 研判洗钱嫌疑"),
    ("needs_materials", "证据不足或退回补查"),
    ("compose_outcome", "生成审核草稿"),
    ("apply_review", "人工复核当前草稿"),
    ("finalized", "归档定稿"),
)
AML_EDGE_SPECS = (
    (("prepare_turn",), "extract_and_reconcile"),
    (("extract_and_reconcile",), "verify_evidence"),
    (("verify_evidence",), "assess_suspicion"),
    (("verify_evidence",), "needs_materials"),
    (("assess_suspicion",), "compose_outcome"),
    (("assess_suspicion",), "needs_materials"),
    (("compose_outcome",), "apply_review"),
    (("apply_review",), "finalized"),
    (("apply_review",), "needs_materials"),
    (("needs_materials",), "prepare_turn"),
)
