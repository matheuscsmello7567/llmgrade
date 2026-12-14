"""Report renderers: Markdown, a static HTML page and JSON. All follow `ReportRenderer`.

Answers and the judge's reasons are untrusted text. HTML escapes everything with
html.escape and the page carries a Content-Security-Policy that allows no script at all;
Markdown escapes the characters that would make links, emphasis, tables or raw HTML.
Output is deterministic: no timestamps, no randomness, sorted JSON.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
from dataclasses import asdict

from llmgrade.models import CaseResult, Report, Status

STYLE = (
    "body{font:15px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}"
    "table{border-collapse:collapse;width:100%}"
    "th,td{border:1px solid #ccc;padding:.3rem .5rem;text-align:left;vertical-align:top}"
    ".pass{color:#176b2c}.fail{color:#a1121c}.flag{color:#8a5a00}"
)
_STYLE_HASH = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
CSP = f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; base-uri 'none'; form-action 'none'"
_MD_SPECIAL = re.compile(r"([\\`*_\[\]()#!|~])")
# GitHub turns these into links, mentions, issue references and emoji even when escaped;
# a zero-width space after the trigger defuses them.
_ZWSP = "\u200b"
_AUTOLINK = re.compile(r"(?i)(@|#(?=\w)|:(?=[/\w])|\bwww\.)")
_INCOMPLETE = "Incomplete: some scores are errors, invalid or skipped, so the run fails."


def _number(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def _verdict(report: Report) -> str:
    return "PASS" if report.passed else "FAIL"


def _cell(result: CaseResult, criterion: str) -> str:
    for score in result.scores:
        if score.criterion == criterion:
            return score.raw if score.status is Status.OK else score.status.value
    return "—"


def _md(text: str) -> str:
    flat = " ".join(text.split())
    flat = flat.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    flat = _AUTOLINK.sub(lambda match: match.group(0) + _ZWSP, flat)
    return _MD_SPECIAL.sub(r"\\\1", flat)


class MarkdownRenderer:
    filename = "report.md"

    def render(self, report: Report) -> str:
        lines = [
            f"# llmgrade report: {_md(report.rubric)}",
            "",
            f"**Overall: {_number(report.overall)} / 100 — {_verdict(report)}** "
            f"(pass score {report.pass_score:g})",
            "",
        ]
        if not report.complete:
            lines += [_INCOMPLETE, ""]
        lines += [
            "| Case | Total | " + " | ".join(report.criteria) + " | Flags |",
            "|---|---|" + "---|" * len(report.criteria) + "---|",
        ]
        for result in report.results:
            cells = [_cell(result, name) for name in report.criteria]
            lines.append(
                f"| {result.case_id} | {_number(result.total)} | "
                + " | ".join(cells)
                + f" | {', '.join(result.flags)} |"
            )
        lines += ["", "## Reasons", ""]
        for result in report.results:
            lines.append(f"### {result.case_id}")
            lines.append("")
            lines.append(f"> {_md(result.excerpt)}")
            lines.append("")
            for score in result.scores:
                lines.append(f"- **{score.criterion}**: {_md(score.reason)}")
            lines.append("")
        lines.append(
            f"Judge calls: {report.calls} · tokens in {report.input_tokens} "
            f"· out {report.output_tokens}"
        )
        return "\n".join(lines) + "\n"


def _e(text: str) -> str:
    return html.escape(text, quote=True)


class HtmlRenderer:
    filename = "report.html"

    def render(self, report: Report) -> str:
        verdict = _verdict(report)
        head = (
            '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
            '<meta name="referrer" content="no-referrer">\n'
            f"<title>llmgrade: {_e(report.rubric)}</title>\n<style>{STYLE}</style>\n</head>\n"
        )
        parts = [
            "<body>",
            f"<h1>llmgrade report: {_e(report.rubric)}</h1>",
            f'<p class="{verdict.lower()}"><strong>Overall: {_number(report.overall)} / 100 '
            f"— {verdict}</strong> (pass score {report.pass_score:g})</p>",
        ]
        if not report.complete:
            parts.append(f'<p class="fail">{_e(_INCOMPLETE)}</p>')
        header = "".join(f"<th>{_e(name)}</th>" for name in report.criteria)
        parts.append(f"<table><tr><th>Case</th><th>Total</th>{header}<th>Flags</th></tr>")
        for result in report.results:
            cells = "".join(f"<td>{_e(_cell(result, n))}</td>" for n in report.criteria)
            parts.append(
                f"<tr><td>{_e(result.case_id)}</td><td>{_number(result.total)}</td>{cells}"
                f'<td class="flag">{_e(", ".join(result.flags))}</td></tr>'
            )
        parts.append("</table>")
        for result in report.results:
            parts.append(f"<h2>{_e(result.case_id)}</h2>")
            parts.append(f"<blockquote>{_e(result.excerpt)}</blockquote><ul>")
            parts.extend(
                f"<li><strong>{_e(s.criterion)}</strong>: {_e(s.reason)}</li>"
                for s in result.scores
            )
            parts.append("</ul>")
        parts.append(
            f"<p>Judge calls: {report.calls} · tokens in {report.input_tokens} "
            f"· out {report.output_tokens}</p>"
        )
        parts.append("</body>\n</html>")
        return head + "\n".join(parts) + "\n"


class JsonRenderer:
    filename = "results.json"

    def render(self, report: Report) -> str:
        data = asdict(report)
        data["passed"] = report.passed
        return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
