#!/usr/bin/env bash
set -euo pipefail

project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
uzebox_root=$(cd -- "${1:?Usage: build.sh /path/to/uzebox}" && pwd)

# Build packrom from the same published revision as the unmodified kernel.
mkdir -p "$uzebox_root/bin"
make -C "$uzebox_root/tools/packrom" release DEST_DIR="$uzebox_root/bin"

build_options=(
  "KERNEL_DIR=$uzebox_root/kernel"
  "UZEBIN_DIR=$uzebox_root/bin"
)
make -C "$project_root/default" "${build_options[@]}" clean
make -C "$project_root/default" --jobs=2 "${build_options[@]}" all
make -C "$project_root/default" "${build_options[@]}" verify dist

# packrom's dependency= payload includes assets, quests, scores and the audio VM.
sha256sum "$project_root/dist/TOORUMQU.UZE"
