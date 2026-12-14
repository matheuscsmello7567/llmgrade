# Mutation testing (manual)

A test that has never failed proves nothing. `uv run python scripts/mutation.py` applies each mutation below to one file, runs the whole suite with coverage off (so only a failing assertion counts as a kill), then restores the file and checks it by SHA-256 before the next one.

Each mutation is a bug someone could plausibly write: a defense against prompt injection deleted, a limit loosened, a failure counted as a grade, escaping dropped.

## Run of 2026-12-14

37 of 37 mutations killed

| # | Mutation | File | Killed by (first failing test) |
| --- | --- | --- | --- |
| M1 | the fence nonce is not random | `src/llmgrade/prompt.py` | test_prompt.py::test_new_nonce_is_random_hex |
| M2 | an answer may contain the fence | `src/llmgrade/prompt.py` | test_criteria.py::test_answer_holding_the_nonce_is_invalid_not_sent |
| M3 | the judge is not told the answer is data | `src/llmgrade/prompt.py` | test_prompt.py::test_untrusted_fields_are_fenced_with_the_nonce |
| M4 | score outside the scale accepted | `src/llmgrade/verdict.py` | test_verdict.py::test_anything_else_is_invalid[{"score": |
| M5 | true accepted as a score of 1 | `src/llmgrade/verdict.py` | test_verdict.py::test_anything_else_is_invalid[{"score": |
| M6 | extra keys in the verdict accepted | `src/llmgrade/verdict.py` | test_verdict.py::test_anything_else_is_invalid[{"score": |
| M7 | reason not capped | `src/llmgrade/verdict.py` | test_verdict.py::test_reason_is_cleaned_and_capped |
| M8 | one call more than the budget | `src/llmgrade/budget.py` | test_budget.py::test_counts_calls_and_tokens_and_stops_at_the_limit |
| M9 | calls not spaced out | `src/llmgrade/budget.py` | test_budget.py::test_spaces_calls_by_the_minimum_interval |
| M10 | calls not counted (no cap at all) | `src/llmgrade/budget.py` | test_budget.py::test_counts_calls_and_tokens_and_stops_at_the_limit |
| M11 | redirects followed (the key goes to another host) | `src/llmgrade/providers/http.py` | test_http.py::test_redirects_are_not_followed[/see-other-303] |
| M12 | reply size not capped | `src/llmgrade/providers/http.py` | test_http.py::test_bodies_over_the_limit_are_refused |
| M13 | no overall deadline (slow drip wins) | `src/llmgrade/providers/http.py` | test_http.py::test_a_dripping_server_hits_the_overall_deadline |
| M14 | error body read (may echo the key) | `src/llmgrade/providers/http.py` | test_http.py::test_redirects_are_not_followed[/redirect-307] |
| M15 | any URL scheme accepted | `src/llmgrade/providers/http.py` | test_http.py::test_only_http_and_https_are_allowed |
| M16 | rate limit not told apart | `src/llmgrade/providers/common.py` | test_providers.py::test_http_errors_become_fixed_kinds[AnthropicProvider-429-rate_limited] |
| M17 | temperature not pinned to 0 | `src/llmgrade/providers/anthropic.py` | test_providers.py::test_anthropic_request_and_reply |
| M36 | proxy settings from the environment honoured | `src/llmgrade/providers/http.py` | test_http.py::test_proxy_settings_from_the_environment_are_ignored |
| M37 | the key follows the rubric to any host | `src/llmgrade/cli.py` | test_cli.py::test_a_key_goes_to_a_custom_endpoint_only_when_trusted[[judge]\nprovider |
| M18 | plain http allowed to any host (key in clear) | `src/llmgrade/rubric.py` | test_rubric.py::test_bad_rubrics_are_refused_with_the_key_named[change9-base_url: |
| M19 | credentials allowed in base_url | `src/llmgrade/rubric.py` | test_rubric.py::test_bad_rubrics_are_refused_with_the_key_named[change10-base_url: |
| M20 | unknown rubric keys accepted | `src/llmgrade/rubric.py` | test_rubric.py::test_bad_rubrics_are_refused_with_the_key_named[change0-unknown |
| M21 | rubric error repeats the URL | `src/llmgrade/rubric.py` | test_rubric.py::test_error_never_repeats_the_rejected_value |
| M22 | answers too long accepted | `src/llmgrade/answers.py` | test_answers.py::test_bad_lines_are_refused[line7-answer |
| M23 | duplicate answer ids accepted | `src/llmgrade/answers.py` | test_answers.py::test_duplicate_ids_are_refused |
| M24 | budget exhaustion shown as an error | `src/llmgrade/criteria.py` | test_cli.py::test_max_calls_override_skips_the_rest |
| M25 | an invalid verdict counted as a zero | `src/llmgrade/criteria.py` | test_criteria.py::test_llm_invalid_verdict_is_not_a_score |
| M26 | an incomplete run can pass | `src/llmgrade/service.py` | test_cli.py::test_max_calls_override_skips_the_rest |
| M27 | weights ignored | `src/llmgrade/service.py` | test_cli.py::test_demo_offline_matches_the_golden_reports |
| M28 | fake-verdict flag never raised | `src/llmgrade/injection.py` | test_cli.py::test_demo_offline_matches_the_golden_reports |
| M29 | answer excerpt not escaped in HTML (XSS) | `src/llmgrade/render.py` | test_cli.py::test_demo_offline_matches_the_golden_reports |
| M30 | judge reason not escaped in HTML (XSS) | `src/llmgrade/render.py` | test_render.py::test_html_is_escaped_and_locked_down |
| M31 | page without Content-Security-Policy | `src/llmgrade/render.py` | test_cli.py::test_demo_offline_matches_the_golden_reports |
| M32 | Markdown not escaped (links, tables) | `src/llmgrade/render.py` | test_cli.py::test_demo_offline_matches_the_golden_reports |
| M33 | report name may leave the directory | `src/llmgrade/store.py` | test_render.py::test_directory_store_refuses_paths[../evil.md] |
| M34 | anthropic run starts without a key | `src/llmgrade/cli.py` | test_cli.py::test_anthropic_without_a_key_is_a_usage_error |
| M35 | a failed run exits 0 (CI goes green) | `src/llmgrade/cli.py` | test_cli.py::test_demo_offline_matches_the_golden_reports |
