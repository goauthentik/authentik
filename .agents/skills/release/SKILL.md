---
name: release
description: >
    Run an authentik release as release manager: feature freeze, translations and WebAuthn
    metadata, branch-off, backports, the generated changelog and API diff, release
    candidates, the final release, and the follow-up PRs. Use for requests like "tag RC1",
    "tag the release", "branch off 2026.11", "the release workflow failed", "generate the
    changelog", "publish the draft release", "ping the beta testers", or "what's next on the
    release checklist". For release managers. It needs maintainer access to GitHub Actions,
    Netlify, and the internal Notion release pages.
---

# authentik release management

## Purpose

A release spans a few weeks of checklist work and a handful of GitHub Actions.
Most of it is routine, but several steps fail in ways that are easy to misread,
and a few are hard to undo because they publish tags, images or messages.

The release manager's Notion pages hold the internal plan: the per-release page
(the dated checklist) and the release task created from the **Release xxxx.xx** template
(the per-version steps). Read both first.

Where this skill and Notion disagree, ask the previous release manager and fix whichever is stale.

## When to invoke

- "What's next on the release checklist?"
- "Run the translation sync", "update the WebAuthn MDS blob", "branch off."
- "Generate the changelog / API diff for 2026.11.0."
- "Tag RC1", "tag 2026.11.0", "the tag workflow failed."
- "Publish the draft release", "write the beta-tester announcement."

Not this skill: normal PR conventions or running the test suites (see AGENTS.md).

## Ground rules

- **Ask before anything outward-facing.** A tag workflow dispatch, a published release,
  and a Discord or Slack post all reach people outside the session.
  Confirm each one with the release manager, every time.
- **Report what happened, from the PR states.** When closing or merging a batch of PRs, check each
  PR's final state (`merged` vs `closed`, and by whom).
  Someone else may have merged one before you got to it.
- **Before a force-push**, `git fetch` and check `git log HEAD..origin/<branch>` for
  teammates' commits.
- **Recompute the dates.** The checklist is written as D-minus-N days from the release
  date. If the schedule slips, work out where you are from the finished steps.
  The date printed next to a step is out of date by then.

## Workflow

Steps are tagged: `[gh]` GitHub UI or `gh`, `[shell]` local command, `[verify]` check before
moving on, `[ask]` confirm with the release manager first.

### 1. Before branch-off

1. **[gh]** Every item in the release's "Required" GitHub milestone is done or explicitly moved.
2. **[gh]** Run **Translation - Extract and compile** on `main` and merge its PR.
3. **[gh]** Transifex sync (a maintainer starts it, with a 60% threshold).
   It opens one PR per language.
    - Approve and merge them all. If one fails CI, turn on auto-merge and rerun the failed
      jobs (`gh run rerun <id> --failed`). Flaky e2e jobs are the common cause.
    - Then run **Translation - Extract and compile** again and merge the
      `core, web: update translations` PR.
4. **[gh]** Run **Gen - Webauthn MDS** and merge the `stages/authenticator_webauthn` PR
   from the automation account.
5. **[gh]** Merge the release notes PR (`website/docs/releases/<year>/v<year>.<minor>/index.mdx`,
   front matter `beta: true`).

### 2. Branch-off

1. **[ask][gh]** Run **Release - Branch-off** with the **next** version (for example
   `2027.2` when releasing 2026.11). It creates `version-<year>.<minor>` and a version-bump
   PR for `main`. Merge that PR.
2. From now on, fixes reach the release by backport: add the `backport/version-<year>.<minor>`
   label and the cherry-pick bot opens the PR. Watch for failed cherry-picks. Those need a manual PR.
3. Tell the team that branch-off happened so feature merges to `main` can resume.

### 3. Generate the changelog and API diff

The release notes page imports two generated partials: `_changelog.mdx` and
`_api-changes.mdx`, next to `index.mdx`.

1. **[shell]** Check out the release branch by name: the script refuses to write from any
   other branch, including a detached `HEAD` at the same commit. A worktree keeps your main
   checkout free: `git worktree add ../ak-release version-2026.11`, then link or install
   `node_modules`. Git won't check the branch out in a worktree while another checkout has it.
   Then run the script in that checkout: it only calls `git` and `docker`.
2. **[shell]** `make gen-changelog version=2026.11.0` (add `review=1` to print instead of
   write).
