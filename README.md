# workflows

Shared GitHub Actions workflows and actions for xiphux's repositories.

| Workflow | Use |
| --- | --- |
| [`release-due.yml`](#release-due) | Keeps an issue open while a project has something worth releasing. |
| [`ghcr-cleanup.yml`](#ghcr-cleanup) | Deletes old commit images from GitHub's container registry. |
| [`prune-pr-caches.yml`](#prune-pull-request-caches) | Deletes the Actions caches of closed pull requests. |

A workflow is a job of its own. An action is a step in a project's own job, so it adds no billed minute in a private repository.

| Action | Use |
| --- | --- |
| [`audit-dependencies`](#audit-dependencies) | Fails on the serious npm advisories that a change adds. |
| [`audit-baseline`](#audit-dependencies) | Finds what to compare with, for an audit of another kind. |
| [`gitleaks`](#checks) | Fails on a secret in the commit or its history. |
| [`actionlint`](#checks) | Checks the workflows for mistakes. |
| [`zizmor`](#checks) | Checks the workflows and actions for security problems. |
| [`hadolint`](#checks) | Checks Dockerfiles for mistakes. |
| [`changelog`](#changelog) | Checks `CHANGELOG.md`, and takes a release's notes from it. |
| [`earlier-pass`](#earlier-pass) | Finds out whether these files already passed the checks, so that they can be skipped. |
| [`playwright-browsers`](#playwright-browsers) | Installs the browsers for a project's Playwright tests, from a cache if possible. |
| [`oidc-subject`](#oidc-subject) | Prints what a cloud role's trust policy has to match. |

This repository is public because a public repository cannot call a workflow in a private one. Nothing secret, and no detail of a private project, belongs here. A project's settings live in its own caller.

## Release due

Renovate keeps the default branch current, but a binary or a container image holds the dependencies it was built with until the next release. This workflow compares the last release with the default branch and opens one "Release due" issue when:

- **at once**, the release has a known vulnerability that the default branch has fixed. For a lockfile, one rated high or critical, or not rated; for an image, one rated high or critical.
- **after 30 days**, something that ships still differs from the release.
- **after 30 days**, `CHANGELOG.md` still has entries that were not released: those under `## Unreleased`, and under any later version whose release failed.

The issue is updated in place, gets a comment when a new vulnerability joins it, and is closed by the check that follows the release. A tag counts as released once it has a GitHub release, so if publishing fails before that, the issue stays open. Closing it by hand hides it until the next check. A vulnerability the default branch has too is not reported, since releasing would not fix it.

### Using it

Add `.github/workflows/release-due.yml` to the project:

```yaml
name: Release due

on:
  schedule:
    - cron: '23 14 * * 1' # Mondays, after Renovate's lock file maintenance
  workflow_run:
    workflows: [Release] # the name of the one that releases; closes the issue
    types: [completed]
  workflow_dispatch:

permissions: {}

jobs:
  release-due:
    # Only after a release, if that workflow also runs for something else. Tags
    # without the `v` need another test.
    if: github.event_name != 'workflow_run' || startsWith(github.event.workflow_run.head_branch, 'v')
    permissions:
      contents: read
      issues: write
    uses: xiphux/workflows/.github/workflows/release-due.yml@<commit> # v1.0.0
    with:
      kind: binary
```

Pin the commit, with its tag in the comment, and Renovate proposes the updates.

`release: published` would be the obvious trigger, but GitHub starts nothing for a release that a workflow created with its own token. zizmor warns about `workflow_run`, which is dangerous when the run uses code or artifacts from the run before it. This one checks out only the default branch.

### What counts as shipping

| `kind` | What is compared |
| --- | --- |
| `binary` | The packages in `Cargo.lock`, `uv.lock` or `pnpm-lock.yaml` that the runtime dependencies reach. |
| `image` | The same, the images the `Dockerfile` builds from, and a [Grype](https://github.com/anchore/grype) scan of the released image and the default branch's. |
| `library` | What an install acts on in `package.json`: dependency and peer ranges, `engines`, `exports` and `bin`. Consumers resolve the ranges themselves, so the lockfile is ignored. |

| Input | Meaning | Default |
| --- | --- | --- |
| `kind` | See above. | required |
| `bundled` | For `binary` and `image`: development dependencies compiled into what ships, such as the ones a bundler inlines. With pnpm, list every one whose code ships: a peer dependency of a listed package, or of anything it brings in, is taken for a build tool if it is a development dependency that is not listed. | none |
| `paths` | Files or directories that ship as they are. Any change counts. | none |
| `manifests` | For `library`: its published `package.json` files. | `package.json` |
| `image` | For `image`: its name, without a tag. It must be public. | `ghcr.io/<repository>` |
| `branch-tag` | For `image`: the tag the default branch publishes. | `main` |
| `max-age-days` | How long a change may wait. | `30` |

Lists are separated by whitespace.

### Limits

- The last release is the nearest version tag (`v1.2.3` or `1.2.3`) that the default branch contains. If the project has GitHub releases, the tag must have one; create it last, after everything else is published. A prerelease such as `v1.2.3-alpha.1` counts. An image's tag is the version tag without the `v`.
- A repository can call this once: a second call would share the first one's issue.
- A `.grype.yaml` at the repository's root applies to both image scans, so a finding it ignores is not reported.
- Cargo and pnpm workspaces, and projects that are not at the repository's root, are not supported.
- For `binary` and `image`, the names and versions of shipped packages are sent to [OSV](https://osv.dev). Mind that in a private repository with private packages.

## GHCR cleanup

A project that publishes an image for every commit collects them without end. This workflow keeps the 20 newest of those over two days old and deletes the rest, along with untagged leftovers of failed builds. It never deletes:

- `latest`, `main` and `master`;
- versions, with or without a `v`: `1`, `1.2`, `1.2.3` and `1.2.3-alpha.1`;
- anything changed in the last two days, which a build may still be about to tag;
- a platform's manifest or an attestation that a kept image points at;
- `sha256-` tags, which hold a signature or attestation, until the image they are for is deleted.

Any other tag counts as a commit image. Deleting one deletes its platforms' manifests too, whatever their age or own tags, unless another image points at them. So put version tags on the image as a whole, not on one platform's manifest.

Afterwards it checks every image that still has a tag, and the run fails if one lacks a manifest it points at.

Add `.github/workflows/ghcr-cleanup.yml` to the project:

```yaml
name: GHCR cleanup

on:
  schedule:
    - cron: '17 4 * * 0' # Sundays
  workflow_dispatch:
    inputs:
      dry-run:
        description: Only log what would be deleted
        type: boolean
        default: false

permissions: {}

jobs:
  cleanup:
    permissions:
      packages: write
    uses: xiphux/workflows/.github/workflows/ghcr-cleanup.yml@<commit> # v1.2.0
    with:
      package: app
      dry-run: ${{ inputs.dry-run || false }}
```

| Input | Meaning | Default |
| --- | --- | --- |
| `package` | The package's name, without its owner. The repository's owner must own it, and the repository needs the Admin role on it, which it has if its workflow created the package. | required |
| `keep` | How many commit images over two days old to keep. | `20` |
| `dry-run` | Only log what would be deleted. | `false` |

Start with a dry run from the Actions tab: a deleted image can only be restored for 30 days. It deletes nothing, so it does not show whether the repository has the Admin role. A first cleanup of over 1,000 images may reach GitHub's rate limit and time out; the next run continues it.

## Prune pull request caches

Only the pull request that saved an Actions cache can restore it, so nothing reads it once that is closed. It still counts towards the repository's 10 GB, and at that limit GitHub evicts the least recently used caches, the default branch's included. This workflow deletes the caches of every closed pull request. It keeps those of open ones and of branches.

Add `.github/workflows/prune-pr-caches.yml` to the project:

```yaml
name: Prune pull request caches

on:
  schedule:
    - cron: '23 10 * * 1' # Mondays, after Renovate's weekend updates
  workflow_dispatch:

permissions: {}

jobs:
  prune:
    permissions:
      actions: write
      pull-requests: read
    uses: xiphux/workflows/.github/workflows/prune-pr-caches.yml@<commit> # v1.2.0
```

Weekly suits a private repository, where each run is billed as a whole minute. A public one can prune as each pull request closes instead, by replacing the schedule with:

```yaml
  pull_request:
    types: [closed]
```

A fork's pull request has a read-only token, so the job then needs `if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository`.

## Checks

Put these in one job that runs on every push and pull request:

```yaml
jobs:
  checks:
    runs-on: ubuntu-26.04
    timeout-minutes: 10
    permissions:
      contents: read
      actions: read # for the audit
    steps:
      - uses: actions/checkout@<commit> # v7.0.1
        with:
          fetch-depth: 0 # for the audit and gitleaks
          persist-credentials: false

      - uses: pnpm/action-setup@<commit> # v6.1.1

      - uses: xiphux/workflows/audit-dependencies@<commit> # v1.3.0
        with:
          workflows: ci.yml

      - uses: xiphux/workflows/gitleaks@<commit> # v1.3.0
        if: ${{ !cancelled() }}

      - uses: xiphux/workflows/actionlint@<commit> # v1.3.0
        if: ${{ !cancelled() }}

      - uses: xiphux/workflows/zizmor@<commit> # v1.3.0
        if: ${{ !cancelled() }}

      - uses: xiphux/workflows/hadolint@<commit> # v1.3.0
        if: ${{ !cancelled() }}
```

`!cancelled()` runs each one even if an earlier one failed, so that no failure hides another.

- **gitleaks** reads the project's `.gitleaks.toml` and `.gitleaksignore`. Allow a false positive with a `gitleaks:allow` comment on its line, or by its fingerprint in `.gitleaksignore` once it is in the history.
- **actionlint** takes `directories`, if there are other `.github` directories to check, as in a template: `. template`. It reads `.github/actionlint.yaml`.
- **zizmor** reads `.github/zizmor.yml`.
- **hadolint** takes `dockerfiles`, which is `Dockerfile` by default. Leave it out of a project that has none.

Lists are separated by whitespace.

## Audit dependencies

Failing on every known advisory would block every pull request as soon as one is published, and two that each fix one could never merge. This action fails only on a high or critical advisory that the change adds. One that was there before is a warning, unless only development dependencies had it and now production ones do.

It compares with the last commit of the target branch whose audit passed, which it finds in the workflow runs. A push of several commits, or one after a failed run, therefore cannot slip an advisory in.

| Input | Meaning | Default |
| --- | --- | --- |
| `workflows` | File names of the workflows that audit on a push. If `deploy.yml` calls `ci.yml`, that is `deploy.yml`. | required |
| `job` | The name of the job that audits in those workflows, in any case. | `checks` |
| `directory` | The project, which has a `pnpm-lock.yaml` or a `package-lock.json`. | `.` |
| `production-only` | Leave out development dependencies. | `false` |

- The audit has to run on every push, in a job that nothing skips. An earlier pass says nothing about advisories published since.
- To accept an advisory after a review, add it to pnpm's `auditConfig.ignoreGhsas` with the reason. npm has no such list.
- An `.npmrc` or `pnpm-workspace.yaml` that sets a proxy or a certificate is refused, because the audit could then be answered by something other than the registry.
- Manual runs are never compared with, because one may have checked out an older commit than it is recorded against.
- Locally, from the project: `python3 ../workflows/audit-dependencies/run.py`. It compares with HEAD's parent.

For another ecosystem, `audit-baseline` takes the same `workflows` and `job`, and its output `sha` is the commit to compare with. It is empty if there is none, and everything then counts as new.

## Changelog

GitHub can write a release's notes, but from pull requests, and it cannot tell a change worth knowing about from one that is not. This action takes them from `CHANGELOG.md` instead, and fails a release that has none. The file is:

```markdown
# Changelog

What changed for the people who use this, newest first.

## Unreleased

## v1.1.0

### Added

- What a user can do now.

## v1.0.0

- The first release.
```

- A version is written like its tag, with a `v` everywhere or nowhere. Prereleases such as `v1.1.0-beta.1` sort as in semver.
- The subheadings are `Breaking`, `Added`, `Changed`, `Fixed` and `Security`, and `Breaking` comes first.
- Every version has an entry. `## Unreleased` stays when it is empty.
- HTML comments, and headings underlined with `---` or `===`, are refused.

Check it with the other [checks](#checks):

```yaml
      - uses: xiphux/workflows/changelog@<commit> # v1.4.0
        if: ${{ !cancelled() }}
```

This also fails if the version in `package.json` has no section, so a commit that sets a version without its notes fails before it is tagged.

In the workflow that releases, give it the tag. Do so before anything is published, and again in the job that creates the release. If the workflow also runs on branches, those steps need `if: github.ref_type == 'tag'`.

```yaml
  github-release:
    needs: publish
    runs-on: ubuntu-26.04
    timeout-minutes: 5
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@<commit> # v7.0.1
        with:
          persist-credentials: false

      - uses: xiphux/workflows/changelog@<commit> # v1.4.0
        id: changelog
        with:
          tag: ${{ github.ref_name }}

      - env:
          GH_TOKEN: ${{ github.token }}
          TAG: ${{ github.ref_name }}
          NOTES: ${{ steps.changelog.outputs.notes }}
          PRERELEASE: ${{ steps.changelog.outputs.prerelease }}
        run: |
          gh release create "$TAG" --verify-tag --title "$TAG" \
            --notes-file "${NOTES:?}" --prerelease="${PRERELEASE:?}"
```

| Input | Meaning | Default |
| --- | --- | --- |
| `manifests` | The `package.json`, `pyproject.toml` or `Cargo.toml` files that hold the version. Empty if none does. | `package.json` |
| `tag` | The tag being released. It must have a section, and name the version in every manifest. | none |
| `image` | A container image to say how to pull at the top of the notes, without a tag. Its tag is the version without the `v`. | none |

The output `notes` is a file with the version's section and a link to its commits, and `prerelease` is `true` or `false`. Wrapped lines are joined, because GitHub shows a line break in a release's notes.

Locally, from the project: `python3 ../workflows/changelog/run.py`, with the inputs as `INPUT_MANIFESTS` and `INPUT_TAG`. A tag also needs `GITHUB_REPOSITORY`, and prints the notes.

## Earlier pass

Merging an up-to-date pull request gives the default branch files that were just tested, and a release tag names a commit that was tested when it was pushed. This action finds that earlier run, so that a project can skip its checks. It reports a pass if:

- the commit's own latest run on a push passed; or
- on the default branch, the commit merges a pull request whose latest run passed, the merge changed none of its files, and it was not behind the default branch. A tag does not use this one, and neither does a commit whose own run on a push failed or has not finished.

Otherwise it reports nothing, and the checks run: on a pull request, on another branch, on a schedule, when started by hand, in a re-run, and when GitHub does not answer. An error, such as a missing permission, is also shown as a warning.

```yaml
on:
  pull_request:
    branches: [main] # required, see below
  push:
    branches: [main]
  workflow_call: # by the release, on a tag

jobs:
  gate:
    if: github.ref == 'refs/heads/main' || github.ref_type == 'tag'
    runs-on: ubuntu-26.04
    timeout-minutes: 5
    continue-on-error: true
    permissions:
      contents: read
      actions: read
    outputs:
      passed: ${{ steps.earlier.outputs.passed }}
    steps:
      - id: earlier
        uses: xiphux/workflows/earlier-pass@<commit> # v1.6.0
        with:
          workflows: ci.yml

  test:
    needs: gate
    if: ${{ !cancelled() && needs.gate.outputs.passed != 'true' }}
```

- **Run the workflows only for pull requests to the default branch.** One for another branch is tested together with that branch, and GitHub does not record which one a run was for. Changing a pull request's target starts no new run, so without the filter it could be merged on a pass that it only had there.
- **Write the condition as above.** With `!cancelled()` the checks also run when `gate` was skipped or broke. Give every job that may skip exactly this condition, and none `continue-on-error`, or a run could pass without its checks.
- **Never skip a dependency audit.** Its answer changes while the files stay the same. The job that always runs also keeps a called workflow from ending as skipped, which skips the jobs that need it.
- **Do not skip a job that decides in its steps what to do,** for instance from what a pull request changed. It passes whether or not it did anything. Make that decision in the job's `if` and list the job under `jobs`, or let it always run.
- A workflow that calls this one has to grant `actions: read` too.

| Input | Meaning | Default |
| --- | --- | --- |
| `workflows` | File names of the workflows whose runs, on a push or a pull request, include all the checks. If a release workflow calls `ci.yml`, a run is recorded under the caller's name: list `ci.yml`, and the caller only if it runs on the default branch too. If several of them ran on the commit, all must have passed. | required |
| `jobs` | Jobs that a pull request's run may skip and still pass, one on each line, each version of a matrix by its full name: `test (22)`. | none |

| Output | Meaning |
| --- | --- |
| `passed` | `true`, or empty. |
| `jobs-passed` | `true` if `passed` is and every one of `jobs` ran and passed, or empty. Those jobs test this output instead of `passed`. |

The answer is about the commit that the run is for. A job that checks out another one, as a rollback by hand might, must not use it. It also relies on the default branch never being force-pushed.

## Playwright browsers

Installs the browsers that the project's version of Playwright wants, and the system packages they need. The browsers are cached, and an install that stalls is tried again. Use it after the project's packages are installed:

```yaml
      - uses: xiphux/workflows/playwright-browsers@<commit> # v1.5.0
        with:
          browsers: chromium webkit
```

| Input | Meaning | Default |
| --- | --- | --- |
| `browsers` | The browsers to install, separated by whitespace. | `chromium` |
| `directory` | The project whose `node_modules` has Playwright. | `.` |

It needs an Ubuntu runner that GitHub hosts. Give the job a few minutes more than its tests take: three stalled attempts last over nine.

## OIDC subject

A role that trusts GitHub's OIDC tokens has to match their subject exactly, and a mismatch only says that access was denied. This action prints the claims of the token that its job gets, and the repository's settings for the subject. It never prints the token, and changes nothing.

It is a step and not a workflow to call, because a token requested in a called workflow names that workflow. Add `.github/workflows/oidc-subject.yml` to the project, and run it by hand on the branch that deploys:

```yaml
name: OIDC subject

on:
  workflow_dispatch:
    inputs:
      environment:
        description: An existing environment to read a token from too
        type: string

permissions: {}

jobs:
  subject:
    runs-on: ubuntu-26.04
    timeout-minutes: 5
    permissions:
      id-token: write
      actions: read # for the repository's settings
    steps:
      - uses: xiphux/workflows/oidc-subject@<commit> # v1.5.0

  in-environment:
    if: inputs.environment != ''
    runs-on: ubuntu-26.04
    timeout-minutes: 5
    environment: ${{ inputs.environment }}
    permissions:
      id-token: write
      actions: read
    steps:
      - uses: xiphux/workflows/oidc-subject@<commit> # v1.5.0
```

GitHub creates an environment that a job names if there is none, so name an existing one. The run also appears among that environment's deployments. If the deploy job is in a called workflow, its token's `job_workflow_ref` names that workflow instead of this one. `audience` is `sts.amazonaws.com` by default.

## Releasing

Tag a commit on `main`: `git tag v1.0.1 && git push origin v1.0.1`. Callers pin a commit, so nothing changes for them until they take the update. A change to an input that breaks callers is a major version, and so is needing a permission that callers do not grant yet: GitHub refuses to start such a call.

## License

MIT — see `LICENSE`.
