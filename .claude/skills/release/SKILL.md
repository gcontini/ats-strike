---
name: release
description: Release the ats-strike server - dispatch the GitHub Release workflow on main with the next version, deploy it to the FC function ats-strike with terraform, and point the ats-integration-tests submodule at the new tag. Use when asked to release, publish or deploy a version of ats-strike.
---

# Release the server

The main line only (branch `main`, FC function `ats-strike`). The 0.5.x line
(`fix-0.5.x`, function `ats-strike-v05`) and the client have their own
releases; do them only when asked.

Never `git commit` or `git push` yourself. The release workflow pushes its own
bump commit and tag; everything else is left in the working tree for the user.

1. **Sync model configurations.** `terraform/terraform.tfvars` can override a
   model setting without a release: `ATS_V1_<ROLE>_<FIELD>`,
   `ATS_V2_<ROLE>_<FIELD>` and `ATS_SHARED_<ROLE>_<FIELD>` in its `environment`
   block. The released image must carry the same settings, so copy them into the
   shipped `resources/v1/models.toml`, `resources/v2/models.toml` and
   `resources/shared/models.toml` first. Read only the override lines; the file
   holds keys, so never print all of it:

   ```bash
   cd /home/gab/ats-strike && grep -E '^\s*ATS_(V[12]|SHARED)_' terraform/terraform.tfvars
   ```

   For each line:
   - The table is `[models.v<N>_<role>]` in `resources/v<N>/models.toml`, or
     `[models.shared_<role>]` in `resources/shared/models.toml`.
     Match the role against the table names in that file, not by splitting on
     `_`: roles contain underscores (`jd_evaluation`).
   - The field is the rest of the name, lowercased
     (`ATS_V2_VARNISH_USE_ALTERNATE_PROVIDER` → `use_alternate_provider`). It
     must be a field of `ModelSpec` in `src/common/models/config.py`. An unknown
     role or field: stop and ask the user.
   - Write the value as the type the field takes: a number or boolean unquoted
     (`"0"` → `temperature = 0`), a string quoted, `extra_body`'s JSON as an
     inline table. An empty value (`""`) deletes the field from its table, as
     the loader does.
   - Change nothing where the table already has the same value. Keep the
     file's comments and alignment.

   If `resources/` changed, the tree is dirty: show `git diff -- resources/`,
   stop, and ask the user to commit and push it. Then run the rest from step 2.
   Never commit it yourself.

   `terraform.tfvars` is the authority for the keys it sets. Change those keys
   there, not in `models.toml`: an edit to `models.toml` alone is overwritten by
   the next sync. To hand a key back to `models.toml`, delete it from
   `terraform.tfvars`; that changes the plan (see step 5).

2. **Pre-checks.** The work being released must already be committed and
   pushed by the user, and CI on it must be green:

   ```bash
   cd /home/gab/ats-strike && git status -sb        # clean, no ahead/behind
   gh run list -R gcontini/ats-strike -L 3          # CI on the head commit: success
   ```

   If the tree is dirty or ahead, stop and ask the user to commit and push.
   If CI is still running, wait for it with `gh run watch <id> -R gcontini/ats-strike --exit-status`.

3. **Version.** `<protocol>.<pipelines>.<minor>` (`doc/release.md`, "What the
   version means"). Read the protocol number, the newest pipeline and the
   highest tag:

   ```bash
   cd /home/gab/ats-strike && grep '^PROTOCOL' src/contracts/src/cv_contracts/__init__.py
   grep '^PIPELINES' src/cv_server/api/deps.py
   git ls-remote --tags origin | grep -oE 'v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1
   ```

   If the tag already has those first two numbers, add 1 to its minor
   (3.2.0 → 3.2.1). If not, the version is `<protocol>.<pipelines>.0`: unless
   the user named it, ask them before dispatching.

4. **Dispatch** and wait (about 3 minutes; run the watch in the background):

   ```bash
   gh workflow run release.yml -R gcontini/ats-strike --ref main -f version=X.Y.Z
   gh run list -R gcontini/ats-strike -w release.yml -L 1      # its run id
   gh run watch <id> -R gcontini/ats-strike --exit-status
   ```

   It pushes a bump commit and the `vX.Y.Z` tag to main, and the image
   `X.Y.Z` to ACR. Then `git pull --ff-only` in /home/gab/ats-strike, so the
   local checkout has the bump commit.

5. **Deploy** with local terraform. Use the `cd ... &&` form: `-chdir` misses
   the allow rule and is denied.

   ```bash
   cd /home/gab/ats-strike/terraform && terraform plan -out=deploy.tfplan
   cd /home/gab/ats-strike/terraform && terraform apply deploy.tfplan
   ```

   main.tf picks the highest x.y.z tag in ACR. Read the plan before applying:
   only the function's image should change to `X.Y.Z`, and its `ATS_V1_*`,
   `ATS_V2_*` and `ATS_SHARED_*` variables if step 1 changed them. Anything else, stop and show
   the user. Production `jobstitch` is never touched.

6. **Verify.** FC answers from the old instance for about 2 minutes after the
   apply. The token is `api_token` in `terraform.tfvars`: read it into a
   variable, never print it.

   ```bash
   cd /home/gab/ats-strike/terraform && URL=$(terraform output -raw url) \
     && TOKEN=$(sed -nE 's/^api_token *= *"(.*)"/\1/p' terraform.tfvars) \
     && curl -s -H "Authorization: Bearer $TOKEN" "$URL/healthz"
   ```

   It must report version `X.Y.Z`.

7. **Integration tests submodule.** Point `ats-integration-tests/ats-strike`
   at the new tag, and leave the new pointer uncommitted:

   ```bash
   cd /home/gab/ats-integration-tests/ats-strike && git fetch -q --tags origin && git checkout -q vX.Y.Z
   cd /home/gab/ats-integration-tests && git submodule status ats-strike && git status -sb
   ```

Report the version, the workflow run, what step 1 synced into `models.toml`,
what the plan changed, the `/healthz` answer and the submodule's new commit (uncommitted in ats-integration-tests).