3. **[shell]** `make gen-diff version=2026.11.0`. This needs Docker running.
4. **[verify]** Skim the output. The script already:
    - Drops `ci:` and `website` entries, and commits already cherry-picked into the
      previous release.
    - Drops Dependabot updates (`bump X from A to B`, `bump the X group`) from `.0`
      releases, but keeps them in patch releases, and keeps `security:` entries and any
      that name a CVE or GHSA.
    - Collapses translation commits into one entry, merges duplicate subjects, and sorts.
    - Escapes everything through a Markdown serializer, so commit subjects can't inject
      markup.

    It doesn't drop the tag workflow's `release: <version>` bump commits. Delete those
    lines by hand.

5. **[gh]** Commit the partials on a branch off `main` and label it for backport. Regenerate
   them before the final release to pick up late backports. A backport can still land
   between regenerating and tagging. Right before the tag, check
   `git log <partials commit>..origin/version-<year>.<minor>` and send a one-line follow-up
   for anything it lists.

**Gotchas:** a patch release adds its own `## Fixed in <version>` section, so rerunning it
is safe. Title CVE fixes `security: …`. It's the only way they survive the `.0` filter.

### 4. Release candidates

1. **[verify]** Before tagging, make sure the release branch builds the way the release
   does. The release builds the Rust proxy outpost with
   `--no-default-features --features proxy`, which PR CI on `main` may not cover. Run
   `cargo check --package authentik --no-default-features --features proxy --locked`, or
   `make ci-lint-clippy-proxy` where the target exists. Only errors block the release:
   `release-tag.yml` sets `build-warnings: ""`, so unused-code warnings don't fail it. Don't
   set `RUSTFLAGS` to deny warnings locally: it replaces `.cargo/config.toml`'s
   `--cfg tokio_unstable`, and the build fails on tokio APIs instead.
2. **[verify]** Review the open security advisories before every tag. Unpublished
   advisories are only visible to advisory admins, so read their mirrors in
   `authentik-internal` instead:
   `gh issue list -R goauthentik/authentik-internal --search 'advisory-mirror in:body state:open' --limit 100`.
   For each one, read its **Vulnerable Packages** range. If it covers this release (for
   example `>= 2026.11.0-rc2`), it shipped in a candidate and the `.0` will carry it. Fix
   and backport it before tagging, or get an explicit decision from the security team to
   ship with it. Record either outcome in the release task. **Don't tag with an
   unreviewed advisory that affects the release.**
3. **[verify]** Check that the release branch is quiet: backport PRs have auto-merge off.
   The tag workflow commits a version bump and pushes it. If the branch moves mid-run, the
   push is rejected and the run fails.
4. **[ask][gh]** Run **Release - Tag new version** on `version-<year>.<minor>` with
   version `<year>.<minor>.0-rcN` and release reason `prerelease`.
5. **[verify]** When it finishes, check the tag exists (`git ls-remote --tags origin`),
   the draft release has every binary and image archive, and the proxy jobs passed.

**When the tag workflow fails:**

- **Before the tag exists** (for example the version-bump push was rejected): the run
  published no tag, images or release. Fix the cause and dispatch again with the same
  version.
- **After images were pushed but before the tag**: container images for that rc already
  exist. Don't reuse the number. Move to the next rc.
- Read the failing job's log first (`gh run view <id> --log-failed`). Don't guess from the
  job name.

### 5. Publish the draft release

1. **[gh]** Make the description match earlier releases:

    ```
    See https://next.goauthentik.io/releases/<year>.<minor>

    ## What's Changed
    * <PR title> by @<author> in <PR URL>

    **Full Changelog**: https://github.com/goauthentik/authentik/compare/<previous tag>...<this tag>
    ```

    The workflow only writes the first line. For later rcs, list the PRs merged into the
    release branch since the previous rc.

2. **[verify]** Open the release notes link. **Don't publish until it loads.**
   The `next` docs site is built from the `next` branch.
   **Release - Update next branch** force-pushes that branch from `main` daily at noon UTC.
   Netlify can skip or fail that build without a GitHub status.
   If the page 404s, trigger "Clear cache and deploy site" on the docs site in Netlify.
   Use `/releases/<year>.<minor>`, not `/docs/releases/…` (that redirects).
3. **[shell]** Smoke-test the draft before publishing. The images reach ghcr.io only when
   **Release - Publish** runs on publish, so test the server image attached to the draft:
    - `gh release download <tag> -p server.oci.tar`, then `docker load -i server.oci.tar`
      and tag the loaded image (for example `local/authentik-server:<version>`).
    - In a scratch directory, use the release branch's `lifecycle/container/compose.yml`.
      Generate `PG_PASS` and `AUTHENTIK_SECRET_KEY` into `.env`, and set
      `COMPOSE_PORT_HTTP`/`COMPOSE_PORT_HTTPS` if a dev server already holds 9000/9443.
    - `AUTHENTIK_IMAGE=local/authentik-server AUTHENTIK_TAG=<version> docker compose -p ak-rc up -d --pull never`.
    - **[verify]** All three containers report healthy and migrations applied. Start setup at
      `http://<host>:<port>/`: going straight to `/if/flow/initial-setup/` shows "Access
      denied" by design.
    - Use a fresh database. Your dev database follows `main`, which is a version ahead after
      branch-off, so an rc refuses to start on it ("Unsupported downgrade detected").
