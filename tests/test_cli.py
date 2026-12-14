"""The command line: the only place that picks real adapters, reads the key and sets exit codes."""

from __future__ import annotations

import io
import json
import runpy
import sys
from pathlib import Path

import pytest

from llmgrade import __version__
from llmgrade.cli import _SystemClock, main
from llmgrade.ports import HttpReply
from tests.fakes import FakeTransport

ROOT = Path(__file__).parent.parent
EXAMPLES = ROOT / "examples"
KEY = "sk-ant-test-very-secret-0001"


def _run(
    argv: list[str],
    environ: dict[str, str] | None = None,
    transport: FakeTransport | None = None,
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(argv, environ=environ or {}, transport=transport, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def _demo(tmp_path: Path, *extra: str) -> tuple[int, str, str]:
    return _run(
        [
            "run",
            str(EXAMPLES / "rubric.toml"),
            str(EXAMPLES / "answers.jsonl"),
            "--verdicts",
            str(EXAMPLES / "verdicts.json"),
            "--out",
            str(tmp_path / "out"),
            *extra,
        ]
    )


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["--version"])
    assert caught.value.code == 0
    assert capsys.readouterr().out.strip() == f"llmgrade {__version__}"


def test_demo_offline_matches_the_golden_reports(tmp_path: Path) -> None:
    code, out, err = _demo(tmp_path)
    assert (code, err) == (1, "")
    assert "injection" in out
    assert "Overall: 45.3 / 100 - FAIL (pass score 70)" in out
    for name in ("report.md", "report.html", "results.json"):
        produced = (tmp_path / "out" / name).read_text(encoding="utf-8")
        golden = (ROOT / "tests" / "golden" / name).read_text(encoding="utf-8")
        assert produced == golden, name


def test_max_calls_override_skips_the_rest(tmp_path: Path) -> None:
    code, out, _ = _demo(tmp_path, "--max-calls", "3")
    assert code == 1
    data = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
    statuses = [s["status"] for r in data["results"] for s in r["scores"]]
    assert statuses.count("skipped") == 5
    assert data["calls"] == 3
    assert "incomplete" in out


def _rubric(tmp_path: Path, judge: str, pass_score: int = 50) -> Path:
    path = tmp_path / "r.toml"
    path.write_text(
        f'name = "t"\npass_score = {pass_score}\n{judge}\n'
        '[[criteria]]\nname = "c"\nkind = "llm"\nguidance = "g"\n',
        encoding="utf-8",
    )
    return path


def _answers(tmp_path: Path) -> Path:
    path = tmp_path / "a.jsonl"
    path.write_text('{"id": "x", "question": "q", "answer": "a"}\n', encoding="utf-8")
    return path


ANTHROPIC = '[judge]\nprovider = "anthropic"\nmodel = "m"\nbase_url = "https://api.test"\n'
OPENAI = '[judge]\nprovider = "openai"\nmodel = "m"\nbase_url = "http://localhost:1/v1"\n'


def _ok_anthropic() -> HttpReply:
    body = {
        "content": [{"type": "text", "text": '{"score": 5, "reason": "good"}'}],
        "usage": {"input_tokens": 7, "output_tokens": 2},
    }
    return HttpReply(200, json.dumps(body).encode())


def test_real_provider_with_the_key_from_the_environment(tmp_path: Path) -> None:
    transport = FakeTransport([_ok_anthropic()])
    out_dir = tmp_path / "out"
    code, out, err = _run(
        [
            "run",
            str(_rubric(tmp_path, ANTHROPIC)),
            str(_answers(tmp_path)),
            "--out",
            str(out_dir),
            "--trust-endpoint",
        ],
        environ={"ANTHROPIC_API_KEY": KEY},
        transport=transport,
    )
    assert (code, err) == (0, "")
    assert transport.calls[0][1]["x-api-key"] == KEY
    assert "PASS" in out
    everything = out + "".join(p.read_text(encoding="utf-8") for p in out_dir.iterdir())
    assert KEY not in everything


def test_failed_calls_never_print_the_key(tmp_path: Path) -> None:
    transport = FakeTransport([HttpReply(401, KEY.encode())])
    code, out, err = _run(
        [
            "run",
            str(_rubric(tmp_path, ANTHROPIC)),
            str(_answers(tmp_path)),
            "--out",
            str(tmp_path / "o"),
            "--trust-endpoint",
        ],
        environ={"ANTHROPIC_API_KEY": KEY},
        transport=transport,
    )
    assert code == 1
    assert KEY not in out + err
    assert "auth" in (tmp_path / "o" / "report.md").read_text(encoding="utf-8")


def test_anthropic_without_a_key_is_a_usage_error(tmp_path: Path) -> None:
    code, _, err = _run(["run", str(_rubric(tmp_path, ANTHROPIC)), str(_answers(tmp_path))])
    assert code == 2
    assert "set the ANTHROPIC_API_KEY environment variable" in err


def test_openai_compatible_without_a_key_works_for_local_servers(tmp_path: Path) -> None:
    body = {"choices": [{"message": {"content": '{"score": 1, "reason": "bad"}'}}]}
    transport = FakeTransport([HttpReply(200, json.dumps(body).encode())])
    code, out, _ = _run(
        [
            "run",
            str(_rubric(tmp_path, OPENAI)),
            str(_answers(tmp_path)),
            "--out",
            str(tmp_path / "o"),
        ],
        transport=transport,
    )
    assert code == 1
    assert "Authorization" not in transport.calls[0][1]
    assert "Overall: 0.0 / 100 - FAIL" in out


def test_openai_key_is_used_when_set(tmp_path: Path) -> None:
    body = {"choices": [{"message": {"content": '{"score": 5, "reason": "ok"}'}}]}
    transport = FakeTransport([HttpReply(200, json.dumps(body).encode())])
    _run(
        [
            "run",
            str(_rubric(tmp_path, OPENAI)),
            str(_answers(tmp_path)),
            "--out",
            str(tmp_path / "o"),
            "--trust-endpoint",
        ],
        environ={"OPENAI_API_KEY": KEY},
        transport=transport,
    )
    assert transport.calls[0][1]["Authorization"] == f"Bearer {KEY}"


def test_llm_criteria_without_a_judge_or_verdicts(tmp_path: Path) -> None:
    code, _, err = _run(["run", str(_rubric(tmp_path, "")), str(_answers(tmp_path))])
    assert code == 2
    assert "needs a [judge] table" in err


def test_keywords_only_needs_no_judge(tmp_path: Path) -> None:
    rubric = tmp_path / "k.toml"
    rubric.write_text(
        'name = "k"\n[[criteria]]\nname = "w"\nkind = "keywords"\nterms = ["a"]\n',
        encoding="utf-8",
    )
    code, out, _ = _run(
        ["run", str(rubric), str(_answers(tmp_path)), "--out", str(tmp_path / "o")]
    )
    assert code == 0
    assert "Judge calls: 0," in out


def test_scripted_without_a_judge_table(tmp_path: Path) -> None:
    verdicts = tmp_path / "v.json"
    verdicts.write_text('{"x/c": {"score": 4, "reason": "r"}}', encoding="utf-8")
    code, out, _ = _run(
        [
            "run",
            str(_rubric(tmp_path, "")),
            str(_answers(tmp_path)),
            "--verdicts",
            str(verdicts),
            "--out",
            str(tmp_path / "o"),
        ]
    )
    assert code == 0
    assert "Overall: 75.0 / 100 - PASS" in out


@pytest.mark.parametrize(
    ("argv_tail", "message"),
    [
        (["missing.toml", "a.jsonl"], "cannot read the rubric"),
        (["RUBRIC", "missing.jsonl"], "cannot read the answers"),
        (["RUBRIC", "ANSWERS", "--verdicts", "missing.json"], "cannot read the verdicts"),
        (["RUBRIC", "ANSWERS", "--max-calls", "0"], "--max-calls must be between 1 and 10000"),
    ],
)
def test_input_errors_exit_2(tmp_path: Path, argv_tail: list[str], message: str) -> None:
    names = {"RUBRIC": str(_rubric(tmp_path, ANTHROPIC)), "ANSWERS": str(_answers(tmp_path))}
    argv = ["run"]
    for arg in argv_tail:
        plain = arg.startswith("-") or arg.isdigit()
        argv.append(names.get(arg, arg if plain else str(tmp_path / arg)))
    code, _, err = _run(argv, environ={"ANTHROPIC_API_KEY": KEY})
    assert code == 2
    assert message in err
    assert err.startswith("llmgrade: error: ")


def test_console_output_is_ascii(tmp_path: Path) -> None:
    _, out, _ = _demo(tmp_path)
    assert out.isascii()


def test_system_clock_sleeps(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []
    monkeypatch.setattr("llmgrade.cli.time.sleep", slept.append)
    clock = _SystemClock()
    clock.sleep(0.25)
    assert slept == [0.25]
    assert clock.monotonic() > 0


def test_python_dash_m_runs_the_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["llmgrade", "--version"])
    with pytest.raises(SystemExit) as caught:
        runpy.run_module("llmgrade", run_name="__main__")
    assert caught.value.code == 0


@pytest.mark.parametrize("bad", [f"{KEY}\n", f"{KEY}\rX", "sk ant", "sk-ünicode", "x" * 513])
def test_a_malformed_key_is_refused_without_echoing_it(tmp_path: Path, bad: str) -> None:
    code, out, err = _run(
        ["run", str(_rubric(tmp_path, ANTHROPIC)), str(_answers(tmp_path))],
        environ={"ANTHROPIC_API_KEY": bad},
        transport=FakeTransport([]),
    )
    assert code == 2
    assert "ANTHROPIC_API_KEY must be 1 to 512 printable ASCII characters" in err
    assert bad.strip() not in out + err


def test_a_bad_out_directory_fails_before_any_call(tmp_path: Path) -> None:
    taken = tmp_path / "taken"
    taken.write_text("a file, not a directory", encoding="utf-8")
    transport = FakeTransport([])  # any call would fail with IndexError
    code, _, err = _run(
        ["run", str(_rubric(tmp_path, ANTHROPIC)), str(_answers(tmp_path)), "--out", str(taken)],
        environ={"ANTHROPIC_API_KEY": KEY},
        transport=transport,
    )
    assert code == 2
    assert "cannot create the report directory" in err
    assert transport.calls == []


@pytest.mark.parametrize("judge", [ANTHROPIC, OPENAI])
def test_a_key_goes_to_a_custom_endpoint_only_when_trusted(tmp_path: Path, judge: str) -> None:
    """A pull request could point base_url at its own host and api_key_env at any secret."""
    transport = FakeTransport([])
    code, _, err = _run(
        ["run", str(_rubric(tmp_path, judge)), str(_answers(tmp_path))],
        environ={"ANTHROPIC_API_KEY": KEY, "OPENAI_API_KEY": KEY},
        transport=transport,
    )
    assert code == 2
    assert "--trust-endpoint" in err
    assert transport.calls == []


def test_the_default_endpoint_needs_no_trust_flag(tmp_path: Path) -> None:
    judge = '[judge]\nprovider = "anthropic"\nmodel = "m"\n'
    transport = FakeTransport([_ok_anthropic()])
    code, _, _ = _run(
        [
            "run",
            str(_rubric(tmp_path, judge)),
            str(_answers(tmp_path)),
            "--out",
            str(tmp_path / "o"),
        ],
        environ={"ANTHROPIC_API_KEY": KEY},
        transport=transport,
    )
    assert code == 0
    assert transport.calls[0][0] == "https://api.anthropic.com/v1/messages"
