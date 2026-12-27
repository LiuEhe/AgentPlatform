"""仅在借款主体下归集证据。"""

TYPES = {"M03", "M04", "M05", "M31", "M49"}
REQUIRED = (
    ("BORROWER_IDENTITY", "借款主体与经营资格", {"M03", "M35"}),
    ("GOVERNANCE", "股权与实际控制人", {"M04", "M35"}),
    ("REQUEST", "本次授信申请方案", {"M31"}),
    ("CONTROLLER", "实际控制人身份证明", {"M05"}),
    ("LITIGATION", "司法及公共风险查询", {"M49", "M61"}),
)
GROUPS = {
    "M03": "company",
    "M04": "company",
    "M05": "identities",
    "M31": "application",
    "M49": "judicial",
}
SHARE_FIELDS = {"股东名称", "认缴出资额", "实缴出资额", "出资比例", "出资期限", "是否实际控制人"}
