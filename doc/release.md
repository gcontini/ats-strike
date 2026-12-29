# Cutting a release

One version for the server, and one thing you type. Actions → **Release** →
*Run workflow* → `3.2.0` → *Run*. Nothing happens on your machine.

`.github/workflows/release.yml` writes that number into the pipeline's and
the server's `pyproject.toml` and `uv.lock`, commits it, tags `v3.2.0`, and
builds everything from that tag: the server image on Docker Hub and Alibaba,
this site under its own version, and a release page with the notes.

The client is not part of it: it lives in
[ats-strike-client](https://github.com/gcontini/ats-strike-client), and its own
Release workflow publishes the executables — see
[its release page](https://github.com/gcontini/ats-strike-client/blob/main/doc/release.md).

## What the version means

The server and the client are both versioned `<protocol>.<pipelines>.<minor>`,
starting with `3.2.0`:

| Number | What it is | When it changes |
|---|---|---|
| protocol | `PROTOCOL` in the contracts package, the number `/healthz` reports | the wire format changes |
| pipelines | the newest pipeline in `PIPELINES` (`src/cv_server/api/deps.py`): `2` while that is `v2` | a pipeline newer than that is added |
| minor | a count of releases, from `0` | any release that changes neither of the others |

When the protocol or the pipelines number changes, minor starts again at `0`:
after `3.2.4`, a `v3` pipeline makes `3.3.0`, and a new protocol makes `4.2.0`.
Adding an older pipeline, as `v05` was, only raises minor.

The first number says what works together: a client talks to any server with
the same protocol. The server and the client each count their own minor, so
client `3.2.4` and server `3.2.1` are a normal pair, released whenever each is
ready.

Versions before `3.2.0` do not follow this scheme.

## Before the first one

Four repository secrets and one variable, set once under *Settings → Secrets
and variables → Actions*:

| Name | Kind | What it is |
|---|---|---|
| `DOCKERHUB_USERNAME` | secret | The Docker Hub account that owns `lmstch/ats-strike`. |
| `DOCKERHUB_TOKEN` | secret | An access token for it, not the account password. |
| `ACR_REPOSITORY` | variable | The Alibaba Container Registry repository Function Compute deploys from: `terraform output -raw push_repository` in `terraform/`. |
| `ACR_USERNAME` | secret | Its registry username, from the console's *Access Credentials* page. |
| `ACR_PASSWORD` | secret | Its fixed registry password. An AccessKey does not work. |

Without them the `image` job fails at `docker login`, after the image has been
built and checked — and because `release` waits on every job, no release
page is published until they exist. `terraform/README.md` covers the Alibaba
side.

**GitHub Pages**, once, under *Settings → Pages*: source **GitHub Actions**.
Not *Deploy from a branch* — `gh-pages` is still where every version is kept,
but the `docs` job uploads that branch and deploys it itself. Choosing the
branch instead hands publishing to the build Pages runs on a push, and that
build never fires here: mike pushes as `github-actions[bot]`, and a
`GITHUB_TOKEN` push starts no workflow run. The branch would move and the
site would not. Nothing else writes that branch — it belongs to mike.

One consequence worth knowing: with this source, pushing `gh-pages` by hand
publishes nothing. A `mike deploy --push` from a laptop updates the store and
leaves the site where it was. Releasing is what publishes.

The workflow also declares `permissions: contents: write`. The repository
default for `GITHUB_TOKEN` is read-only, and this workflow pushes a commit, a
tag and a release; without that block the push is refused with a 403. The
`docs` job asks for two more of its own — `pages: write` and `id-token: write`
— because it deploys the site rather than leaving that to a branch build.

## Running it

Type the number bare: `3.2.0`, not `v3.2.0`. The tag gets the `v`.

It refuses, before writing anything, when:

| Refusal | Why |
|---|---|
| the version is not three numbers, `PROTOCOL.PIPELINES.MINOR` | the tag and the image tag are both built from it |
| you dispatched from a branch other than `main` | a release that is not on the main line is a release nobody can reconstruct |
| `v<version>` is already on the remote | re-releasing a version silently is how two different images end up with one number |

It does not check that the first two numbers match the code.

## What happens

```mermaid
flowchart TB
    TAG["<b>tag</b><br/>validate · rewrite two pyprojects<br/>uv lock · commit · tag · push --atomic"]
    IMG["<b>image</b><br/>DOCKER_BUILDKIT=0 docker build<br/>assert /healthz version<br/>docker push Docker Hub :x.y.z and :latest<br/>docker push Alibaba :x.y.z"]
    DOC["<b>docs</b><br/>mike deploy x.y.z latest<br/>mike set-default latest<br/>→ gh-pages → deploy-pages"]
    REL["<b>release</b><br/>gh release create<br/>notes, no assets"]
    TAG --> IMG --> REL
    TAG --> DOC --> REL
```

**The tag is pushed first, before anything is built.** That order is forced:
the image has to carry the version, so the bump has to precede the build,
and the build jobs can only check out a commit that exists on the remote. Every
"tag last" arrangement ends up shipping the bump as a patch and re-applying it
in each job — more moving parts for the same result.

`release` waits for every other job, so the release page never announces a
version whose server image is not on Docker Hub or whose docs are not up. The
image job logs in to the registry *after* the build and the health check, so a
broken image never gets as far as authenticating.

## Where the version lives

There is no `__version__` string in the source to forget to bump. One number is
written in one place and everything else reads it:

| Where | Who writes it |
|---|---|
| `pyproject.toml` | the workflow, with `sed` |
| `uv.lock` | `uv lock`, in the same commit |
| `/healthz` and the OpenAPI document | `importlib.metadata.version("ats-strike-server")` |

`src/contracts/` is not: it is the ats-strike-contract submodule and keeps its
own version there. A release ships whatever commit the submodule points at.

`uv.lock` is in that list because it records the project's version as well.
A bump that did not regenerate it would commit a lock that disagrees with the
manifest, which `uv lock --check` and `uv sync --locked` both refuse. The
image itself would still be right — it installs the project from source, so
the manifest wins — but a repository whose lock contradicts its manifest is a
trap for the next person.

What guards the version in the image is not the lock but the assertion: the
image job reads `/healthz` from the container it just built, before it is
published.

## What gets published

| Artifact | Where | Name |
|---|---|---|
| the release notes | the release page | `vx.y.z`, no assets: the executables are on ats-strike-client's own release pages |
| the server image | Docker Hub | `lmstch/ats-strike:x.y.z` and `:latest` |
| the same image, for Function Compute | Alibaba Container Registry | `<ACR_REPOSITORY>:x.y.z`, deployed by `terraform apply` |
| this site | GitHub Pages, from `gh-pages` | `/x.y.z/`, and `/latest/` which `/` redirects to |

## The site's own versions

`mike` keeps one built copy of `doc/` per release on the `gh-pages` branch,
plus a `versions.json` that the selector in the header reads:

```text
gh-pages/
├── 3.2.0/           one full site per release
├── 3.2.1/
├── latest/          an alias, moved by --update-aliases
├── versions.json    what the selector offers
└── index.html       redirects / to latest/
```

The docs version is the release version, in full — `3.2.0`, not `3.2`. mike's
own convention is the first two numbers, so that small releases share a docs
version, but one number for the whole server is worth more here than a shorter
selector: a tag, an image tag and a docs URL that all read `3.2.0` need no
explaining.

`mike set-default --push latest` runs on every release. It is idempotent, and
doing it every time is what lets the first release set the redirect up with no
manual step.

Locally, `mkdocs serve` and `mkdocs build` are unchanged and unversioned. The
selector is built at runtime from a `versions.json` that only the published
site has, so it will not appear in a local preview — that is expected, not a
misconfiguration.

## When it fails

| What failed | What is left behind | What to do |
|---|---|---|
| `tag` | nothing — the branch and the tag are pushed with `--atomic`, so they land together or not at all | fix it and dispatch again |
| a later job, transiently — a runner flake, a registry 5xx | the bump commit and the tag, no release | **Re-run failed jobs**. `tag` is skipped and its `sha` output carries over, so the re-run builds the same commit. |
| a later job, for a real reason — the image fails its health check, a doc link is dead | the same | the release was never valid. Fix it on `main` and release the next minor number. |

`docs` and `image` both publish before `release` does, so a failure after them
can leave a site and an image for a version that has no release page. Both are
safe to redo: `mike deploy` overwrites the version's directory, and
`docker push` overwrites the tag.

The last row is the one that looks wrong and is not. Tags are free, a skipped
minor number costs nothing, and the alternative — teaching the workflow to
delete and re-push its own tag — is a feature nobody asked for that can destroy
a good release.

One thing worth knowing: **the release commit does not run CI.** Pushes made
with `GITHUB_TOKEN` do not trigger further workflow runs. Its only difference
from `main` is two version strings and the lock, and both `uv sync --frozen`
and the Docker build fail loudly on a broken lock — but the rule that follows
from it is: **release only from a green `main`.**
