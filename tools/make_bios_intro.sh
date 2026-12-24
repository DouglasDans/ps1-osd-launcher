#!/usr/bin/env bash
# Records the Sony intro of a PS1 BIOS into assets/bios_intro.trace.
# usage: tools/make_bios_intro.sh <bios.bin>
#
# With REALESRGAN pointing to a realesrgan-ncnn-vulkan binary (its models/
# folder next to it), the logo textures are also upscaled into
# assets/bios_textures/ (HD replacements; JINC2 filtering is used without them).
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

if [ -n "${REALESRGAN:-}" ]; then
    rm -rf "$root/assets/bios_textures"
    (cd "$root" && "$python" -m src.psx.textures assets/bios_intro.trace assets/bios_textures "$REALESRGAN" \
        2> >(grep -v '^\[' >&2))
    echo "texturas HD salvas em $root/assets/bios_textures"
fi
