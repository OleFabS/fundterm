import asyncio
import json

import pytest
from pydantic import BaseModel

from fundterm.config import LlmSettings
from fundterm.llm.base import LlmError
from fundterm.llm.dev_claude import adapter
from fundterm.llm.dev_claude.adapter import DevClaude
from fundterm.llm.registry import available_choices, build


class Answer(BaseModel):
    value: float
    quote: str


def fake_claude(tmp_path, *, result: str, exit_code: int = 0, capture: list | None = None):
    """Write an executable stand-in for the `claude` binary.

    The adapter runs it as a real subprocess, so argument handling and exit codes
    are exercised exactly as in production.
    """
    body = {"result": result}
    log = tmp_path / "args.json"
    script = tmp_path / "claude"
    if exit_code:
        output = f"sys.stderr.write({result + chr(10)!r})"
    else:
        output = f"print({json.dumps(json.dumps(body))!s})"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"open({str(log)!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
        f"{output}\n"
        f"sys.exit({exit_code})\n"
    )
    script.chmod(0o755)
    return str(script), log


def run(provider: DevClaude):
    return asyncio.run(provider.complete(instructions="Extrahiere.", text="text", schema=Answer))


@pytest.fixture(autouse=True)
def dev_mode(monkeypatch):
    monkeypatch.setenv("FUNDTERM_DEV", "1")


def test_json_result_is_validated(tmp_path):
    command, log = fake_claude(tmp_path, result='{"value": 2.0, "quote": "q"}')
    assert run(DevClaude(command)) == Answer(value=2.0, quote="q")
    args = json.loads(log.read_text())
    assert args[0] == "-p"
    assert args[2:] == ["--output-format", "json"]
    assert "Extrahiere." in args[1]


def test_fenced_json_is_unwrapped(tmp_path):
    command, _ = fake_claude(tmp_path, result='```json\n{"value": 3.0, "quote": "q"}\n```')
    assert run(DevClaude(command)).value == 3.0


@pytest.mark.parametrize("result", ["kein json", '{"value": "abc", "quote": "q"}', "{}"])
def test_unusable_output_is_an_error(tmp_path, result):
    command, _ = fake_claude(tmp_path, result=result)
    with pytest.raises(LlmError):
        run(DevClaude(command))


def test_missing_binary_explains_the_fix(tmp_path):
    with pytest.raises(LlmError, match="`claude` wurde nicht gefunden"):
        run(DevClaude(str(tmp_path / "missing")))


def test_not_logged_in_is_explained(tmp_path):
    command, _ = fake_claude(tmp_path, result="Not logged in · Please run /login", exit_code=1)
    with pytest.raises(LlmError, match="nicht angemeldet"):
        run(DevClaude(command))


def test_failed_exit_code_is_reported(tmp_path):
    command, _ = fake_claude(tmp_path, result="rate limited", exit_code=1)
    with pytest.raises(LlmError, match="Abo-Limit"):
        run(DevClaude(command))


def test_adapter_is_hidden_without_dev_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("FUNDTERM_DEV")
    assert all(choice.key != "claude" for choice in available_choices())
    assert build(LlmSettings(provider="claude")) is None
    command, _ = fake_claude(tmp_path, result='{"value": 1.0, "quote": "q"}')
    with pytest.raises(LlmError, match="FUNDTERM_DEV=1"):
        run(DevClaude(command))


def test_adapter_is_available_in_dev_mode(monkeypatch):
    monkeypatch.setattr(adapter, "enabled", lambda: True)
    assert any(choice.key == "claude" for choice in available_choices())
