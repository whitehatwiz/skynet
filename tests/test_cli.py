import json
import subprocess
import sys
import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest

import skynet
from skynet.__main__ import build_health_report, main

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def run_module(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "skynet", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_health_prints_valid_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["health"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["application"]["name"] == "skynet"
    assert report["python_version"].startswith("3.")
    assert report["execution_mode"] == "local-foundation"


def test_health_via_python_dash_m_is_valid_json() -> None:
    result = run_module("health")
    assert result.returncode == 0
    assert json.loads(result.stdout) == build_health_report()


def test_runtime_readiness_is_distinct_from_operational_readiness() -> None:
    report = build_health_report()
    assert report["runtime"]["status"] == "ready"
    assert report["operational_readiness"]["status"] == "not_ready"


def test_market_strategy_and_broker_are_not_available() -> None:
    report = build_health_report()
    assert report["market_data"] == {"status": "disconnected", "implemented": False}
    assert report["strategy_engine"] == {"status": "unimplemented", "implemented": False}
    assert report["broker_execution"] == {"status": "unimplemented", "implemented": False}


def test_real_money_trading_is_disabled() -> None:
    assert build_health_report()["real_money_trading"] == {
        "enabled": False,
        "status": "disabled",
    }


def test_version_is_consistent_everywhere(capsys: pytest.CaptureFixture[str]) -> None:
    declared = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]
    assert skynet.__version__ == version("skynet") == declared
    assert build_health_report()["application"]["version"] == declared
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert declared in capsys.readouterr().out


def test_help_lists_health_command(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "health" in capsys.readouterr().out


def test_invalid_command_fails_with_message(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["trade"])
    assert exc.value.code != 0
    assert "invalid choice: 'trade'" in capsys.readouterr().err


def test_missing_command_fails(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code != 0
    assert "required" in capsys.readouterr().err


def test_invalid_command_via_python_dash_m_has_nonzero_exit() -> None:
    result = run_module("bogus")
    assert result.returncode != 0
    assert result.stdout == ""
    assert "invalid choice" in result.stderr
