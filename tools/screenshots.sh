#!/usr/bin/env bash
# Regenerate the README screenshots in docs/screenshots/{en,de} from the test profiles (Xvfb, fake D-Bus).
# Developer tool. Overview shots wait two minutes so the history graphs have data.
#   tools/screenshots.sh            all screenshots
#   tools/screenshots.sh battery    only the shots whose file name starts with "battery"
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
filter="${1:-}"

# file name                profile                    page      theme  wait
SHOTS=(
  "overview-light          tuxedo-n150cu              overview  light  120"
  "overview-dark           thinkpad-x1-carbon-gen13   overview  dark   120"
  "battery-light           thinkpad-x1-carbon-gen13   battery   light  6"
  "battery-dark            dell-latitude-7450         battery   dark   6"
  "thermals-dark           tuxedo-n150cu              thermal   dark   6"
  "thermals-light          thinkpad-x1-carbon-gen13   thermal   light  6"
  "controls-dark           tuxedo-n150cu-drivers      controls  dark   6"
  "network-light           tuxedo-n150cu              network   light  60"
)

jobs_running() { jobs -rp | wc -l; }
for lang in en de; do
    for line in "${SHOTS[@]}"; do
        read -r file profile page theme wait <<<"$line"
        [[ -n "$filter" && "$file" != "$filter"* ]] && continue
        args=("$profile" --screenshot "$page" "docs/screenshots/$lang/$file.png" --lang "$lang" --wait "$wait")
        [[ "$theme" == dark ]] && args+=(--dark)
        while [[ "$(jobs_running)" -ge 4 ]]; do sleep 1; done
        tools/run-profile.sh "${args[@]}" &
    done
done
wait
