#!/usr/bin/env bash
# Installs $BROWSERS and the system packages they need, in a project that has
# Playwright. It downloads only the browsers that the cache did not have.
#
# The runner's apt mirror sometimes stalls partway through the packages. apt
# retries a stalled download itself. Past that, an attempt gets three minutes,
# where a healthy one takes one, and the next keeps what was fetched.
set -euo pipefail

: "${BROWSERS:?}"
read -ra browsers <<< "${BROWSERS//$'\n'/ }"

printf '%s\n' 'Acquire::Retries "3";' 'Acquire::http::Timeout "30";' 'DPkg::Lock::Timeout "120";' |
  sudo tee /etc/apt/apt.conf.d/90playwright-browsers > /dev/null

# Playwright runs apt-get under sudo, where timeout cannot stop it, and it
# would hold dpkg's lock against the next attempt. A dpkg still running holds
# it too, which `dpkg --configure` does not wait for, so that is repeated.
clean_up() {
  sudo pkill -KILL -x apt-get || true
  timeout 60 sh -c 'until sudo dpkg --configure -a; do sleep 2; done' || true
}

for attempt in 1 2 3; do
  if timeout -k 15 180 node_modules/.bin/playwright install --with-deps "${browsers[@]}"; then
    exit 0
  fi
  echo "::warning title=Playwright browsers::Installing them failed or stalled (attempt $attempt of 3)."
  clean_up
done
exit 1
