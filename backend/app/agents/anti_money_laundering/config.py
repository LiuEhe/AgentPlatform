"""首版 AML 研判的处理预算。"""

MAX_LEDGER_ROWS = 500
MAX_EXTRACTION_CALLS = 6
MAX_MODEL_MATERIAL_CHARS = 12_000

# 公开监管资料用于风险类型对照。
FINTRAC = "https://fintrac-canafe.canada.ca/guidance-directives/transaction-operation/indicators-indicateurs/fin_mltf-eng"
FATF_TOOLKIT = "https://www.fatf-gafi.org/en/publications/Methodsandtrends/Money-Laundering-National-Risk-Assessment-Toolkit-Annexes.html"
FATF_PAYMENTS = (
    "https://www.fatf-gafi.org/en/publications/methodsandtrends/documents/"
    "moneylaunderingusingnewpaymentmethods.html"
)
RISK_REFERENCES = {
    "rapid_third_party": ("多方入账与快速转出", "FINTRAC 金融机构风险指标", FINTRAC),
    "third_party_cash": ("第三方代办现金存入", "FINTRAC 金融机构风险指标", FINTRAC),
    "payment_wallet": ("支付工具转移与后续去向", "FATF 新型支付方式报告", FATF_PAYMENTS),
    "cross_border_or_fx": ("跨境标记或外币收款", "FINTRAC 金融机构风险指标", FINTRAC),
}
