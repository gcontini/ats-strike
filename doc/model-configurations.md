# Model configurations

A running ledger of which provider, model and role combinations have been
tried, and what happened. [`models.toml`](build-server.md#the-provider) says what is
shipped; this page says what is *known to work*, and why the rest does not.

Update it whenever a role changes model or provider, or a provider surprises
you. Since protocol 3 the roles `detect`, `analysis` and `letter` are in
`resources/shared/models.toml` and are overridden with `ATS_SHARED_<ROLE>_<FIELD>`;
older entries name the variables of their time. An entry is only **works** if a real run finished and its output was used.
A failure is recorded with its cause when the cause is known, and with the
exact error name when it is not.

| Status | Meaning |
|---|---|
| **works** | A real run finished and its output was used |
| **fails** | It was tried and failed; the cause is in the notes |
| **unconfirmed** | Configured, but no run has been recorded yet |

## Providers

What each endpoint is known to accept. This is the part that carries over to
the next model you try.

### Alibaba Model Studio (DashScope): Qwen and hosted DeepSeek

Endpoint: `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`, or the
workspace endpoint of the same form shown in the console.

- **works:** Chat Completions honours `thinking_budget` exactly. Probed on
  `qwen3.8-max-0902` on 2026-09-28: a budget of 500 gave 500 reasoning tokens,
  2000 gave 2000, both `finish_reason=stop`.
- **works:** the switches are `extra_body` fields: `enable_thinking`,
  `thinking_budget` and `enable_search`.
- **works:** DeepSeek V4 models served through DashScope do run web search
  (2026-09-27).
- **fails:** the Responses API. It ignored token limits (8242 reasoning tokens
  against a budget of 6500) and heavy calls stalled past 600 s. ats-strike stays
  on Chat Completions.
- Some models cap `max_tokens` at 8192; set it per model when the endpoint
  says so.
- **works:** `max_completion_tokens`, which is what LangChain's `ChatOpenAI`
  sends for `max_output_tokens`. Probed on `qwen3.8-flash` on 2026-10-08: a
  cap of 300 with `thinking_budget = 100` gave 100 reasoning tokens and 303
  output tokens in all, `finish_reason=length`. It counts the thinking too —
  the old `max_tokens` (403 tokens out under the same test) capped the reply
  alone — and it must be larger than `thinking_budget`, or the call is a 400.
- **works:** a strict `json_schema` for `TailoredCVData`, every key required
  and every object closed (`qwen3.8-flash`, 2026-10-08).

### DeepSeek (native)

Endpoint: `https://api.deepseek.com`.

- Model ids: `deepseek-flash` (V4.1-Flash, current) and `deepseek-v4-pro`.
  `deepseek-v4-flash` is still accepted but is a retired name served by
  V4.1-Flash ([pricing page](https://api-docs.deepseek.com/quick_start/pricing),
  checked 2026-10-08).
- `deepseek-v4-pro` is still a model of its own, whatever
  [press reports](https://thenextweb.com/news/deepseek-v4-1-flash-launch-v4-pro-retired-price-cut)
  say about it being routed to V4.1-Flash: on 2026-11-08 `/models` listed it,
  and a call answered `model = deepseek-v4-pro` with a `system_fingerprint`
  different from `deepseek-flash`'s. It is also four to six times slower.
- **fails:** web search. The endpoint accepts a `web_search` tool and runs no
  search; its docs list every built-in tool as ignored (2026-09-27). Search
  needs DashScope-hosted DeepSeek instead.
- In thinking mode DeepSeek ignores `temperature`, so the review role's
  `temperature = 0` has no effect there (per DeepSeek's docs; not yet observed
  here).
- **works:** `function_calling` with `thinking = "off"`, through
  `model_provider = "deepseek"` (`deepseek-flash`, 2026-10-08). With thinking
  on, DeepSeek refuses the forced tool call `function_calling` and
  `json_schema` both send; use `json_mode` there.
- **works:** `json_mode` with thinking on (`deepseek-flash`, 2026-10-08). The
  call succeeds; the reply follows the schema only when the prompt carries it,
  which `json_mode` roles now always do.
- **works:** tool calls that are not forced, with thinking on and
  `parallel_tool_calls` — what the `validation` role sends (`deepseek-flash`
  and `deepseek-v4-pro`, adapticv-ai's bench, 2026-10-19).

### OpenAI

Endpoint: `https://api.openai.com/v1`.

- `gpt-6.1-terra` is a valid API id: listed by `/models` on 2026-11-08, beside
  `gpt-6-luna`, `gpt-6-sol` and `gpt-6.1-sol`.
- **fails:** `gpt-6.1-terra` with `reasoning_effort = max` (2026-11-09, Chat
  Completions): 400 `Unsupported value: 'reasoning_effort' does not support
  'max' with this model. Supported values are: 'none', 'low', 'medium',
  'high', and 'xhigh'.` Its highest is `xhigh`.
- `gpt-6-luna` is a valid API id (released 2026-09-22) and takes
  `reasoning_effort` from `none` to `max`
  ([OpenRouter listing](https://openrouter.ai/openai/gpt-6-luna)).
- **fails (reported, not yet observed here):** `temperature` other than 1 while
  reasoning is on. GPT-5.6-family models answer 400 `Unsupported value:
  'temperature' does not support 0.4 with this model`
  ([OpenAI forum](https://community.openai.com/t/temperature-in-gpt-5-models/1337133/26));
  LiteLLM's [Luna notes](https://docs.litellm.ai/blog/gpt_6_sol_luna) say the
  same for Luna. Fix: `ATS_<ROLE>_TEMPERATURE=1`, or empty to send none.
- **fails (expected):** `presence_penalty` with `api = "responses"`: the
  Responses API has no such parameter, and the openai SDK raises before
  sending (`TypeError`, checked offline 2026-10-08). Leave the client's
  `presence_penalty` unset for a role on the Responses API.
- **fails (expected, not yet observed here):** `enable_search`. It is a
  DashScope parameter, shipped in the `analysis` and `letter` roles'
  `extra_body`. Fix: `ATS_<ROLE>_EXTRA_BODY={}`.
- Do not leave `thinking = "on"` on an OpenAI role: it sends `enable_thinking`,
  which OpenAI does not take. Use `ATS_<ROLE>_THINKING=auto`.
- Chat Completions function calling was reported to need
  `reasoning_effort = "none"`. It did not on `gpt-6.1-sol`: adapticv-ai's
  validators made their `replace_in_*` tool calls with `medium` (2026-10-19).
  The `validation` role sends tools; if a model refuses them while
  reasoning, set its `reasoning_effort` to `none`.

### xAI (Grok)

Endpoint: `https://api.x.ai/v1`, OpenAI-compatible Chat Completions. Not
declared in `.env` or the deploy; the replays of 2026-11-09 passed it as
provider 5 (`MODEL_API_KEY5` / `MODEL_BASE_URL5`).

- Text models listed by `/v1/models` on 2026-11-09: `grok-4.7`, `grok-4.6`,
  `grok-4.5`, `grok-4.3`, `grok-build-0.1` (alias `grok-code-fast-1`) and
  `grok-4.20-0309-reasoning` / `-non-reasoning` / `multi-agent-0309`.
  `/v1/language-models` prices, read as 1/10000 USD per M tokens:
  `grok-4.5` to `grok-4.7` $2 in / $6 out; `grok-4.3` and `grok-4.20` $1.25 /
  $2.50.
- **Usage is miscounted:** xAI's `completion_tokens` leaves the reasoning
  tokens out, and ats-strike subtracts them again, so the log shows a negative
  output (`output=-28495` for 28,827 thinking tokens). A cost total for a
  Grok role is wrong until that is handled.

## Roles

One row per configuration tried, newest first within a role. *Provider* is the
endpoint the call went to: `use_alternate_provider` empty means the
`[provider]` default.

### analysis (JD analysis)

Until 2026-10-08 this role was `summary`, and also wrote the cover letter;
the rows below are its JD-analysis runs. Settings named in the old keys:
`web_search = true` is now `extra_body = { enable_search = true }`,
`json_object` is now `json_mode`.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | `model_provider = deepseek`, Chat Completions, `json_mode`, `thinking = auto`, `reasoning_effort = high`, no temperature, no search, set by `ATS_ANALYSIS_*` overrides | **works** | 2026-11-11 | Twenty-five analyses through `JDValidator.analyze`: all returned a valid `JDAnalysis`, median 18 s a call (`gpt-6-luna` 39 s, `qwen3.8-flash` 104 s). Not shipped. It spreads technical and managerial postings far further apart than `gpt-6-luna` does. |
| DashScope | `qwen3.8-flash` | as the row below | **fails** | 2026-11-11 | `OpenAIPermissionDeniedError` 403 `insufficient_quota`: the model's free quota is exhausted and the account is set to "use free tier only". |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6-luna` | `api = responses`, `structured_output = json_schema`, `reasoning_effort = xhigh`, `thinking = auto`, `temperature = 1`, `extra_body = {}` | **works** | 2026-11-11 | Shipped in `models.toml` since 2026-10-22. Twelve analyses run through `JDValidator.analyze` with the local `.env`: all returned a valid `JDAnalysis`. On the same borderline postings and the same prompt it scored lower than `qwen3.8-flash` (row below), so the `match_percentage` thresholds in the preferences do not mean the same thing on both models. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6-luna` | `api = responses`, `structured_output = json_schema`, `reasoning_effort = xhigh`, `thinking = auto`, `temperature = 1`, `extra_body = {}` | **fails** | 2026-10-09 | `provider_error: … OpenAIAuthenticationError` (HTTP 401) on the first call, from the deployed server. Routing checked: the role resolves to provider 3 and `https://api.openai.com/v1`, and the model, API and settings in the server log match. So OpenAI rejected the provider-3 key for `/v1/responses`. Which reason (invalid key, or a restricted key without the Responses scope) is not yet known. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6-luna` | `reasoning_effort = xhigh`, `thinking = auto`, `temperature = 1`, `web_search = false`, `json_object` | **unconfirmed** | 2026-10-08 | Set after the two failures below. |
| OpenAI, misrouted | `gpt-6-luna` | `use_alternate_provider = 1`, `thinking = on`, `temperature = 0.4`, `web_search = true` | **fails** | 2026-10-08 | `1` means the default provider, so the call went to the DashScope endpoint with the DashScope key. Then 400 `BadRequestError` once routed; the request carried the temperature and thinking switch OpenAI does not take. The error text itself was not read. |
| DashScope | `qwen3.8-flash` | `thinking = on`, `reasoning_effort = max`, `temperature = 0.4`, `extra_body = { enable_search = true }`, `json_mode` | **works** | 2026-11-11 | Shipped in `models.toml` from 2026-10-08 until 2026-10-22, when `gpt-6-luna` replaced it. Re-run with `ATS_ANALYSIS_*` overrides: thirteen analyses through `JDValidator.analyze`, all returned a valid `JDAnalysis`. |
| DashScope | `deepseek-v4.1-flash` | `reasoning_effort = max`, `temperature = 0.4`, `json_object` | **fails** | 2026-10-06 | Both attempts replied with a search-call shape (`{'query': …, 'top_k': 5}`) instead of the analysis: 12 `JDAnalysis` validation errors. |
| DashScope | `deepseek-v4.1-flash` | `reasoning_effort = high`, `temperature = 0.4` | **fails** | 2026-10-06 | `AuthenticationError` on two postings. Cause not recorded. |
| DashScope | `qwen3.7-flash-2026-07-15` | `reasoning_effort = high`, `temperature = 0.4` | **fails** | 2026-09-30 | `PermissionDeniedError` on all 64 requests. Cause not recorded. |
| DashScope | `qwen3.7-flash-2026-07-15` | `reasoning_effort = low`, `temperature = 0.4` | **fails** | 2026-09-29 | Finished (`stop`) but the reply failed `JDAnalysis` validation, twice. |
| DashScope | `qwen3.7-flash-2026-07-15` | `reasoning_effort = low`, `temperature = 0.1` | **fails** | 2026-09-28 | `APIConnectionError` on four requests. |
| DashScope | `qwen3.8-flash` | `reasoning_effort = low`, `temperature = 0.1`, `max_tokens = 3000` or unset | **fails** | 2026-09-28 | Finished (`stop`) but the reply failed `JDAnalysis` validation, twice, on four postings. The analysis schema and prompt were reworked afterwards ("solve errors in analysis", 2026-10-06). |

### letter (cover letter)

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| OpenAI (`use_alternate_provider = 3`) | `gpt-6-luna` | `api = responses`, `reasoning_effort = xhigh`, `thinking = auto`, `temperature = 1`; set in the `ats-strike` Terraform deploy by `ATS_LETTER_API = responses` | **unconfirmed** | 2026-10-22 | Not yet applied or run. `models.toml` ships Chat Completions for this role. A bare `/v1/responses` call with the deploy's provider-3 key on 2026-10-22 returned 200 `completed` (13 in / 5 out); it did not go through ats-strike. |
| DashScope | `qwen3.8-flash` (shipped) | `thinking = on`, `reasoning_effort = max`, `temperature = 0.4`, `extra_body = { enable_search = true }` | **unconfirmed** | 2026-10-08 | Current `models.toml`; split out of `summary`. |

### The six CV steps (`jd_evaluation`, `profile_scoring`, `format_selection`, `cv`, `validation`, `highlight`) — retired

Retired with pipeline v1. From 2026-10-20 it wrote a CV in adapticv-ai's six steps, one role each.
The rows here are adapticv-ai's own bench of 2026-10-19 on the ten quick JDs
of `tests/cv_quality/` (in [ats-integration-tests](https://github.com/gcontini/ats-integration-tests)) — the same prompts, called through `ChatOpenAI` from
that project, not through ats-strike — and ats-strike's shipped setting. Each row
is the whole pipeline: every step on the same model, `reasoning_effort` high
for `profile_scoring` and medium for the other five, no temperature.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` (shipped) | `model_provider = "deepseek"`, `thinking = auto`, reasoning efforts as above | **unconfirmed** | 2026-10-20 | Current `models.toml`; not yet run through ats-strike. |
| DeepSeek, native (adapticv-ai) | `deepseek-flash` | thinking by default, reasoning efforts as above | **works** | 2026-10-19 | 21–27 calls a CV, 3.5–5.9 min, 205k–258k tokens, most of them thinking (9.4k–14.9k on the longest scoring calls). Validation and tool calls (`parallel_tool_calls`) accepted. |
| DeepSeek, native (adapticv-ai) | `deepseek-v4-pro` | the same | **works** | 2026-10-19 | 20–25 calls, 9.7–13.4 min, 282k–354k tokens. The validators made replacements through the tool calls. |
| OpenAI (provider 3, adapticv-ai) | `gpt-6.1-sol` | Chat Completions, reasoning efforts as above | **works** | 2026-10-19 | 20–22 calls, 2.2–3.1 min, 71k–81k tokens. Tool calls with `reasoning_effort = medium` on Chat Completions: the validators made replacements. |

### cv (CV writing) — retired

Retired with pipeline v1. Until 2026-10-20 this role wrote the whole CV in one call, to the
`TailoredCVData` schema, in the generate → review → condense loop; then it
wrote the body and each experience in the six-step pipeline above. The
2026-11-08 rows are the body prompt alone, replayed on the frozen step
artifacts of five ats-strike-data CVs (Hitachi, Klarna, Nysa, T.A.I., Abbott),
then validated with the shipped `validation` role. Each model ran with the old
summary rule (600–800 characters) and the new one (3–4 sentences, 350–550
characters). The other rows are the old loop's.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` (`models.toml`, uncommitted) | `use_alternate_provider = 3`, `reasoning_effort = medium`, Chat Completions, `json_mode`; other steps on `deepseek-flash` | **works** | 2026-11-08 | cv-eval quick with the new summary prompt: 9 of 10 CVs. CV 02 failed in `profile_scoring` on `deepseek-flash`: a list came back with fewer scores than items, and `_merge_scores` raised `zip()` length `ValueError`. On the same 9 CVs against `deepseek-flash`: appeal 56.4 vs 59.5, ai 28.4 vs 28.5, readability 93.0 vs 85.8. The `cv` step averaged 10 s and 454 thinking tokens against 55 s and 11.2k; the whole CV used about 188k tokens against 250k. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` | body and duties, Chat Completions, `reasoning_effort = medium` from `models.toml`; set in the `ats-strike` Terraform deploy by `ATS_CV_MODEL`, `ATS_CV_MODEL_PROVIDER = standard`, `ATS_CV_USE_ALTERNATE_PROVIDER = 3` | **unconfirmed** | 2026-11-08 | Applied to the deployed function (image 1.0.2), then removed on 2026-11-09 with no CV run on it: `cv` stays on `deepseek-flash`, whose summaries target the job better (see the body-only rows). The duties on Terra were tried only in the cv-eval run above. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` | `model_provider = standard`, `reasoning_effort = medium`, `json_mode`, Chat Completions (body only) | **works** | 2026-11-08 | 7 s a body, about 1k thinking tokens. Validation changed none of its 10 summaries; it changed every DeepSeek summary. With the new rule: 424 characters, one sentence in "I", the most fluent of the three, but the thinnest on JD keywords. With the old rule it writes "Experienced in… Skilled in…" lists with no subject. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` | `model_provider = standard`, `reasoning_effort = xhigh`, `json_mode`, Chat Completions (body only) | **works** | 2026-11-09 | 28–38 s a body, about 2k thinking tokens (`max` is refused, see *Providers*). On five postings, against `medium` with the same prompt: the same length (515 characters, under the 600 asked), the same four-sentence shape and the same opening sentence. Validation changed none. More effort did not make it abstract or target the job the way `deepseek-flash` does. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-sol` | `model_provider = standard`, `reasoning_effort = medium`, `json_mode`, Chat Completions (body only) | **works** | 2026-11-09 | 8–13 s a body, about 1.4k thinking tokens. On five postings: 517 characters, four sentences, validation changed one. Close to Terra, a little more abstract ("Work on Alibaba Cloud and GCP combines…"), but it does not name the KEY POINTS the way `deepseek-flash` does. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` | `models.toml` role `cv` (body and summary), `reasoning_effort = medium`, `json_mode`, Chat Completions; the experiences are the new role `duties`, `deepseek-flash` on provider 2 | **unconfirmed** | 2026-11-12 | The writing step now has two roles, `cv` and `duties` (`ATS_DUTIES_*`, `duties_extra_body`). No CV has been run on this split yet. |
| DashScope | `qwen3.8-max` | `thinking = on`, `extra_body = { thinking_budget = 7500 }`, no `reasoning_effort`, `json_mode` (body only) | **works** | 2026-11-09 | 104–149 s a body, about 9k thinking tokens. On five postings: 578 characters, targeted and fluent, but validation changed all five and it still claims work the profile does not show ("partner implementations end to end… to go-live"). Writes `--` as a dash. |
| xAI (provider 5, replay only) | `grok-4.7` | `model_provider = standard`, no `reasoning_effort`, `json_mode`, Chat Completions (body only) | **works** | 2026-11-09 | 149–463 s a body, 18k–32k thinking tokens. On five postings: 592 characters, five sentences, validation changed one. Rich in context, but with abstract subjects ("A customs programme turned a machine learning model…") and an "I am a…" opener. Too slow for the pipeline. Token counts are wrong, see *Providers*. |
| xAI (provider 5, replay only) | `grok-4.3` | `model_provider = standard`, no `reasoning_effort`, `json_mode`, Chat Completions (body only) | **works** | 2026-11-09 | 10–18 s a body, 1.5k–4k thinking tokens. On five postings: 540 characters, validation changed four. Ignores "never two in a row": up to four sentences in a row start with "I". Writes "10 years" for "10+", adds "under high pressure", and claimed "managed scoping, delivery and go live" for a partner-integration job. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-v4-pro` | `model_provider = deepseek`, `reasoning_effort = medium` (body only) | **works** | 2026-11-08 | 119–226 s a body (about 13k thinking tokens), four to six times slower than Flash, and no better: it copies the profile's "Results-driven" and "Proven expertise" word for word. Validation changed 9 of its 10 summaries. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` (shipped) | as shipped (body only) | **works** | 2026-11-08 | About 35 s a body. With the new rule: 521 characters, 3.6 sentences, one in "I" (the old rule gave 734 characters and 2.8). It claims more than the profile backs (AWS, MLOps, "Delivery Manager"), so validation edits every summary. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6-sol` | Chat Completions, `json_schema`, `reasoning_effort = xhigh`, `thinking = auto`, `extra_body = {}`, `max_output_tokens = 24500` | **unconfirmed** | 2026-10-16 | Set after the failure below. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6-sol` | Chat Completions, `json_schema`, `thinking = auto`, `extra_body = { reasoning = { mode = "pro", effort = "xhigh" } }`, `max_output_tokens = 24500` | **fails** | 2026-10-16 | 400 `Unknown parameter: 'reasoning'`. The `reasoning` object is the Responses API's; Chat Completions takes only a top-level `reasoning_effort`, and pro mode (`reasoning.mode = "pro"`) is documented for Responses only ([OpenAI reasoning guide](https://developers.openai.com/api/docs/guides/reasoning)). |
| DashScope | `qwen3.8-max-0902` (shipped) | `json_schema` (strict), `thinking = on`, `extra_body = { thinking_budget = 7500 }`, `max_output_tokens = 24500` | **unconfirmed** | 2026-10-08 | Same room for the reply as the `max_tokens = 17000` before it: the new cap counts the thinking. |
| DashScope | `qwen3.8-max-0902` | `json_schema_strict`, `thinking = on`, `thinking_budget = 7500`, `max_tokens = 17000` | **unconfirmed** | 2026-10-08 | Current `models.toml`. The budget behaviour is confirmed under *Providers*. CVs were produced on 2026-10-06, but the client logs of the time did not record the model id; the server's log did (a CV's `log.log` now records it per call). |
| DashScope | `qwen3.8-max` | `json_schema_strict`, `thinking_budget = 6000`, `max_tokens = 16000`, `temperature = 0.9` | **works** | 2026-09-23 | Generate finished in 133 s with 5610 reasoning tokens, under the budget. The review pass on the same model finished in 42 s. |

### review (CV against the master profile) — retired

Retired on 2026-10-20 with the generate → review loop; the six-step
pipeline's `validation` role replaces it.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | `reasoning_effort = high`, no `thinking_budget`, `temperature = 0`, plain text | **unconfirmed** | 2026-10-08 | Thinking mode makes DeepSeek ignore the temperature (see *Providers*). |
| DashScope | `deepseek-v4-pro-0813` (shipped) | `extra_body = { thinking_budget = 9000 }`, `max_output_tokens = 24000`, `temperature = 0`, plain text | **unconfirmed** | 2026-10-08 | Same room for the reply as `max_tokens = 15000` before. |
| DashScope | `deepseek-v4-pro-0813` | `thinking_budget = 9000`, `max_tokens = 15000`, `temperature = 0`, plain text | **unconfirmed** | 2026-10-08 | Current `models.toml`. The review loop ran on 2026-10-06 (violations listed, CV regenerated); the model id is in the server log. |

### detect (is it a job posting?)

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | `temperature = 0`, `max_tokens = 1000`, `thinking = off`, plain text | **unconfirmed** | 2026-10-08 | `thinking = off` sends `enable_thinking: false`, which DeepSeek's native API does not document. |
| DashScope | `qwen3.8-flash` (shipped) | same settings | **unconfirmed** | 2026-10-08 | Current `models.toml`. |

### highlight (the `**bold**` pass)

From 2026-10-20 the highlight was the last of v1's six CV steps, with
adapticv-ai's prompt, which pipeline 2.0 still ships as its own; the last row
below is the old loop's.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` | `models.toml` roles `v1_highlight` and `v2_highlight`: Responses API since 2026-11-21 (Chat Completions before), `reasoning_effort = medium`, no temperature | **unconfirmed** | 2026-11-21 | Set in `resources/v1/models.toml` and `resources/v2/models.toml` (uncommitted; replaces the `gpt-6.1-sol` of 2026-11-20); no CV run on it yet. The deploy's `terraform.tfvars` no longer sets `ATS_V1_HIGHLIGHT_API` and `ATS_V1_LETTER_API`: `models.toml` says `api = responses` for the roles `v1_letter`, `v1_cv`, `v1_highlight` and `v2_highlight` (the `v1_cv` one never ran on Responses). A one-line JSON call through `v2_highlight` on 2026-11-21 returned 200 and parsed. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` | `api = responses`, otherwise as the `gpt-6.1-sol` row below; `ATS_HIGHLIGHT_MODEL = gpt-6.1-terra` in the `ats-strike` Terraform deploy | **unconfirmed** | 2026-11-08 | Applied to the deployed function with the `cv` change. Until then the live function still ran `gpt-6.1-sol`, though `terraform.tfvars` already named Terra. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-sol` | `api = responses`, `reasoning_effort = medium`, `thinking = auto`, no temperature; set in the `ats-strike` Terraform deploy by `ATS_HIGHLIGHT_MODEL`, `ATS_HIGHLIGHT_MODEL_PROVIDER = standard`, `ATS_HIGHLIGHT_USE_ALTERNATE_PROVIDER = 3`, `ATS_HIGHLIGHT_API = responses` | **unconfirmed** | 2026-10-22 | Not yet applied or run. `models.toml` still ships `deepseek-flash` for this role. `gpt-6.1-sol` ran all six steps in adapticv-ai's bench, but on Chat Completions (see the six CV steps above). A bare `/v1/responses` call with the deploy's provider-3 key on 2026-10-22 returned 200 `completed` (`reasoning.effort = low`, 13 in / 5 out), so the 401 of 2026-10-09 (see *analysis*) is not reproduced; the call did not go through ats-strike. |
| DashScope | `qwen3.8-flash` (shipped) | `thinking = off`, `temperature = 0.1`, `json_object` | **unconfirmed** | 2026-10-08 | Current `models.toml`. |

### cv-eval (`tests/cv_quality`, not a server role)

cv-eval lives in [ats-integration-tests](https://github.com/gcontini/ats-integration-tests). Called by the evaluation scripts directly with the `openai` client, not through
`models.toml`.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| OpenAI (provider 3 keys) | `gpt-6-luna` | Chat Completions, `reasoning_effort = none`, strict `json_schema`, no temperature | **fails** (for this use) | 2026-11-09 | Tried to strip the company header and footer of the 50 test JDs into `jds/stripped/` by returning the first and last line of the role. The call itself is fine (strict `json_schema`, no thinking, 0.5–2.6k tokens in, 15 out), but a single line range cannot skip a company paragraph that sits between the title and the role: it kept "ABOUT THE COMPANY" and similar blocks in many JDs, and kept a values block or a benefits list at the end of others. All 50 were redone by hand. |
| DashScope (provider 1) | `text-embedding-v4` | OpenAI-compatible `/embeddings`, default 1024 dimensions | **works** | 2026-11-09 | The cosine of `cv_eval.py score`, on the Singapore workspace host. The same pair embedded three times gave the identical cosine to six decimals. |

### Pipeline 0.5: cv, review and highlight (`resources/v05/models.toml`)

The roles `v05_cv`, `v05_review` and `v05_highlight`, moved here from the 0.5
line on 2026-12-29 with its settings. The runs are the 0.5 server's own, counted
from the logs of real jobs; none has run through this server yet.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| DashScope | `qwen4-max` (shipped) | role `cv`: `json_schema` (strict), `thinking = on`, `extra_body = { thinking_budget = 7000 }`, `max_output_tokens = 24500` | **works** | 2026-12-29 | Budget lowered from 8000 on 2026-12-07. First logged runs: server 3.2.1, one CV each with the `v05`, `v05-fix` and `v05-zh` packs, 8 calls, all `finish=stop` in 15–98 s. Three of the calls used the whole 7000. |
| DashScope | `qwen4-max` | role `cv`: the same with `thinking_budget = 8000` | **works** | 2026-12-04 | 39 calls in 14 jobs from 2026-12-02: 61 s and 4.7k thinking tokens a call on average. |
| DashScope | `qwen3.8-max-0902` | role `cv`: `json_schema` (strict), `thinking = on`, `thinking_budget` 9000, then 8000 from 2026-12-01, `max_output_tokens = 24500` | **works** | 2026-12-01 | 112 calls in 54 jobs from 2026-11-17: 111 s and 4.4k thinking tokens a call on average. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.2-sol` (shipped) | role `review`: `api = responses`, `reasoning_effort = high`, `max_output_tokens = 24000`, no temperature, plain text | **works** | 2026-12-04 | 26 calls in 8 jobs from 2026-12-03: 36 s and 1.4k thinking tokens a call on average. No temperature 0 on OpenAI, so each round may draw different violations. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` (shipped) | role `highlight`: `api = responses`, `reasoning_effort = medium`, no temperature, `json_mode` | **works** | 2026-12-04 | 47 calls in 39 jobs from 2026-11-17: 25 s a call on average. |

### Pipeline 2.0: compile, validation and allocate (`resources/v2/models.toml`, not served yet)

The roles of `src/pipeline_v2`, called through `ModelSelector` with v2's own `models.toml`.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` (shipped) | role `compile`: `thinking = on`, `extra_body = { thinking_budget = 8000 }`, no `reasoning_effort`, no output cap, plain JSON reply (no structured output) | **works** | 2026-11-18 | S1's base items and stories (`scripts/v2_items.py`): one call per experience, side by side. The real profile (5 experiences, 38 duties): 48–172 s a call, 172 s wall; 9.2k tokens in, 24.7k thinking, 10.4k out; 114 items in 26 stories, 0 dropped, 92–98% of the duty text under verbatim spans; its reply is the store's first layer. The example profile: 76–181 s, 113 items, 1 dropped (a span stitched across a colon). Every reply validated at the first attempt and finished with `stop`; 4 of the 10 calls stopped at exactly the 8,000 budget. |
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` (shipped) | role `compile`, tree shape: the same settings | **works** | 2026-11-19 | S2's competence tree shape (`scripts/v2_tree.py --reshape`): one call sees all 114 items, the profile's fixed sections and the market list (788 terms, 532 requirement names), 33.6k tokens in, 8,000 thinking (the whole budget), 5.4k out, 279 s. Its first reply goes back once with its structural faults, compound names and the asked-often terms no node carries; on the real profile the first reply had 4 compound names and about 60 such terms, and the second reply (in all 2 calls, 537 s, 60.3k in, 16k thinking, 10.9k out) had 0 compound names and 9 misses, 6 of them degrees it was told to skip. Its reply is the tree's 168 nodes. Every shape call stopped at exactly the budget and finished with `stop`; replies of up to 21k characters came back whole. |
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` (shipped) | role `compile`, tree attach: the same settings | **works** | 2026-11-19 | S2's links: one call per experience, side by side, each seeing the whole tree and one experience's items. The real profile, on the reshaped tree: 48–162 s a call, 4.0–4.7k tokens in, 2.1–7.6k thinking (none at the budget), 0.2–0.6k out; 164 links, 0 dropped; its reply is the tree's links. A second attach on the same shape found 87% of the union of links in both runs, lost no level-3 link, and flipped no leaf between proven and ghost. The example: 78–153 s; one call before the "leaves only" prompt line linked 18 times to competences (dropped in code). |
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` (shipped) | role `compile`, pool experience call: the same settings, reply taken as text and parsed by `json.loads` in `pool.py` | **works** | 2026-11-19 | S3's role summary and compact line (`scripts/v2_pool.py`), one call per experience, side by side, before the ladder calls. The real profile: 63–176 s a call, 2.3–3.0k tokens in, 2.9–8.0k thinking (one at the budget), 0.1k out; every role summary stated its whole experience context in 162–177 characters. Its reply is the pool's role summaries and compact lines. |
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` (shipped) | role `compile`, pool ladder call: the same settings, reply parsed as above | **works** | 2026-11-19 | S3's ladders and groups: a long story alone, the others up to four to a call, 12 calls side by side with the profile call. The real profile: 186–214 s a call, 3.4–4.0k tokens in, 8,000 thinking in every call (the whole budget), 0.8–2.0k out, all `finish = stop`; 165 bullets, 13 groups. Groups asked as a list of lists (`[[{...}]]`) broke the JSON in 6 of the 17 calls that wrote groups in three runs on the example profile (a list of groups closed after the first group, or the reply ending after `]]}`), twice in a row on one story; LangChain's lenient parser returns nothing on a mismatched bracket, so through `call_llm(..., dict, ...)` the model was told only "it is not a JSON object" and resent the same reply. Groups asked as a flat list with a `group` number: 0 breaks in the next 26 ladder calls (example, real profile and one recompile), 11 of them writing groups. Its reply is the pool's bullets. |
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` (shipped) | role `compile`, pool profile call: the same settings, reply parsed as above | **works** | 2026-11-19 | S3's skill phrases and summary frames: one call, beside the ladder calls. The real profile: 180 s, 7.9k tokens in, 8,000 thinking (the budget), 1.3k out; 40 skill phrases, 6 frames whose every number code traced. Its reply is the pool's skill phrases and frames. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` (shipped) | role `validation`: v1's settings, `model_provider = deepseek`, `reasoning_effort = medium`, tool calls (`replace_in_duties`) | **works** | 2026-11-19 | S4's pool review (`scripts/v2_pool.py review`): one review per experience, side by side, each shown the profile's experience and its 22–46 pieces with their ids. Four runs on the real profile from the same pool: 15–19 calls, 139–171 s wall, 5–126 s a call, 75–80k tokens in, 93–111k thinking, 4–5k out; 31–41 replacements, an experience sometimes stopping at the 5-round cap. Code refused 5–10 piece replacements for adding printed lines (or, in the first three runs, for changing them); the model retried some in a form that fit, padded one bullet with a clause of its own to keep its lines, and dropped the rest. In long lists it gets the duty number wrong, often by one (up to 6 replacements a run). Run to run it finds different faults: one run flagged an unearned "Led" in all seven pieces of one project, the next flagged none. With v1's prompt it was strict on CV shorthand and plain rewording; with the Interview Defendability Test made a section of the prompt (run 5), 20 replacements and 16 pieces changed instead of 37 and 24, the unearned "Led" still caught. At `medium` it thinks less than S0's `xhigh`. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` (shipped) | role `allocate`: the S0 probe's and S2's settings, `model_provider = deepseek`, `reasoning_effort = xhigh`, reply taken as text and parsed by `json_object` | **works** | 2026-11-19 | S5's allocation (`scripts/v2_allocate.py`): one call per job description, v1's JD evaluation prompt plus a placement block and the tree's 171 node lines. The 10 dev JDs: 41–119 s a call (mean 78), 6.4–8.1k tokens in, 7.5–24.1k thinking (mean 14.4k), 0.7–1.3k out; every reply parsed at the first try, no unknown node, no requirement placed nowhere. Against S2's run of the same JDs on the same settings the point vectors share 0.81 of their mass (0.64–0.94), as S2's two runs shared 0.815 with each other. Its reply is the JD's requirements, each on a tree node. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` (shipped until 2026-12-02) | role `allocate`, quick set (10 JDs) on the fictional candidate's store, run twice: `reasoning_effort = xhigh` | **works** | 2026-12-02 | All 20 replies parsed at the first try, no unknown node. Median 110 s and 101 s a JD, about 15k thinking tokens. The two runs share 0.774 of their points mass: its own noise. Yardstick hits 0.842 and 0.851 (cv-eval requirements, keyword match). Allocate-only comparison, `out/allocate-models/comparison.md`. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6-luna` | role `allocate`: `api = responses`, `reasoning_effort = xhigh`, no temperature | **works** | 2026-12-02 | Quick set, 10 JDs: all parsed at the first try. Median 81 s (the fastest of the six), 11.7k thinking. Shares 0.737 of its points mass with `deepseek-flash`; yardstick hits 0.749. Not shipped. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` | role `allocate`: `api = responses`, `reasoning_effort = xhigh`, no temperature | **works** | 2026-12-02 | Quick set, 10 JDs: all parsed at the first try. Median 209 s, 7.0k thinking. Shares 0.726 with `deepseek-flash`; yardstick hits 0.741. Not shipped. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-sol` | role `allocate`: `api = responses`, `reasoning_effort = xhigh`, no temperature | **works** | 2026-12-02 | Quick set, 10 JDs: all parsed at the first try. Median 254 s, 9.1k thinking. Shares 0.707 with `deepseek-flash`; yardstick hits 0.768 (second best). Not shipped. |
| Alibaba Model Studio (`use_alternate_provider = 4`) | `qwen3.8-flash` (shipped from 2026-12-02) | role `allocate`: `thinking = on`, `reasoning_effort = xhigh`, `temperature = 0.4`, Chat Completions | **works** | 2026-12-02 | Quick set, 10 JDs: all parsed at the first try. Median 197 s, 19.0k thinking (the most). Shares 0.709 with `deepseek-flash`; yardstick hits 0.884 (highest). Shipped in `resources/v2/models.toml` on the user's decision of 2026-12-02; not yet deployed. Provider 1 (DashScope default) fails: 403 `insufficient_quota`, free quota exhausted, on 2026-12-02. |
| Alibaba Model Studio (`use_alternate_provider = 4`) | `qwen3.8-flash` (shipped, release settings) | role `allocate`: `thinking = on`, `reasoning_effort = medium`, `temperature = 0`; `terraform.tfvars` sets `ATS_V2_ALLOCATE_REASONING_EFFORT` and `ATS_V2_ALLOCATE_TEMPERATURE` for this release | **works** | 2026-12-02 | One test call through the shipped config, one quick-set JD: parsed at the first reply, 50 s, 6.1k thinking. Not a comparison. |
| Alibaba Model Studio (`use_alternate_provider = 4`) | `qwen3.7-flash` | role `allocate`: as `qwen3.8-flash` above | **works** | 2026-12-02 | Quick set, 10 JDs: 8 parsed at the first try, 2 after the one correction; none failed. Median 70 s, 7.3k thinking. Shares 0.599 with `deepseek-flash`, the lowest; 13.5% of importance lands nowhere (the others 0–2%); yardstick hits 0.732. Provider 4 refuses `reasoning_effort = max` (400, "must be one of none, minimal, low, medium, high, xhigh"). Provider 1 fails as for `qwen3.8-flash`. Not shipped. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` (until 2026-11-21) | role `varnish`: the S0 probe's pick settings, `model_provider = deepseek`, `reasoning_effort = xhigh`, reply taken as text and parsed by `json_object` | **works** | 2026-11-19 | S8's varnish (`scripts/v2_varnish.py`): three calls per CV one after the other, on the 10 dev JDs (30 calls). Pick (one stored wording per slot, one title per experience): 72–130 s, 15–29k thinking, 1.5–2.4k tokens in. Headline and sentence: 5–17 s, 1.0–3.6k thinking. Terms in (replacements putting the job's missing terms into the summary and bullets): 33–116 s, 7–27k thinking, up to 3.4k in. Per CV 135–257 s, 6.7–7.1k in, 28–58k thinking, 0.2–0.4k out. Every reply parsed at the first try and finished with `stop`. Code refused 1 of 37 replacements (a job term not offered) and no sentence. The terms call writes terms in as labels when it can ("Problem Solving: fixed a memory leak", "with Product Mindset"), and rewrote the job title at the head of the summary in 2 CVs (a third try refused), so the summary no longer opens with the headline. Its replies are the CVs' picks, headline, sentence and replacements. |
| Alibaba Model Studio (`use_alternate_provider = 4`) | `qwen3.8-max` (until 2026-11-22) | role `varnish` of v2: `thinking = on`, `extra_body = { thinking_budget = 8000 }`, no `reasoning_effort`, Chat Completions, reply taken as text and parsed by `json_object` | **works** | 2026-11-21 | Full CVs on one dev JD (Robert Half), pipeline 2.0 with the cached pool: three calls, pick about 99 s, headline about 86 s, terms about 167 s (the whole 8,000 thinking budget), 4.5k, 3.8k and 8k thinking; every reply parsed at the first try. Against `deepseek-flash` on the same prompts: plainer keywords and a sentence that closes the summary, 2 and 5 term edits in two runs against 3, 335-433 s a CV against 285-349 s. It still swapped a named role for a keyword once ("Business Analysts" -> "business stakeholders"). |
| Alibaba Model Studio (`use_alternate_provider = 4`) | `qwen3.8-max` | role `varnish` of v2 with the compose call (each full experience's bullets, order, wording and linking edits): `thinking = on`, `extra_body = { thinking_budget = 8000 }`, then `9000`; one run with `temperature = 0` | **works** | 2026-11-22 | Two dev JDs (Abbott, Eligo), five runs and one at temperature 0. The compose call ends at the whole thinking budget in nearly every run (8,000 and 9,000 alike, 150-200 s), so its linking edits are few and come and go: 0-4 a CV; the repeated project list was replaced in 1 of 6 Abbott runs and 5 of 6 Eligo runs. Temperature 0 replaced it in both CVs but made 1-2 edits and took 478-513 s a CV. One empty reply (3.8 s), retried. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-sol` (shipped until 2026-12-02) | role `varnish` of v2 (compose and terms in): `api = responses`, `reasoning_effort = high`, no `thinking`, no `extra_body`; reply taken as text and parsed by `json_object` | **works** | 2026-11-22 | Two dev JDs, one run (then with the headline too): compose 70-145 s with 3.4-7.2k thinking (no cap reached), headline 11-27 s, terms 26-40 s; a CV in 229-273 s against Qwen's 410-513 s. 6 and 9 compose edits, none refused, the repeated project list replaced in both CVs ('the three projects above'). It overdid 'the' -> 'a' ('A Result Distribution System'); the prompt's rule was narrowed the same day. Its terms call swapped 'vendor coordination' for 'stakeholder management' in both CVs. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.2-sol` | a bare `/v1/responses` call with the deploy's provider-3 key, no role | **works** | 2026-12-02 | A bare call with `reasoning.effort = high` completed (13 in, 5 out) once the project was given access; earlier the same day it failed with `model_not_found` (no access), and `/models` did not list it. Now `/models` lists it with `gpt-6-luna`, `gpt-6-sol`, `gpt-6.1-sol` and `gpt-6.1-terra`. The id is the one OpenAI's [GPT-6.2 announcement](https://openai.com/index/introducing-gpt-6-2-astra-sol/) gives; it prices Sol as GPT-6.1 Sol's and names no 6.2 Terra or Luna. Not yet run as a role. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.2-astra` | as `gpt-6.2-sol` above | **fails** | 2026-12-02 | The same `model_not_found`. |
| Default provider (`MODEL_API_KEY`, DashScope) | `qwen4-max` | a bare `/chat/completions` call, `temperature = 0`, `max_tokens = 16`, no thinking switch sent; the reachability test | **works** | 2026-12-02 | HTTP 200 in 2.4 s, reply `OK`, 29 in / 14 out (11 reasoning). The model of v0.5's `cv` (`RESUMIX_CV_MODEL` in its terraform.tfvars, over `qwen3.8-max-0902`). Not yet run as a role. |
| Model Studio (`use_alternate_provider = 4`) | `qwen4-max` | a bare `/chat/completions` call on `MODEL_API_KEY4` / `MODEL_BASE_URL4`, the same request | **works** | 2026-12-02 | HTTP 200 in 2.8 s, reply `OK`, 29 in / 14 out (11 reasoning). The model of v2 `headline` (`temperature = 0.9`, `thinking_budget = 6000`). Not yet run as a role. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-sol` (shipped until 2026-12-02) | role `varnish` of v2, as shipped (`api = responses`, `reasoning_effort = high`); cv-eval quick set through `/v2`, 10 JDs, `ATS_V2_VARNISH_*` overrides in the shell for the arms below | **works** | 2026-12-02 | 0 of 10 CVs failed, no reply rejected. Compose: median 123 s, 5.0k thinking, 33 of 33 full experiences composed, 86 edits applied, none refused. Terms in: 45 requirements offered, 9 replacements applied, none refused, median 30 s. cv-eval (judge `claude-opus-5-5`): appeal 61.1, ai 23.5, readability 86.6, cosine 47.5, invented 1.1. The baseline of the varnish comparison. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.2-sol` | role `varnish`: only `ATS_V2_VARNISH_MODEL = gpt-6.2-sol`, the rest as shipped | **works** | 2026-12-02 | Same run: 0 of 10 failed, no reply rejected. Compose: median 136 s, 4.1k thinking, 33 of 33 composed, 143 edits applied, 1 refused. Terms in: 48 offered, 13 applied, none refused, median 55 s. cv-eval: appeal 60.3, ai 25.2, readability 91.1, cosine 47.2, invented 1.6. Shipped in `resources/v2/models.toml` and set in `terraform.tfvars` by `ATS_V2_VARNISH_MODEL`, on the user's decision of 2026-12-02; not yet deployed. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6.1-terra` | role `varnish`: only `ATS_V2_VARNISH_MODEL = gpt-6.1-terra` | **works** | 2026-12-02 | Same run: 0 of 10 failed, no reply rejected. Compose: median 65 s, 3.6k thinking, 32 of 32 composed, 134 edits applied, none refused. Terms in: 42 offered, 7 applied, none refused, median 28 s. cv-eval: appeal 61.1, ai 20.0, readability 87.2, cosine 46.2, invented 1.4. Not shipped. |
| OpenAI (`use_alternate_provider = 3`) | `gpt-6-luna` | role `varnish`: only `ATS_V2_VARNISH_MODEL = gpt-6-luna` | **works** | 2026-12-02 | Same run: 0 of 10 failed, no reply rejected. Compose: median 68 s, 9.0k thinking, 32 of 32 composed, 63 edits applied (the fewest), none refused. Terms in: 58 offered, 14 applied, none refused, median 25 s, 3.6k thinking. cv-eval: appeal 59.2, ai 24.9, readability 83.0, cosine 45.2, invented 1.2. Not shipped. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | role `varnish`: `ATS_V2_VARNISH_MODEL = deepseek-flash`, `_MODEL_PROVIDER = deepseek`, `_USE_ALTERNATE_PROVIDER = 2`, `_API` empty (Chat Completions), `reasoning_effort = high` | **works** | 2026-12-02 | The first 5 CVs only (the run was stopped there to save the judge's quota): 0 failed, no reply rejected. Compose: median 142 s, 24.6k thinking, 16 of 16 composed, 65 edits applied, none refused. Terms in: 30 offered, 15 applied, none refused, median 129 s, 23.8k thinking. cv-eval over those 5 CVs: appeal 54.8, ai 23.8, readability 82.2, cosine 43.8, invented 1.2. Not shipped. |
| Alibaba Model Studio (`use_alternate_provider = 4`) | `qwen3.8-flash` | role `varnish` | **unconfirmed** | 2026-12-02 | Planned in the same comparison, not run (stopped to save the judge's quota). |
| Alibaba Model Studio (`use_alternate_provider = 4`) | `qwen3.8-max` (shipped) | role `headline` of v2 (headline and the summary's sentence): `thinking = on`, `temperature = 0.9`, `extra_body = { thinking_budget = 9000 }` | **unconfirmed** | 2026-11-22 | Split from `varnish` so the headline keeps Qwen while compose and terms in go to `gpt-6.1-sol`. Not run yet at 0.9. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` (shipped) | role `highlight` of v2: v1's settings for the role, `model_provider = deepseek`, `reasoning_effort = medium`; `common`'s highlighter and prompt, reply taken as a `dict` | **works** | 2026-11-19 | S9's highlight (`scripts/v2_varnish.py`), one call per CV after the varnish, on the 10 dev JDs: 53–112 s (mean 80), 4.1–7.8k tokens in, 11–28k thinking (mean 18k), 1.1–1.3k out; every reply finished with `stop` and kept its words but one bullet (1 of 366 texts, put back unmarked). It follows the prompt's counts: 2 skills bold in 10 of 10, 5 bullet phrases in 9 (4 in one), 9–10 italics, nothing bold in a summary or role summary; it leaves the compact lines plain (the prompt names only role summaries and duties). 22 of the 49 bullet bold phrases match no keyword of the key points (tool names, "RACI matrices") and some is generic ("delivery", "costs", "issues"); no metric is bold, where v1 bolds "2-hour RTO" or "10 days". The bold cost one CV 0.7 of a line and caused no fit step. Prompt tuned the same day (whole job keywords only, fewer when fewer appear whole), replayed on the same inputs: 2.6 bullet bolds per CV, all whole keywords (v1's inputs: 2.2, 20 of 22, was 17 of 50). |

### S0 probe of CV pipeline 2.0 (`out/probe-s0`, not server roles)

Called through `ModelSelector` with the probe's own `probe_models.toml`, not the server's
`models.toml`.

| Provider | Model | Settings | Status | Date | Notes |
|---|---|---|---|---|---|
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` | role `compile`: `thinking = on`, `extra_body = { thinking_budget = 7500 }`, no `reasoning_effort`, no output cap, plain JSON reply (no structured output) | **works** | 2026-11-12 | Cut a profile into base items (5 calls, 75–163 s) and built a competence tree (2 calls, about 175 s each); the replies are the probe's store. Replies of up to 18k characters came back whole (`finish = stop`). A call often stops at exactly the budget. |
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` | the same, with `thinking_budget = 12000` | **works** | 2026-11-12 | Wrote a pool of CV bullets: 10 calls, 214–272 s each, against 159–174 s at 7,500 on the same task. Eight of the ten stopped at exactly the budget again and the other two within 800 tokens of it: the model spends what it is given. On another task, a call at 15,000 used 6,231 and did no better than at 7,500. No gain seen for the extra time; the probe goes on at 8,000. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | role `validation`: `model_provider = deepseek`, `reasoning_effort = xhigh`, tool calls (`replace_in_duties`) | **works** | 2026-11-12 | `cv_review.review` with the 25–52 pool bullets of one experience passed as its duties: 2–4 rounds, 15–118 s a round, 3k–24k thinking tokens. 22 replacements on 181 lines, 13 for exaggeration and 9 for syntax. It corrected a claim in one wording and left the same claim in another wording of the same story, and some replacements take a line past the length it was told to keep. |
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` | role `compile`, `thinking_budget = 8000` | **works** | 2026-11-12 | Rewrote two merged stories and five bullets a reader had marked wrong: 4 calls, 153–161 s, every one at exactly 8,000 thinking tokens. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | the same settings, given only the new bullets of one story as the duties | **works, misused** | 2026-11-12 | Shown one story's alternative wordings on their own, it read them as one fact told again and again and replaced 7 of 23 with facts of other stories. Shown the whole experience, with edits allowed only on the new bullets, it made 3 edits and none of that. A pool review needs to be told that a story's bullets are alternatives. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | role `allocate`: `model_provider = deepseek`, `reasoning_effort = xhigh`, plain JSON reply | **works** | 2026-11-12 | The JD evaluation prompt with a placement section (each requirement onto a node of a competence tree): 20 calls, 66 s mean, 5.7k–24k thinking tokens. Two runs on the same JD agree on 0.83 of the placed importance on average (0.66–0.91). |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | role `pick`: as `allocate` | **works** | 2026-11-12 | Picks one of two stored wordings per bullet of an assembled CV and lists slots that state the same fact: 16 calls, 73 s mean. |
| DashScope, Beijing workspace (`use_alternate_provider = 4`) | `qwen3.8-max` | role `headline`: `thinking = on`, `temperature = 0.9`, `extra_body = { thinking_budget = 3000 }`, plain JSON reply | **works** | 2026-11-12 | A job title and one summary sentence per CV: 10 calls, 36 s mean, every one at exactly 3,000 thinking tokens. |
| DeepSeek (`use_alternate_provider = 2`) | `deepseek-flash` | role `validation`, tool calls (`replace_in_body`), v1's body review | **works** | 2026-11-12 | 10 CV bodies (job title, summary, skills): 23 calls, 1–5 edits per body, most for claims the profile does not back. |

## Recording a result

Add a row under the role, with the provider, the exact model id, the settings
that differ from `models.toml` (including any `ATS_<ROLE>_*` override), the
date and the outcome. For a failure, the error name from the job log
(`provider_error: … PermissionDeniedError`) or the server's own line for it
(a CV's `log.log` carries every one) belongs in the notes; the cause belongs there
once it is known. Never record keys, workspace URLs or request payloads.
