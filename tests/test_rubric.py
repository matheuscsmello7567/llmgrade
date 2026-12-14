"""The rubric file is strict: unknown keys, bad types and unsafe endpoints are refused."""

from __future__ import annotations

from pathlib import Path

import pytest

from llmgrade.rubric import (
    JudgeSettings,
    KeywordsSpec,
    LlmSpec,
    RubricError,
    load_rubric,
    parse_rubric,
)

GOOD = """
name = "Support bot"
pass_score = 70

[judge]
provider = "anthropic"
model = "claude-haiku-5-5"

[[criteria]]
name = "correctness"
kind = "llm"
weight = 2
scale = [1, 5]
guidance = "Is the answer right?"

[[criteria]]
name = "policy"
kind = "keywords"
terms = ["30 days", "Receipt"]
"""


def test_a_good_rubric_is_parsed_with_defaults() -> None:
    rubric = parse_rubric(GOOD)
    assert rubric.name == "Support bot"
    assert rubric.pass_score == 70
    assert rubric.criteria == (
        LlmSpec("correctness", 2.0, 1, 5, "Is the answer right?"),
        KeywordsSpec("policy", 1.0, ("30 days", "Receipt")),
    )
    assert rubric.judge == JudgeSettings(
        provider="anthropic",
        model="claude-haiku-5-5",
        base_url="https://api.anthropic.com",
        api_key_env="ANTHROPIC_API_KEY",
        max_calls=100,
        max_output_tokens=300,
        timeout_s=60.0,
        min_interval_s=0.0,
    )
    assert rubric.needs_judge


def test_openai_defaults_and_overrides() -> None:
    text = GOOD.replace('provider = "anthropic"', 'provider = "openai"').replace(
        'model = "claude-haiku-5-5"',
        'model = "llama3"\nbase_url = "http://localhost:11434/v1/"\napi_key_env = "LOCAL_KEY"\n'
        "max_calls = 5\nmax_output_tokens = 64\ntimeout_s = 10\nmin_interval_s = 1.5",
    )
    judge = parse_rubric(text).judge
    assert judge == JudgeSettings(
        "openai", "llama3", "http://localhost:11434/v1", "LOCAL_KEY", 5, 64, 10.0, 1.5
    )


def test_openai_default_endpoint_and_key() -> None:
    judge = parse_rubric(GOOD.replace('"anthropic"', '"openai"')).judge
    assert judge is not None
    assert (judge.base_url, judge.api_key_env) == ("https://api.openai.com/v1", "OPENAI_API_KEY")


def test_judge_is_optional_and_keywords_only_need_none() -> None:
    text = 'name = "x"\n[[criteria]]\nname = "k"\nkind = "keywords"\nterms = ["a"]\n'
    rubric = parse_rubric(text)
    assert rubric.judge is None
    assert not rubric.needs_judge
    assert rubric.pass_score == 0


def test_load_from_file(tmp_path: Path) -> None:
    path = tmp_path / "r.toml"
    path.write_text(GOOD, encoding="utf-8")
    assert load_rubric(path).name == "Support bot"


