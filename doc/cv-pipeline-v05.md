# CV pipeline 0.5

What `POST /v3/cv` does with `pipeline=v05`: writes the CV in one call, reviews
it against your profile, compiles it, measures it, and writes it again until
nothing is wrong. Then it highlights the keywords and renders the CV for good.
It keeps no store: every CV starts from your profile.

The code is `src/pipeline_v05/`: `cv_generator.py` (`CVGenerator.generate`) for
the rounds and `cv_validator.py` (`CVValidator`) for what is wrong with each CV.
Its prompts, template and `models.toml` are in `resources/v05/`.

## The loop

```mermaid
flowchart TD
    START(["POST /v3/cv"]) --> GEN["<b>generate</b><br/>cv model, TailoredCVData schema"]
    GEN --> REVIEWED{"already passed<br/>review?"}
    REVIEWED -->|"no"| REV["<b>review</b><br/>review model against the profile,<br/>one violation per line"]
    REV --> RENDER
    REVIEWED -->|"yes"| RENDER["<b>page_check</b><br/>pdflatex, count the pages"]
    RENDER --> VERDICT{"anything wrong?"}
    VERDICT -->|"yes, rounds left"| VIO["<b>re-generate</b><br/>the list of violations goes<br/>into the next prompt"] --> GEN
    VERDICT -->|"yes, 4 rounds done"| HL
    VERDICT -->|"no"| HL["<b>highlight</b><br/>highlight model, bold and italic markers"]
    HL --> FINAL["final render"] --> FIN(["cv.json · cv.tex · PDF"])
```

- **The page limit is measured, not estimated.** Every round's CV is compiled
  with your own data and template, also when the reviewer rejected it, so one
  list holds both the content and the length complaints.
- **The review runs until it passes once.** Later rounds only shorten a CV the
  reviewer has already accepted.
- **A review with no usable answer is not a pass.** The next round reviews the
  same CV again instead of writing a new one.
- **No model is shown `candidate_data.json`.** It goes to the template only.

The bold names are the `status` events a CV job streams. The `detail` of
`re-generate` lists the violations, in the words the model is given.

## Limits

| Guard | Limit | When it runs out |
|---|---|---|
| Rounds | 4 | the last CV is delivered; the log names what is still wrong |
| Calls per model request (empty, cut off or invalid reply) | 3 | `cv`: `502 model_output`. `review`: the CV counts as not reviewed. `highlight`: the CV is delivered without it |
| One `pdflatex` compile | `ATS_LATEX_TIMEOUT` (120 s) | `504 latex_timeout`; `cv.json` is still stored |

## A CV that is too long

The overflow is the number of text lines on the pages past the limit. The model
is told to delete whole duties, because a shorter sentence often frees no line:

| Overflow | What the model is told |
|---|---|
| under 15 lines | Delete `(lines + 1) / 2` duties (at least 1), plus one for each round in a row that was already too long |
| 15 lines or more | Condense the summary, reduce experiences to 0 duties or remove them, aim for 15 duties in the whole CV |

## What the model writes

`TailoredCVData` (`cv_schema.py`). Its field descriptions are part of the
prompt.

| Field | Shape |
|---|---|
| `job_title`, `summary` | strings |
| `skills` | 6–20 strings |
| `experiences` | 3–6 objects: `title`, `company`, `location`, `dates`, `role_summary` (20–300 characters), `duties` (0–15), optional `project_name` and `id` |
| `certifications` | 0–5 objects: `date`, `name` |

A field the schema does not have is kept and reaches the template. `cv.json` is
this object with `candidate_data.json` merged over it.

An experience with no duties shows its `role_summary` only. The shipped prompt
then copies the profile's `compact_role_summary`, so give each experience one.

## Files

Besides `candidate_profile.json` and `candidate_data.json`, both needed:

| Pack file | Becomes |
|---|---|
| `sys_prompt_cv.txt`, `sys_prompt_review.txt`, `sys_prompt_highlight.txt` | that prompt |
| `resume.tex.jinja` | the template |
| top-level `*.png`, `*.jpg`, `*.jpeg` | images, under their own file name, merged over the shipped ones |
| any file the CV prompt's `Inputs:` block names | that input's text, shown to the `cv` model |

The image has the LaTeX packages for simplified Chinese (`CJKutf8`, font
`gbsn`), for a template that needs them.

### Inputs of the CV prompt

`sys_prompt_cv.txt` declares what the `cv` model is shown, one input per line,
up to the first blank line:

```
Inputs:
CANDIDATE_PROFILE: raw candidate profile with long description of experiences
JOB_DESCRIPTION: raw job description
```

Each name is a file: the name in lowercase with any extension, at the top level
of the pack or the job, or directly under the pack's `cache/`. To add an input,
put its file in the server folder and its name in your copy of the prompt.

No `Inputs:` block, or two files for one name, is a `400 bad_part`. An input with
no file is a `400 missing_part`.

## Settings

Sent by the client from the section's `settings` in `cv.toml`:

| Setting | Means |
|---|---|
| `pages` | Page limit, an integer of at least 1. Default 2 |
| `extra_body.<role>` | Request settings of `cv`, `review` or `highlight` |

```toml
[servers.v05.settings]
pages = 2

[servers.v05.settings.extra_body.cv]
temperature = 0.9
enable_thinking = true
thinking_budget = 7000
max_completion_tokens = 24500
```

`extra_body.<role>` replaces **all** the request settings that role has in
`resources/v05/models.toml`, so repeat the ones to keep. The keys are the
endpoint's own request fields, sent as they are, not the names of `models.toml`:
for `review` and `highlight`, on OpenAI's Responses API, the effort is
`reasoning = { effort = "high" }` and the cap `max_output_tokens`. The model and its
endpoint stay the server's: `models.toml`, or `ATS_V05_<ROLE>_<FIELD>`. A wrong
value is a `400 bad_part`, before any model call.
