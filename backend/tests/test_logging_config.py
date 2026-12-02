import logging
from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.core import logging as app_logging
from app.core.config import Settings

UTC_PLUS_8 = timezone(timedelta(hours=8))


@pytest.fixture
def log_output(monkeypatch, tmp_path):
    root = logging.RootLogger(logging.WARNING)
    server_logger = logging.getLogger("uvicorn")
    monkeypatch.setattr(logging, "root", root)
    monkeypatch.setattr(server_logger, "parent", root)
    monkeypatch.setattr(server_logger, "handlers", [logging.StreamHandler()])
    monkeypatch.setattr(server_logger, "propagate", False)
    yield root, tmp_path / "logs"
    for handler in tuple(root.handlers):
        root.removeHandler(handler)
        handler.close()


def test_application_and_server_logs_are_written_once_to_both_outputs(log_output, capsys):
    root, log_dir = log_output
    log_dir.mkdir()
    today = datetime.now(UTC_PLUS_8).date()
    expired = log_dir / f"{today - timedelta(days=8)}.log"
    expired.write_text("expired", encoding="utf-8")
    settings = Settings(_env_file=None, log_level="INFO")
    app_logging.configure_logging(settings)
    app_logging.configure_logging(settings)

    assert not expired.exists()
    root.debug("filtered debug")
    root.info("应用任务已完成")
    logging.getLogger("uvicorn.error").warning("服务器日志")

    console = capsys.readouterr().err
    assert console.count("应用任务已完成") == 1
    assert console.count("服务器日志") == 1
    assert "filtered debug" not in console
    assert "+08:00" not in console
    assert list(log_dir.iterdir()) == [log_dir / f"{today}.log"]
    assert (log_dir / f"{today}.log").read_text(encoding="utf-8") == console


def test_server_exception_output_omits_raw_exception_details(log_output, capsys):
    _, log_dir = log_output
    app_logging.configure_logging(Settings(_env_file=None))
    try:
        raise RuntimeError("private exception content")
    except RuntimeError:
        logging.getLogger("uvicorn.error").exception("服务器发生异常", stack_info=True)

    console = capsys.readouterr().err
    assert "服务器发生异常" in console and "RuntimeError" in console
    assert "private exception content" not in console and "Stack (most recent call" not in console
    assert next(log_dir.glob("*.log")).read_text(encoding="utf-8") == console


def test_scheduled_retention_removes_an_old_open_file_without_new_logs(log_output, monkeypatch):
    root, log_dir = log_output
    timestamp = datetime(2026, 12, 1, tzinfo=UTC_PLUS_8)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return timestamp.astimezone(tz)

    monkeypatch.setattr(app_logging, "datetime", Clock)
    handler = app_logging.configure_logging(Settings(_env_file=None))
    root.info("old event")
    expired = log_dir / "2026-12-01.log"
    assert expired.is_file()

    timestamp += timedelta(days=3)
    handler.maintain()

    assert not expired.exists()
    assert not list(log_dir.iterdir())


def test_logs_switch_files_at_utc_plus_8_midnight_and_delete_expired_dates(log_output, monkeypatch):
    root, log_dir = log_output
    log_dir.mkdir()
    timestamp = datetime(2026, 12, 2, 15, 59, tzinfo=UTC)
    today = timestamp.astimezone(UTC_PLUS_8).date()

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return timestamp.astimezone(tz)

    monkeypatch.setattr(app_logging, "datetime", Clock)
    retained = log_dir / f"{today - timedelta(days=1)}.log"
    expiring = log_dir / f"{today - timedelta(days=2)}.log"
    unrelated = log_dir / "unrelated.log"
    for path in (retained, expiring, unrelated):
        path.write_text("existing", encoding="utf-8")
    app_logging.configure_logging(Settings(_env_file=None))

    def write(message):
        record = root.makeRecord(root.name, logging.INFO, __file__, 1, message, (), None)
        record.created = timestamp.timestamp()
        root.handle(record)

    write("before midnight")
    first_day = log_dir / f"{today}.log"
    before = first_day.read_text(encoding="utf-8")
    assert before.startswith("2026-12-02 23:59:00 | ")
    assert "before midnight" in before
    assert expiring.is_file()

    timestamp += timedelta(minutes=2)
    write("after midnight")
    write("same day")
    next_day = log_dir / "2026-12-03.log"
    assert "after midnight" not in first_day.read_text(encoding="utf-8")
    after = next_day.read_text(encoding="utf-8")
    assert after.startswith("2026-12-03 00:01:00 | ")
    assert "after midnight" in after
    assert "same day" in after
    assert retained.is_file()
    assert unrelated.is_file()
    assert not expiring.exists()
    assert set(log_dir.iterdir()) == {first_day, next_day, retained, unrelated}
