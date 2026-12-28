# Working in this repository

**KEEP IT SIMPLE. Do not add unwanted features. State the limitation and stop. Keep the code simple.**

Rules the code follows. They are not style preferences; each one is here
because breaking it has a cost we have already paid once.

## Shape

- **One job per class.** If you cannot say what a class does in one sentence
  without "and", split it.
- **One-way dependencies:**
  `contracts ← cv_server → shared, pipeline_v1, pipeline_v2 → common`.
  `shared` and the pipelines never import each other and take only `common`,
  which imports none of them; `tests/test_architecture.py` enforces it.
  `common` is the library everything is built on; `shared` is the calls that
  are the same whatever the pipeline (detect, analysis, letter). The client is
  the ats-strike-client repository and meets the server over HTTP only. The
  contracts package imports nothing but pydantic — it is loaded by a web server
  and by the client's frozen executable, and has to stay cheap in both.
- **A pipeline only writes CVs**, behind `common.pipeline.Pipeline`. A new one
  is a package that implements it and a line in `PIPELINES`
  (`src/cv_server/api/deps.py`).
- **The pipeline is a library.** Everything under `common`, `shared`,
  `pipeline_v1` and `pipeline_v2` takes its inputs in memory and returns its
  outputs. It reads no configuration, resolves no paths and writes nothing
  outside the scratch directory it is handed. That is what makes it safe to run
  per request.
- **No hidden global state.** Configuration is passed in, not imported.
  Anything cached at module level must be immutable and identical for every
  request; anything personal must not be cached at all.

## Restraint

- **Build what was asked.** No speculative options, no "while we are here".
  A knob nobody asked for is a knob that must be documented, tested and kept
  working.
- **Prefer deleting.** The three-model rework removed a whole second CV
  pipeline; the client/server split removed a thread pool and a folder
  protocol. Less surface has consistently been the better answer here.
- **KISS: this runs for one person, not at scale.** ats-strike is personal
  tooling, not a production service with many tenants. Don't add retries,
  caching layers, queues, connection pools, horizontal scaling or config
  knobs to handle load that will never arrive. If a single-process,
  single-user solution works, ship that one.

## Correctness

- **Prompt text is behaviour.** The `Field(description=...)` strings end up in
  the JSON schema shown to the model. Editing one changes what the model
  produces — treat those classes as prompts, not just as types.
- **Failures carry a cause and a stage.** Every response, successful or not,
  carries a `request_id`, and so does every line the server logs. A CV job
  streams what ran and what each model call cost as events, and the last log
  line before its last event carries the total. A user who paid for four
  attempts is entitled to see all four — but a reply nobody reads should not
  carry them.
- **The LaTeX subprocess is always sandboxed.** Shell escape off, reads and
  writes confined to the scratch directory, no stdin, a timeout. The template
  and the `.tex` can both come from a client: treat them as hostile input.
- **Pure where it can be.** `render_tex`, `render_document`, `static_jd_guess`
  take values and return values. They are the easiest things to test and the
  hardest things to break.

## Tests

- No test may need an API key, a network or a terminal.
- Fake at the boundary, not above it: the test double replaces the HTTP client
  *inside* a real `ModelSelector`, so request assembly, structured-output
  negotiation and usage logging stay under test.
- `tests/pipeline_v1/golden/cv_golden.tex` pins the whole render. An escaping
  regression is otherwise invisible until someone reads a bad PDF.
- Tests that need `pdflatex` skip themselves; everything else always runs.

## House rules

- `uv` for everything: `uv sync`, `uv run pytest`, `uv lock`.
- Docker: **classic builder only**. No BuildKit features, no heredocs in a
  Dockerfile.
- `src/contracts/` is a git submodule, the ats-strike-contract repository, shared
  with the 0.5 line and the client. Change it there, not as a copy; a change
  is a commit in that repository plus the new pointer here.
- The client is ats-strike-client; the tests that need the client and the
  server together, and cv-eval, are ats-integration-tests. Change them there.
- Do not commit or push. Changes are left in the working tree for review.
