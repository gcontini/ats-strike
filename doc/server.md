# ats-strike server

The compute half of ats-strike: it turns a job description into tailored CV
data, compiles LaTeX into a PDF, analyses postings and writes cover letters.

It holds your provider API keys and a set of default prompts. Everything
else — your profile, your contact details, your preferences, your images —
arrives with each request, as the *pack* of files the client sends from its
server folder, and is thrown away when it ends. There is no database and no
user accounts.

`cv_server` speaks [protocol 3](protocol.md) — request reading, auth, sessions,
the event stream. A pipeline (`pipeline_v2` or `pipeline_v05`) makes the CV, and
`shared` checks and analyses the posting and writes the letter. The protocol
knows no prompt, role or step, so the same `cv_server` runs in front of every
pipeline.

It does keep one thing, on the filesystem: a session per CV job under
`ATS_WORK_DIR` — every event the job wrote, its finished PDF included.
Writing a CV takes minutes, so `POST /v3/cv` answers immediately and the client
follows the session as it grows. It waits there until the client says it has
everything, or until it is older than `ATS_SESSION_TTL_DAYS`.

---

## Run it

```bash
docker build -t ats-strike-server .
docker run --rm -p 8080:8080 --env-file .env ats-strike-server
curl localhost:8080/healthz
```

Or, from a checkout:

```bash
uv sync
uv run ats-strike
```

The image is ~780 MB, almost all of it the LaTeX toolchain. It runs as any
uid, needs no volume, and works with a read-only root filesystem as long as
`/tmp` is writable (`docker run --read-only --tmpfs /tmp:exec`). `exec` on
that tmpfs is required: `pdflatex` writes and then reads back its font cache
there. A tmpfs also means a session does not survive a restart — mount a
volume, or a bucket, at `ATS_WORK_DIR` if you want it to.

`docker compose up --build` from this directory does the same with the
settings below already wired.

---

## Configure it

### API keys

The server calls one model per job. The endpoint is declared once, in the
`[provider]` table of each `models.toml`; the key itself comes from the
environment. A role that sets `use_alternate_provider = N` calls endpoint N
instead. As shipped the roles use endpoints 1 to 4, and the server builds every
role at startup, so it needs all four:

```bash
MODEL_API_KEY=sk-...
MODEL_BASE_URL=https://dashscope-intl.aliyuncs.com/compatible-mode/v1
MODEL_API_KEY2=sk-...
MODEL_BASE_URL2=https://api.deepseek.com
MODEL_API_KEY3=sk-...
MODEL_BASE_URL3=https://api.openai.com/v1
MODEL_API_KEY4=sk-...
MODEL_BASE_URL4=https://<workspace>.maas.aliyuncs.com/compatible-mode/v1
```

Any OpenAI-compatible endpoint works — OpenAI, OpenRouter, DeepSeek, a local
Ollama. Switching providers is just replacing those values in `.env`;
`models.toml`'s `[provider]` table names the same variables and doesn't need
to change.


| Role | What it does | Shipped as |
|---|---|---|
| `detect` | JD detection, a one-word YES/NO | `deepseek-flash` (provider 2), thinking **off**, 1000 max output tokens |
| `analysis` | JD analysis | `gpt-6-luna` (provider 3), Responses API, pro mode, `xhigh` effort |
| `letter` | Cover letters | `gpt-6-luna` (provider 3), `xhigh` effort |
| `compile` | The store, once per profile | `qwen3.8-max` (provider 4), thinking on, 8000 thinking tokens |
| `review` | Checking the store's bullets against your profile | `deepseek-flash` (provider 2), medium effort |
| `allocate` | The posting's requirements placed on your competences | `qwen3.8-flash` (provider 4), thinking on, temperature 0 |
| `varnish` | Composing the bullets, and the posting's terms into them | `gpt-6.2-sol` (provider 3), Responses API, high effort |
| `headline` | The headline and the summary's sentence | `qwen4-max` (provider 4), temperature 0.9 |
| `highlight` | The `**bold**`/`*italic*` keyword pass | `gpt-6.1-terra` (provider 3), Responses API, medium effort |
| `v05.cv` | Pipeline `v05`: writing the CV | `qwen4-max` (provider 1), thinking on, 7000 thinking tokens |
| `v05.review` | Pipeline `v05`: checking the CV against your profile | `gpt-6.2-sol` (provider 3), Responses API, high effort |
| `v05.highlight` | Pipeline `v05`: the keyword pass | `gpt-6.1-terra` (provider 3), Responses API, medium effort |

