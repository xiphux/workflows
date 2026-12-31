# CLAUDE.md

Shared, reusable GitHub Actions workflows. README.md says what each one does and how a project calls it.

## Commands

```bash
PYTHONPATH=src python3 -m unittest discover -t . -s tests   # all tests
PYTHONPATH=src python3 -m unittest tests.unit.release_due.test_report
uvx ruff check . && uvx ruff format .
actionlint && zizmor .

# Print what release-due would write for a project, without touching GitHub
env -u GITHUB_TOKEN GITHUB_WORKSPACE=../foundry GITHUB_REPOSITORY=xiphux/foundry \
  INPUT_KIND=binary python3 -I release-due/run.py
```

Without `-u GITHUB_TOKEN`, and with a token set, the last command writes to the real repository's issues. `prune-pr-caches/run.py` always needs a token and deletes caches; `ghcr-cleanup/run.py` only reads.

## Layout

- `.github/workflows/<name>.yml`: a reusable workflow (`ci.yml` is this repository's own). GitHub requires them to be directly in this directory.
- `<name>/action.yml`: the action the workflow runs, with a small entry point.
- `src/<name>/`: its code. `src/shared/` is for what several of them use. `tests/unit/` mirrors it one to one, and `tests/e2e/` runs the entry point against stand-in servers.

## Rules

- **Public repository, called by private ones.** No secrets, and nothing about a private project, in code, examples, tests or commit messages.
- **Standard library only.** The code runs with a token that can write to the caller's repository, so it installs nothing.
- **Refer to an action here as `$/<name>`**, which is this repository at the commit the caller pinned. `./<name>` would look in the caller's checkout.
- **Pass inputs to a script through `env`**, never by `${{ }}` inside `run`.
- **Fail rather than guess.** An error must stop the run: a check that quietly reads nothing would close an issue that is still true.
- Actions are pinned by commit and images by digest. Renovate moves both, the images through the custom manager in `.github/renovate.json5`.
