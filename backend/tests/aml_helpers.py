"""HTTP 验收辅助，使用项目现有真实应用与可控模型。"""

from io import BytesIO
from time import monotonic, sleep

from docx import Document
from openpyxl import Workbook

from app.core.config import Settings

WORKSPACE = "anti_money_laundering"
PREFIX = "/api/v1/sessions"


def aml_settings():
    return Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model")


def aml_command(account="000100", start="2026-03-01", end="2026-03-31"):
    return (
        f"发起反洗钱审核\n材料类别：合成\n账号：{account}\n起始日期：{start}\n"
        f"截止日期：{end}\n时区：Asia/Shanghai"
    )


def create_session(client):
    response = client.post(PREFIX, params={"agent_id": WORKSPACE})
    assert response.status_code == 201, response.text
    return response.json()["session_id"]


def upload(client, session, filename, content):
    response = client.post(
        f"{PREFIX}/{session}/files",
        files={"file": (filename, content, "application/octet-stream")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def submit(client, session, command, client_id, ids=()):
    return client.post(f"{PREFIX}/{session}/messages", json={
        "client_message_id": client_id, "content": command, "file_ids": list(ids),
    })


def await_result(client, session, response):
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]
    deadline = monotonic() + 12
    while monotonic() < deadline:
        current = client.get(f"{PREFIX}/{session}/runs/{run_id}")
        assert current.status_code == 200, current.text
        result = current.json()
        if result["status"] not in ("queued", "running"):
            return result
        sleep(0.025)
    raise AssertionError(f"Run {run_id} did not terminate")


def sample_files():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "交易流水"
    sheet.append(["流水"])
    sheet.append(["期初余额 1,000.00 元"])
    sheet.append([
        "交易日期", "交易时间", "账号", "资金收付标识", "币种",
        "原币种交易金额", "折人民币交易金额", "账户余额",
    ])
    sheet.append([20260303, "12:00:00", "000100", "付", "CNY", 100, 100, 900])
    xlsx = BytesIO()
    workbook.save(xlsx)
    doc = Document()
    doc.add_heading("个人客户尽调表", 1)
    doc.add_paragraph("开户账号 000100")
    word = BytesIO()
    doc.save(word)
    return (("流水.xlsx", xlsx.getvalue()), ("尽调.docx", word.getvalue()))
