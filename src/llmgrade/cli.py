"""Command line and composition root: the one place that picks the real adapters.

Exit codes: 0 the run passed, 1 it failed (below pass_score or incomplete), 2 bad input.
The API key is read from the environment variable the rubric names, and printed nowhere.
Console output is ASCII, so it prints the same on any terminal encoding.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TextIO

from llmgrade import __version__
from llmgrade.answers import AnswersError, load_answers
from llmgrade.budget import BudgetedProvider
from llmgrade.criteria import KeywordsCriterion, LlmCriterion
from llmgrade.models import Report
from llmgrade.ports import Criterion, LlmProvider, Transport
from llmgrade.prompt import new_nonce
from llmgrade.providers.anthropic import AnthropicProvider
from llmgrade.providers.http import UrllibTransport
from llmgrade.providers.openai_compat import OpenAICompatProvider
from llmgrade.providers.scripted import ScriptedProvider, VerdictsError, load_verdicts
from llmgrade.render import HtmlRenderer, JsonRenderer, MarkdownRenderer
from llmgrade.rubric import PROVIDERS, LlmSpec, Rubric, RubricError, load_rubric
from llmgrade.service import grade
from llmgrade.store import DirectoryStore

DEFAULT_MAX_CALLS = 100
_KEY = re.compile(r"[\x21-\x7e]{1,512}")


class UsageError(Exception):
    """Bad input: reported on stderr, exit code 2."""


class _SystemClock:
    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llmgrade", description="Grade a model's answers against a rubric with an LLM judge."
    )
    parser.add_argument("--version", action="version", version=f"llmgrade {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="grade the answers and write the report")
    run.add_argument("rubric", type=Path, help="rubric TOML file")
    run.add_argument("answers", type=Path, help="answers JSON Lines file")
    run.add_argument("--out", type=Path, default=Path("report"), help="report directory")
    run.add_argument(
        "--verdicts", type=Path, help="answer from this JSON file instead of a model (offline)"
    )
    run.add_argument("--max-calls", type=int, help="override the rubric's judge.max_calls")
    run.add_argument(
        "--trust-endpoint",
        action="store_true",
        help="allow sending the key to the rubric's custom base_url (only for your own rubric)",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    transport: Transport | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    args = _parser().parse_args(argv)
    try:
        report = _run(args, os.environ if environ is None else environ, transport)
    except (UsageError, RubricError, AnswersError, VerdictsError) as error:
        print(f"llmgrade: error: {error}", file=err)
        return 2
    store = DirectoryStore(args.out)
    for renderer in (MarkdownRenderer(), HtmlRenderer(), JsonRenderer()):
        store.save(renderer.filename, renderer.render(report))
    _summary(report, args.out, out)
    return 0 if report.passed else 1


def _run(
    args: argparse.Namespace, environ: Mapping[str, str], transport: Transport | None
) -> Report:
    rubric = load_rubric(args.rubric)
    cases = load_answers(args.answers)
    if args.max_calls is not None and not 1 <= args.max_calls <= 10000:
        raise UsageError("--max-calls must be between 1 and 10000")
    try:  # before any paid call, so a bad --out cannot waste them
        args.out.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise UsageError(f"cannot create the report directory {args.out.name}") from error
    if rubric.needs_judge:
        budget = _provider(rubric, args, environ, transport)
    else:  # keyword criteria only: a provider that is never called
        budget = BudgetedProvider(ScriptedProvider({}), 1, 0.0, _SystemClock())
    criteria: list[Criterion] = [
        LlmCriterion(spec, budget, new_nonce)
        if isinstance(spec, LlmSpec)
        else KeywordsCriterion(spec)
        for spec in rubric.criteria
    ]
    return grade(rubric.name, rubric.pass_score, criteria, cases, budget)


def _provider(
    rubric: Rubric,
    args: argparse.Namespace,
    environ: Mapping[str, str],
    transport: Transport | None,
) -> BudgetedProvider:
    judge = rubric.judge
    max_calls = args.max_calls or (judge.max_calls if judge else DEFAULT_MAX_CALLS)
    inner: LlmProvider
    if args.verdicts is not None:
        return BudgetedProvider(
            ScriptedProvider(load_verdicts(args.verdicts)), max_calls, 0.0, _SystemClock()
        )
    if judge is None:
        raise UsageError(
            "the rubric has llm criteria, so it needs a [judge] table (or --verdicts)"
        )
    key = environ.get(judge.api_key_env) or None
    if key is not None and not _KEY.fullmatch(key):
        # A stray newline would otherwise reach http.client, whose error quotes the value.
        raise UsageError(
            f"{judge.api_key_env} must be 1 to 512 printable ASCII characters, no spaces"
        )
    custom = judge.base_url != PROVIDERS[judge.provider][0]
    if key is not None and custom and not args.trust_endpoint:
        # The rubric picks both the URL and the variable: a rubric changed in a pull
        # request could send any CI secret to its own host.
        raise UsageError(
            f"the rubric sends {judge.api_key_env} to a custom base_url; "
            "pass --trust-endpoint if you wrote this rubric"
        )
    wire = transport or UrllibTransport()
    if judge.provider == "anthropic":
        if key is None:
            raise UsageError(
                f"set the {judge.api_key_env} environment variable (or use --verdicts)"
            )
        inner = AnthropicProvider(judge, key, wire)
    else:
        inner = OpenAICompatProvider(judge, key, wire)
    return BudgetedProvider(inner, max_calls, judge.min_interval_s, _SystemClock())


def _summary(report: Report, directory: Path, out: TextIO) -> None:
    for result in report.results:
        total = "n/a" if result.total is None else f"{result.total:.1f}"
        flags = f"  flags: {', '.join(result.flags)}" if result.flags else ""
        print(f"{result.case_id:<24} {total:>6}{flags}", file=out)
    overall = "n/a" if report.overall is None else f"{report.overall:.1f}"
    verdict = "PASS" if report.passed else "FAIL"
    print(f"Overall: {overall} / 100 - {verdict} (pass score {report.pass_score:g})", file=out)
    if not report.complete:
        print("The run is incomplete: some scores are errors, invalid or skipped.", file=out)
    print(
        f"Judge calls: {report.calls}, tokens in {report.input_tokens}, out "
        f"{report.output_tokens}. Report: {directory / 'report.html'}",
        file=out,
    )
