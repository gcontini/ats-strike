# ats-strike

Turn a job description and your unstructured experiences into a tailored,
two-page LaTeX CV and a cover letter, using any OpenAI-compatible model.

ats-strike is two halves that never share a machine by necessity:

- a **server** that holds the model API keys, the prompts and the LaTeX
  toolchain, shipped as a container image;
- a **client** that holds your CV data and your files, shipped as a single
  executable with no Python, no API key and no LaTeX of its own.

They speak HTTP, `multipart/form-data` in and JSON out, over a wire format
both sides import and neither owns.

## Where to start

| If you want to… | Read |
|---|---|
| Understand how the pieces fit | [Architecture](architecture.md) |
| Know how a CV is actually written | [CV pipeline 2.0](CV-PIPELINE-V2.md) or [0.5](cv-pipeline-v05.md) |
| Use the client | [The client](https://github.com/gcontini/ats-strike-client/blob/main/doc/client.md), in ats-strike-client |
| Call the server yourself | [The HTTP API](protocol.md) |
| Build or deploy the server | [Building the server](build-server.md) |
| Build the client executable | [Building the client](https://github.com/gcontini/ats-strike-client/blob/main/doc/build-client.md), in ats-strike-client |
| Decide where each half runs | [Running the two halves apart](deployment.md) |
| Work on ats-strike itself, in VS Code | [Developing locally in VS Code](development-setup.md) |

## The shape of a run

```mermaid
flowchart LR
    JD["a job posting<br/>(clipboard, folder or file)"] --> C["client<br/><i>your data, your files</i>"]
    C -->|HTTP| S["server<br/><i>models + pdflatex</i>"]
    S -->|"document · LaTeX · PDF · request ids"| C
    C --> OUT["CV/26-01-15/Acme_Corp_Head_of_IT/<br/>cv_you_head_of_it.pdf · .tex · .json<br/>analysis.json · job_description.txt · log.log"]
```

Your profile, your contact details and your images travel with each request
and are thrown away when it ends. The server keeps no database and no
accounts — only a directory per request, holding that request's log and, for
a CV job, its state and its result.

## The pieces

| | |
|---|---|
| [ats-strike-client](https://github.com/gcontini/ats-strike-client) | The CLI, a repository of its own. Watches your clipboard or a folder, keeps your CV data local, files every result in a dated folder. |
| `src/cv_server/` | The HTTP API. Hands each CV to the pipeline the request names. |
| `src/pipeline_v2/` | Pipeline `v2` (CV pipeline 2.0): everything that makes a CV, as a library the server calls, on `common` alone. |
| `src/pipeline_v05/` | Pipeline `v05`: one call writes the CV, a review and a page check send it back until it is right. On `common` alone too. |
| `src/shared/` | The calls that are the same whatever the pipeline: checking a posting, analysing it, writing the letter. |
| `src/common/` | What they are all built on: the `Pipeline` interface, the models (one chat model per role), the observability, the errors, the highlighter and the LaTeX renderer. |
| `src/contracts/` | The shapes both sides agree on — the one thing each side imports, so neither imports the other. The ats-strike-contract repository, as a submodule here and in the client. |

[ats-integration-tests](https://github.com/gcontini/ats-integration-tests)
holds all three repositories as submodules, and the tests that need the client
and the server together.

The short quickstarts live in this repository's `README.md` and
[the server](server.md), and in the client's
[`client/README.md`](https://github.com/gcontini/ats-strike-client/blob/main/client/README.md). These pages are the long form: what the system does,
why it is built this way, and every parameter of both halves.

