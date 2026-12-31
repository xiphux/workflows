#!/usr/bin/env bash
# Outputs the cache's key for $BROWSERS, in a project that has Playwright.
#
# A browser links against the libraries of the Ubuntu it was downloaded on, so
# the runner's image is in the key. So are the browsers: a cache is never saved
# again under its key, so one added later would be downloaded on every run.
set -euo pipefail

: "${BROWSERS?}"
read -ra browsers <<< "${BROWSERS//$'\n'/ }"
if [ "${#browsers[@]}" -eq 0 ]; then
  echo "::error title=Playwright browsers::Name at least one browser."
  exit 1
fi
version=$(node_modules/.bin/playwright --version)
name=$(IFS=-; echo "${browsers[*]}")
echo "key=playwright-${ImageOS:?}-${version##* }-$name" >> "$GITHUB_OUTPUT"