See [CV pipeline 2.0](CV-PIPELINE-V2.md) and [CV pipeline 0.5](cv-pipeline-v05.md)
for what the steps do.

Each key of a role — `model`, `model_provider` (`standard` or `deepseek`),
`api` (`chat_completions` or `responses`), `structured_output`,
`temperature`, `thinking`, `reasoning_effort`, `max_output_tokens`,
`extra_body` and `use_alternate_provider` — can also be overridden with an env
var, without editing `models.toml`. Handy for a Docker deployment:

```bash
ATS_V2_VARNISH_MODEL=qwen-max
ATS_V2_VARNISH_TEMPERATURE=0.2
ATS_V2_VARNISH_API=chat_completions
ATS_V2_VARNISH_EXTRA_BODY={"thinking_budget": 4000}
ATS_V2_VARNISH_USE_ALTERNATE_PROVIDER=4
ATS_SHARED_LETTER_EXTRA_BODY={}
```

`EXTRA_BODY` is JSON and replaces the whole table: it carries what only one
provider understands, such as DashScope's `thinking_budget` and
`enable_search`. An empty value drops a key, as if `models.toml` never
declared it — an empty `TEMPERATURE` sends none, for an endpoint that rejects
one (OpenAI's reasoning models). Nothing checks that a combination suits your
endpoint; the comments in `models.toml` list the known traps.

The pattern is `ATS_SHARED_<ROLE>_<FIELD>` for `DETECT`, `ANALYSIS` and
`LETTER`, `ATS_V2_<ROLE>_<FIELD>` for `COMPILE`, `REVIEW`, `ALLOCATE`,
`VARNISH`, `HEADLINE` and `HIGHLIGHT`, and `ATS_V05_<ROLE>_<FIELD>` for `CV`,
`REVIEW` and `HIGHLIGHT`; see `.env.example`. A request can do the same for one
analysis, letter or `v05` CV with `extra_body.<role>` in its `settings`,
which replaces every setting of that role.

Model calls go through LangChain. Setting `LANGSMITH_TRACING` sends every
prompt — your profile included — to LangSmith; leave it unset unless you mean
to.

### Environment

| Variable | Default | What it does |
|---|---|---|
| `PORT` / `HOST` | `8080` / `0.0.0.0` | Where uvicorn listens |
| `WEB_CONCURRENCY` | `1` | uvicorn worker processes |
| `ATS_API_TOKEN` | unset | Bearer token clients must send. **Unset means no auth.** |
| `ATS_RESOURCES` | baked in | Directory of replacement prompts/`models.toml` for the shared calls, in the sub-folder `shared/` |
| `ATS_WORK_DIR` | system temp | Where CV sessions are kept, one directory of events each |
| `ATS_SESSION_TTL_DAYS` | `1` | Days a session nobody acknowledged is kept after its last event |
| `ATS_MAX_CONCURRENT_JOBS` | `10` | Requests in flight; the rest get `429` |
| `ATS_LATEX_TIMEOUT` | `120` | Seconds before a compile is killed (read by the pipeline) |
| `ATS_MAX_PART_BYTES` | `2000000` | Cap on any one uploaded file |
| `ATS_JD_MIN_CHARS` / `_MAX_CHARS` | `500` / `30000` | Length band for the free JD check |
| `ATS_LOG_LEVEL` | `INFO` | Logging level |

### Prompts and the template

The prompts and `resume.tex.jinja` ship inside the image. To change those of
detect, analysis and letter permanently, mount a directory with your versions
and set `ATS_RESOURCES` to it; they are read from its `shared/` sub-folder,
laid out as `resources/shared`:

```text
$ATS_RESOURCES/
└── shared/
    ├── sys_prompt_letter.txt
    └── models.toml
```

Anything missing there falls back to the built-in copy. The pipeline's prompts
and template are not read from there. To change any of them for one request,
send them in the pack — that is what the client does with every file in its
server folder.

### Auth

Set `ATS_API_TOKEN` and every `/v3/...` call must send
`Authorization: Bearer <token>`. `/healthz` stays open so a platform probe
works. With no token set the server is open to anyone who can reach it, which
is only reasonable on a private network.

---

## The API

The server speaks [protocol 3](protocol.md). That page describes the shapes,
the endpoints and what each endpoint does. This section covers only what is
particular to this server.

The server listens on `http://localhost:8080` by default (see `PORT` and
`HOST`). FastAPI's interactive OpenAPI page is at `/docs`.

### Pipelines

Every call is under `/v3`. The form field `pipeline` of `POST /v3/cv` and
`POST /v3/cv/render` picks what makes the CV: `v2` or `v05`. It has no default:
without it, or with another name, the answer is a `400 bad_part` listing the
names. The `jd/detect`, `jd/analysis` and `letter` calls are in no pipeline and
take no such field. `/healthz` names each model role after its pipeline, or
`shared`: `"v2.compile"`, `"shared.letter"`.

### Files and settings

What pipeline `v2` and the shared calls read from a [protocol](protocol.md)
request; `v05` has [its own list](cv-pipeline-v05.md#files). Anything not named here is ignored.

| Pack file | Becomes |
|---|---|
| `candidate_profile.json` | the candidate's profile (JSON object). Needed by analysis, CV, letter |
| `candidate_data.json` | what the template prints: name, contact details. Needed by CV and letter |
| `candidate_preferences.md` | your preferences. Needed by analysis |
| `sys_prompt_<name>.txt` | that prompt: `analysis`, `letter`, or [one of the pipeline's](CV-PIPELINE-V2.md#61-changing-prompts-for-one-request) |
| `resume.tex.jinja` | the template |
| top-level `*.png`, `*.jpg`, `*.jpeg` | images, under their own file name, merged over the shipped ones |
| `cache/items.json`, `cache/tree.json`, `cache/pool.json` | the pipeline's store |

Text is UTF-8 with a BOM stripped; a needed file that is missing is `400
missing_part`; one that is not UTF-8, not JSON or not a JSON object is `400
bad_part`. `job_description.txt` is decoded with undecodable bytes replaced.

The only setting read is `extra_body`: role → JSON object, that role's request
settings for this request, replacing everything `models.toml` gives it. The
analysis takes `analysis`, the letter `letter`. Pipeline `v2` reads no settings;
`v05` reads [`pages` and its own roles](cv-pipeline-v05.md#settings).

### What a request may carry

The server checks every request before doing any work:

- Each name must be relative: no leading `/`, no `..` part, no backslash, and
  not empty. Otherwise the answer is `400 bad_part`.
- More than 200 files in `pack` and `job` together is a `400`, before anything
  is read.
- Any one file larger than `ATS_MAX_PART_BYTES` (2 MB) is a
  `413 part_too_large`.
- `settings` that is not a JSON object is a `400`.

### Request ids and log lines

When a request has no usable `X-Request-Id`, the server makes up a
12-hex-character id. Every line the server logs carries the request id. A CV
session's id also names its directory under `ATS_WORK_DIR`. That is why the
server accepts an inbound id only if it matches the protocol's pattern: any
other id could write somewhere the server was not asked to.

A `log` item's text has the form `<ts ISO-8601 seconds, UTC> <LEVEL padded to
7> [<stage>] <message>`. Token usage is a log line too. The server appends one
like this:

```text
2026-11-13T09:46:12+00:00 INFO    [run] Σ 21 model call(s), 961.4s | input=48211, thinking=30117, output=9822
```

It is the last log item before a CV job's `done` or `error` event. It is also
the last item of a REST reply, when the request made at least one model call.

### The calls

- **`/healthz`** reports `"status": "degraded"` when `pdflatex` is missing.
- **`jd/detect`** runs structural checks first: a length band
  (`ATS_JD_MIN_CHARS` … `_MAX_CHARS`, 500–30000 by default) and no binary
  payload. Only if those checks pass does it make one small model call. It
  ignores `pack` and `settings`.
- **`jd/analysis`** makes one small model call. It scores the posting against
  the pack's `candidate_profile.json` and `candidate_preferences.md`, with up
  to three calls, the validation error fed back between them. Its `items` are
  the request's log lines, with the `Σ` line last.
- **`cv`**, when it writes a CV, takes minutes of model calls, and the first
  one of a profile builds the store too. A job that holds only `steps/...` is
  written again.
- **`cv/render`** makes one `pdflatex` run with the pack's template and images.
  The rendered `.tex` is dated at render time, so rendering yesterday's
  document dates it today.
- **`letter`** makes one small model call, and a second when the letter is not
  180–450 words of plain ASCII. The job's `analysis.json` makes the
  letter more targeted. It also enables web research about the
  employer, when the endpoint supports it.

```bash
curl -F job=@job_description.txt localhost:8080/v3/jd/detect
curl -F job=@job_description.txt \
     -F pack=@candidate_profile.json -F pack=@candidate_preferences.md \
     localhost:8080/v3/jd/analysis
curl -F pipeline=v2 -F job=@cv.json -F pack=@resume.tex.jinja localhost:8080/v3/cv/render
curl -F pipeline=v2 -F job=@cv_edited.tex\;filename=cv.tex     localhost:8080/v3/cv/render
curl -F job=@job_description.txt -F job=@analysis.json \
     -F pack=@candidate_profile.json -F pack=@candidate_data.json \
     localhost:8080/v3/letter

ID=$( (echo v2; cat job_description.txt) | sha256sum | cut -c1-64)
curl -s -H "X-Request-Id: $ID" -F pipeline=v2 -F job=@job_description.txt \
     -F pack=@candidate_profile.json -F pack=@candidate_data.json \
     localhost:8080/v3/cv
curl -sN localhost:8080/v3/cv/$ID/events      # the job, to its last event
curl -s -X DELETE localhost:8080/v3/cv/$ID    # once everything is saved
```

### CV sessions

- The first event of every session is `status: "started"`. After that, each
  `status` is the name of the step that is starting, and `detail` is one line
  about the step that just finished. An identical consecutive status is not
  repeated.
- When nothing else is sent for 15 seconds, the stream sends a `: ping` line.
- A session nobody acknowledged is kept for `ATS_SESSION_TTL_DAYS` (1 by
  default) after its last event. Expired sessions are deleted before a POST
  looks for its id, so an expired session is never found.
- `DELETE` answers `409 job_not_ready` while the job runs. The job's worker is
  still writing in the session's directory, and a new session for the same
  posting would use that same directory.
- If the server restarts while a job is running, the job ends with
  `503 unavailable`.

### What a CV stores

- **A written CV** stores `step` `cv.json` (the merged document, written with
  `indent=2` and `ensure_ascii=False`), `step` `cv.tex` and `cv` `cv.pdf`, plus
  the job's steps as `steps/<name>.json`. Its store is built once per profile and
  travels as `CACHE` `step` items: `items.json`, `tree.json` and `pool.json`.
  Each is stored as soon as it is built. `pool.json` is stored again when a
  load puts a bullet on another rung. Every pack sends these files back
  (`cache/items.json`, and so on), and the pipeline builds only the files the
  pack lacks, in that order; a missing `items.json` also builds the tree again, since the leaves are on the items. Nothing checks the store against the profile, so
  after a profile change you must delete `cache/`.
- **A rendered document** stores `step` `cv.tex` and `cv` `cv.pdf`.
- **A compiled tex** stores only `cv` `cv.pdf`.

### Errors

The error line has the form `<kind> [<stage>]: <message>`. A failed compile
adds the end of the TeX log on the following lines, because only the TeX log
says where the document breaks.

```json
{"request_id": "b510f8dff047", "ok": false,
 "error": "model_output [Job reading]: allocate: no usable reply in 3 attempts:\n- it was empty"}
```

| Status | Kind |
|---|---|
| `400` | `bad_request`, `missing_part`, `bad_part` |
| `401` | `unauthorized` |
| `404` | `unknown_request` |
| `409` | `job_not_ready` |
| `413` | `part_too_large` |
| `422` | `latex_compile`. The end of the TeX log follows the error line |
| `429` | `too_many_jobs`, with `Retry-After: 30` |
| `500` | `internal_error` |
| `502` | Any other pipeline kind (`model_output`, `provider_error`, `provider_unreachable`, …). The endpoint's response body is never echoed, because it can contain the endpoint and the key |
| `503` | `unavailable` |
| `504` | `latex_timeout`, `provider_timeout` |

The stage in brackets (`[Job reading]`, `[compile]`, `[render]`) says
where in the pipeline the failure happened. For a CV job, the attempts that led
there are in the session's log items, including every failed attempt and its
token cost. For any other request, the server's own log (stdout) has every line
under the request id.

**Why the CV needs `candidate_data.json`, and the template.** The page limit is
enforced by actually compiling the CV and counting its pages, removing bullets
until it fits. A page count taken with a different template, or with the
contact block missing, is not the page count of the CV you will send. No model
is shown `candidate_data.json`: it goes to the renderer and nowhere else.

---

## Deploying

A CV job runs for minutes after the request that started it has been
answered. That is the one thing to plan around.

- **`ATS_WORK_DIR` is state.** Every CV session lives there until the
  client acknowledges it or it outlives `ATS_SESSION_TTL_DAYS`. The default
  is the system temp directory, which on most container platforms is RAM-backed
  and empty again after a redeploy. Mount a volume — or a bucket, as the
  Alibaba deployment in `terraform/` does — to have sessions outlive the
  instance. Each event is a file written once, which is what a bucket mounted
  as a folder can do; LaTeX's scratch space stays on local disk.
- **One process per work root.** `WEB_CONCURRENCY=1`. The job slots and the
  worker threads are per-process, and a starting process ends every session
  that has not ended with a `503` — which is right for its own orphans and
  wrong for a sibling's live jobs.
- **A stream lasts as long as its job.** Every other call returns in seconds;
  only `/v3/cv/render` waits on a compile. A CV's event stream stays open for
  the minutes the job takes, pinging every 15 s, so a platform request timeout
  has to outlast the longest job —
  the client reconnects after a cut, but some platforms restart the instance
  on a timeout.
- **Concurrency.** Ten jobs in flight is the default; each is mostly idle
  waiting on the provider, but each also compiles LaTeX several times. Size
  memory and CPU for the compiles, not the waiting. Beyond the limit the
  server answers `429` with `Retry-After` immediately rather than queueing a
  caller for minutes.
- **Scaling.** A running job lives in the instance that started it. Run one
  instance; with a shared work root, any instance can replay a finished
  session, but only one may start up and close orphans at a time.
- **Cold starts** build an HTTP client per model role and read the prompts. It is fast, but
  the first request also has to warm the LaTeX font cache in `/tmp`.

### Sandboxing

A request may supply the LaTeX template, and `/v3/cv/render` accepts a whole
`.tex`. That is arbitrary LaTeX, so every compile runs with shell escape
disabled (`-no-shell-escape`, `shell_escape=f`), reads and writes confined to
the scratch directory (`openin_any=p`, `openout_any=p`), no stdin to block on,
a timeout, and its own `HOME`/`TEXMFVAR`. The scratch directory is deleted
when the request ends. Error responses have the scratch path scrubbed out of
the LaTeX log before it goes back.

---

## Troubleshooting

| What you see | What it means |
|---|---|
| `401` with `WWW-Authenticate: Bearer` | `ATS_API_TOKEN` is set on the server and the request had no matching token |
| `413` | A file exceeded `ATS_MAX_PART_BYTES` |
| `422` `latex_compile [compile]` | The template or the `.tex` does not compile. The end of the TeX log follows the error line and says where |
| `429` with `Retry-After` | All job slots are busy — retry, or raise `ATS_MAX_CONCURRENT_JOBS` |
| `502` `model_output [<step>]` in an `error` event | The job failed: the model never produced valid output. The session's log items show each failed attempt and its cost |
| `404` `unknown_request` | No CV session by that id: acknowledged, expired, or never started |
| `409` `job_not_ready` from `DELETE /v3/cv/{id}` | The job is still running; acknowledge it once its last event is in |
| `504` | The compile, or the whole run, hit its timeout |
| `"status": "degraded"` on `/healthz` | No `pdflatex` on PATH — CV and render calls will fail |

---

## Development

```bash
uv sync
uv run pytest tests/server tests/shared   # no API key, no network
uv run pytest                             # every package
```

The LaTeX-dependent tests skip themselves when `pdflatex` is absent. Nothing
in the suite calls a model. `tests/server` run the protocol against a stub
pipeline; `tests/common/pipeline_helpers.py` wires a real `ModelSelector`
to a fake HTTP transport, so request assembly, structured output, retries and
usage logging are all the production code paths.

The layout is described in `src/cv_server/__init__.py` and
`__init__.py` of each pipeline; the rules the code follows are in
`AGENTS.md` at the repository root.