def test_unreadable_file_is_a_rubric_error(tmp_path: Path) -> None:
    with pytest.raises(RubricError, match="cannot read"):
        load_rubric(tmp_path / "missing.toml")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("pass_score = 70", "pass_scor = 70"), "unknown key 'pass_scor'"),
        (("[judge]", "[judge]\ntemperature = 1"), r"judge: unknown key 'temperature'"),
        (('kind = "llm"', 'kind = "llm"\nextra = 1'), r"criteria\[1\]: unknown key 'extra'"),
        (('name = "Support bot"', "name = 3"), "name: must be a string"),
        (('name = "Support bot"', 'name = ""'), "name: must be 1 to 100 characters"),
        (("pass_score = 70", "pass_score = 101"), "pass_score: must be between 0 and 100"),
        (("pass_score = 70", "pass_score = true"), "pass_score: must be a number"),
        (('provider = "anthropic"', 'provider = "gemini"'), "provider: must be one of"),
        (('model = "claude-haiku-5-5"', "max_calls = 3"), "judge: missing key 'model'"),
        (("[judge]", "[judge]\nbase_url = 'http://example.com'"), "base_url: must be https"),
        (("[judge]", "[judge]\nbase_url = 'https://u:p@example.com'"), "base_url: must be https"),
        (("[judge]", "[judge]\nbase_url = 'ftp://example.com'"), "base_url: must be https"),
        (("[judge]", "[judge]\nbase_url = 'https://'"), "base_url: must be https"),
        (("[judge]", "[judge]\nbase_url = 'https://x.com/?k=1'"), "base_url: must be https"),
        (("[judge]", "[judge]\napi_key_env = 'lower'"), "api_key_env: must be an environment"),
        (("[judge]", "[judge]\nmax_calls = 0"), "max_calls: must be between 1 and 10000"),
        (("[judge]", "[judge]\nmax_calls = 2.5"), "max_calls: must be an integer"),
        (("[judge]", "[judge]\ntimeout_s = 0"), "timeout_s: must be between 1 and 600"),
        (("[judge]", "[judge]\ntimeout_s = 'x'"), "timeout_s: must be a number"),
        (("[judge]", "judge = 1\n[x]"), "judge: must be a table"),
        (('kind = "llm"', 'kind = "regex"'), r"criteria\[1\].kind: must be one of"),
        (('name = "correctness"', 'name = "policy"'), "duplicate criterion 'policy'"),
        (('name = "correctness"', 'name = "has space"'), r"criteria\[1\].name: must match"),
        (("weight = 2", "weight = 0"), r"weight: must be between 0.001 and 100"),
        (("scale = [1, 5]", "scale = [5, 1]"), r"scale: must be \[min, max\]"),
        (("scale = [1, 5]", "scale = [0, 11]"), r"scale: must be \[min, max\]"),
        (("scale = [1, 5]", "scale = [1, 'x']"), r"scale: must be \[min, max\]"),
        (("scale = [1, 5]", "scale = [1, true]"), r"scale: must be \[min, max\]"),
        (("scale = [1, 5]", "scale = 5"), r"scale: must be \[min, max\]"),
        (('guidance = "Is the answer right?"', "guidance = ''"), "guidance: must be 1 to 2000"),
        (('terms = ["30 days", "Receipt"]', "terms = []"), "terms: must be a list of 1 to 20"),
        (('terms = ["30 days", "Receipt"]', "terms = [1]"), "terms: must be a list of 1 to 20"),
        (('terms = ["30 days", "Receipt"]', "terms = ['']"), "terms: must be a list of 1 to 20"),
        (('terms = ["30 days", "Receipt"]', "terms = 'a'"), "terms: must be a list of 1 to 20"),
    ],
)
def test_bad_rubrics_are_refused_with_the_key_named(change: tuple[str, str], message: str) -> None:
    old, new = change
    assert old in GOOD
    with pytest.raises(RubricError, match=message):
        parse_rubric(GOOD.replace(old, new, 1))


def test_criteria_must_be_a_list_of_tables() -> None:
    with pytest.raises(RubricError, match="criteria: must be a list of 1 to 20 tables"):
        parse_rubric('name = "x"\ncriteria = [1]\n')
    with pytest.raises(RubricError, match="criteria: must be a list of 1 to 20 tables"):
        parse_rubric('name = "x"\n')


def test_invalid_toml_is_a_rubric_error() -> None:
    with pytest.raises(RubricError, match="not valid TOML"):
        parse_rubric("name = ")


def test_error_never_repeats_the_rejected_value() -> None:
    secret = "https://user:hunter2@example.com"
    with pytest.raises(RubricError) as caught:
        parse_rubric(GOOD.replace("[judge]", f"[judge]\nbase_url = '{secret}'"))
    assert "hunter2" not in str(caught.value)


def test_deep_nesting_is_a_rubric_error() -> None:
    with pytest.raises(RubricError, match="not valid TOML"):
        parse_rubric("x = " + "[" * 200_000)


def test_rubric_over_the_size_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "r.toml"
    path.write_text(GOOD, encoding="utf-8")
    monkeypatch.setattr("llmgrade.rubric.MAX_FILE_BYTES", 10)
    with pytest.raises(RubricError, match="larger than"):
        load_rubric(path)


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:80.evil.com", "http://localhost:80.evil.com", "https://a.test:99999"]
)
def test_a_base_url_with_a_bad_port_is_refused(url: str) -> None:
    with pytest.raises(RubricError, match="base_url"):
        parse_rubric(GOOD.replace("[judge]", f"[judge]\nbase_url = '{url}'"))


def test_a_good_port_is_kept() -> None:
    judge = parse_rubric(
        GOOD.replace("[judge]", "[judge]\nbase_url = 'http://[::1]:11434/v1'")
    ).judge
    assert judge is not None
    assert judge.base_url == "http://[::1]:11434/v1"
