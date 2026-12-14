"""Reports are deterministic, and untrusted text (answers, judge reasons) is escaped."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from llmgrade.models import CaseResult, Report, Score, Status
from llmgrade.render import CSP, HtmlRenderer, JsonRenderer, MarkdownRenderer
from llmgrade.store import DirectoryStore

XSS = '<script>alert(1)</script> | **bold** [x](javascript:alert(1)) & "q"'


def _report(overall: float | None = 62.5, complete: bool = True) -> Report:
    return Report(
        rubric="Support <bot>",
        pass_score=60,
        criteria=("correctness", "policy"),
        results=(
            CaseResult(
                "c1",
                XSS,
                (
                    Score("correctness", Status.OK, 0.75, "4/5", XSS),
                    Score("policy", Status.ERROR, None, "", "judge call failed: timeout"),
                ),
                ("tag-escape",),
                75.0,
            ),
            CaseResult(
                "c2", "fine", (Score("correctness", Status.OK, 0.5, "3/5", "ok"),), (), None
            ),
        ),
        overall=overall,
        complete=complete,
        calls=3,
        input_tokens=1200,
        output_tokens=90,
    )


def test_markdown_summary_table_and_escaping() -> None:
    text = MarkdownRenderer().render(_report())
    assert text.startswith("# llmgrade report: Support &lt;bot&gt;\n")
    assert "**Overall: 62.5 / 100 — PASS** (pass score 60)" in text
    assert "| c1 | 75.0 | 4/5 | error | tag-escape |" in text
    assert "| c2 | — | 3/5 | — |  |" in text
    assert "<script>" not in text
    assert "&lt;script&gt;" in text
    assert "\\| \\*\\*bold\\*\\* \\[x\\]" in text
    assert "Judge calls: 3 · tokens in 1200 · out 90" in text


def test_markdown_fail_and_incomplete() -> None:
    text = MarkdownRenderer().render(_report(overall=None, complete=False))
    assert "**Overall: — / 100 — FAIL** (pass score 60)" in text
    assert "Incomplete: some scores are errors, invalid or skipped" in text


def test_html_is_escaped_and_locked_down() -> None:
    text = HtmlRenderer().render(_report())
    assert "<script>" not in text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text
    assert 'href="javascript' not in text
    assert f'<meta http-equiv="Content-Security-Policy" content="{CSP}">' in text
    assert "default-src 'none'" in CSP
    style = re.search(r"<style>(.*?)</style>", text, re.DOTALL)
    assert style is not None
    digest = base64.b64encode(hashlib.sha256(style.group(1).encode()).digest()).decode()
    assert f"'sha256-{digest}'" in CSP
    assert "Support &lt;bot&gt;" in text
    assert "PASS" in text


def test_html_fail_state() -> None:
    text = HtmlRenderer().render(_report(overall=None, complete=False))
    assert "FAIL" in text
    assert "Incomplete" in text


def test_json_is_sorted_and_complete() -> None:
    data = json.loads(JsonRenderer().render(_report()))
    assert data["overall"] == 62.5
    assert data["passed"] is True
    assert data["results"][0]["scores"][1] == {
        "criterion": "policy",
        "status": "error",
        "normalized": None,
        "raw": "",
        "reason": "judge call failed: timeout",
    }
    text = JsonRenderer().render(_report())
    assert text == json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


@pytest.mark.parametrize("renderer", [MarkdownRenderer(), HtmlRenderer(), JsonRenderer()])
def test_same_report_same_bytes(renderer: MarkdownRenderer | HtmlRenderer | JsonRenderer) -> None:
    assert renderer.render(_report()) == renderer.render(_report())
    assert renderer.filename in {"report.md", "report.html", "results.json"}


def test_directory_store_writes_atomically(tmp_path: Path) -> None:
    store = DirectoryStore(tmp_path / "out")
    store.save("report.md", "olá\n")
    store.save("report.md", "again\n")
    assert (tmp_path / "out" / "report.md").read_bytes() == b"again\n"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["report.md"]


@pytest.mark.parametrize("name", ["../evil.md", "a/b.md", "", ".."])
def test_directory_store_refuses_paths(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="plain file name"):
        DirectoryStore(tmp_path).save(name, "x")


def test_a_failed_write_leaves_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("llmgrade.store.os.replace", broken)
    with pytest.raises(OSError, match="disk full"):
        DirectoryStore(tmp_path).save("report.md", "x")
    assert list(tmp_path.iterdir()) == []


def test_markdown_defuses_github_autolinks_and_mentions() -> None:
    reason = "see http://phish.example, www.Evil.com, mailto:a, ping @user about #12 :tada:"
    report = _report()
    first = report.results[0]
    scores = (Score("correctness", Status.OK, 0.75, "4/5", reason), *first.scores[1:])
    report = replace(report, results=(replace(first, scores=scores), *report.results[1:]))
    text = MarkdownRenderer().render(report)
    for live in ("http://", "www.Evil", "mailto:a", "@user", "#12", ":tada:"):
        assert live not in text
    assert "@\u200buser" in text
    assert "plain: text" in MarkdownRenderer().render(replace(report, rubric="plain: text"))
