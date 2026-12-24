#!/usr/bin/env bash
# Records the Sony intro of a PS1 BIOS into assets/bios_intro.trace.
# usage: tools/make_bios_intro.sh <bios.bin>
#
# The lettering of the logo is redrawn as vectors into assets/bios_textures/
# (tools/vector_logo.py).
#
# The wait for the drive isn't recorded: disc_check_seconds in apps.ini sets it
# when the intro plays, and the jingle is synthesized from the trace then.
set -euo pipefail

bios="${1:?usage: $0 <bios.bin>}"
root="$(cd "$(dirname "$0")/.." && pwd)"
python="${PYTHON:-$root/.venv/bin/python}"
export PYGAME_HIDE_SUPPORT_PROMPT=1
[ -x "$python" ] || python=python3

make -s -C "$root/tools/psxtrace"
env -u CD_SPINUP "$root/tools/psxtrace/psxtrace" "$bios" "$root/assets/bios_intro.trace" \
    2> >(grep -v '^\[post' >&2)
echo "intro salva em $root/assets/bios_intro.trace"

(cd "$root" && "$python" tools/vector_logo.py assets/bios_intro.trace assets/bios_textures)