4. **[ask][gh]** Publish. For an rc, keep it a prerelease and leave "Set latest version"
   off: `gh release edit <tag> --draft=false --prerelease --latest=false`.
5. **[verify]** Wait for the **Release - Publish** run to finish and the images to appear
   (`docker manifest inspect ghcr.io/goauthentik/server:<version>`) before announcing.

### 6. Announce an rc

1. **[ask]** The release manager posts in Discord `#beta-testers`, pinging `@beta-testers`.
   Draft the message from the release notes' **Highlights** and **Breaking changes**
   sections: a line on what this rc fixes, a short emoji list of highlights, a breaking-
   changes warning that lists the ones most likely to bite, the release-notes link,
   `AUTHENTIK_TAG=<version> docker compose up -d`, and the planned date. Stay under
   Discord's 2,000-character limit.

### 7. Final release and after

1. Before the release date, check the release candidate feedback (Discord, GitHub issues
   mentioning the rc) and the open security advisories (step 4),
   confirm no blockers, and get the team's go-ahead.
2. **[gh]** Backport late translations if wanted (see **Translations after branch-off**).
3. **[shell]** Regenerate the changelog and diff partials (step 3). In the same PR, delete
   the `beta: true` line from the release notes front matter. Earlier releases drop it
   rather than setting it to `false`.
4. **[verify]** Run the step 4 pre-tag checks. Then **[ask][gh]** tag `<year>.<minor>.0`
   with release reason `feature` (patches: `bugfix`, security releases: `security`).
5. **[gh]** Point Netlify's default docs branch at the new release and rebuild. The
   description links to `https://docs.goauthentik.io/releases/<year>.<minor>`, which 404s
   until this is done.
6. **[gh]** Write the description in the step 5 format, with the `docs.goauthentik.io` link
   and the PRs merged since the last rc. **[ask][gh]** Publish it as the latest release:
   `gh release edit <tag> --draft=false --prerelease=false --latest`.
7. **[gh]** **Release - Publish** (On Publish) opens the bump PRs once it has pushed the
   images: `version: bump authentik to <version>` in `goauthentik/version`, and
   `charts/authentik: bump to <version>` in `goauthentik/helm`. Nobody writes them by hand.
   Check that the chart's `version`, `appVersion` and image tags all moved, then merge. If
   they fail, wait for the run to finish, then retry.
8. **[gh]** Check that `SECURITY.md` lists the new version and drops the oldest, on `main`
   and the release branch. It's often already done around branch-off.
9. Monitor GitHub and Discord, and schedule the retrospective. Watch most closely for
   regressions in any backport that landed after the last rc and was never in a candidate.

## Other traps

- **Dependabot PR cleanup:** closing a batch is fine, but check each one's state first.
  `@dependabot ignore` comments on an already-merged PR still register, so leave them off
  merged PRs.
- **The release branch drifts from `main`:** after branch-off, every fix needs its
  backport label. Before each rc, list open PRs against the release branch and labeled
  PRs on `main` that have no cherry-pick yet.
- **Translations after branch-off:** Transifex and **Extract and compile** keep running on
  `main`, so their PRs target the next release. Most of that work is for strings only
  `main` has, so compare before you backport.
    - **Don't backport `main`'s `core, web: update translations` PR.** It carries `main`'s
      extract: next-release source strings, and `.xlf` files that have lost
      translations the release branch still uses. Its cherry-pick usually lands "with
      conflicts", with the conflict markers committed into the PR.
    - Instead, compare each language's `.po` on `main` against the release branch, counting
      only msgids the release branch has. Copy over just the languages that gain something.
      For 2026.11.0 that was German and Ukrainian, and no web `.xlf` changes.
    - On the release branch, run `make i18n-extract`, then
      `uv run python -m manage compilemessages` and `make web-check-compile`, so the
      `.mo` files and source strings match the release code. Use a worktree with its own
      `pnpm install` and `uv sync --frozen`, because the lockfiles differ from `main`, and
      copy `local.env.yml` into it.
- **CI action upgrades can change release builds:** a toolchain action that starts denying
  warnings only shows up when the release workflow first builds a feature combination PR CI
  doesn't. Read upgrade notes for actions used by `release-tag.yml`.
