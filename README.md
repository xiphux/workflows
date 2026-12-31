# workflows

Shared GitHub Actions workflows for xiphux's repositories.

| Workflow | Use |
| --- | --- |
| [`release-due.yml`](#release-due) | Keeps an issue open while a project has something worth releasing. |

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

## Releasing

Tag a commit on `main`: `git tag v1.0.1 && git push origin v1.0.1`. Callers pin a commit, so nothing changes for them until they take the update. A change to an input that breaks callers is a major version, and so is needing a permission that callers do not grant yet: GitHub refuses to start such a call.

## License

MIT — see `LICENSE`.
