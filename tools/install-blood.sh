#!/bin/sh
# Install Blood 0.0.23 from the verified GitHub release archives.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
VER=0.0.23
BASE="https://github.com/anomalyco/blood/releases/download/v${VER}"
DEST="${BLOOD_INSTALL_DIR:-$ROOT/.tools/blood-${VER}}"

PIN_linux_x86_64=22bc7b4896607dfc0d69dab91db54416b94367b81646e77d12054f682866ec9a
PIN_linux_arm64=d91624e00ac7560d213b17b6e0e44bd147710971a15a4fbd6985bf6efb506d7e
PIN_macos_arm64=f211878a859e2c230a952092a10b07979783afc18d68ab321f4ea927c3e34355

platform=$(uname -sm)
case "$platform" in
    "Linux x86_64") host=linux-x86_64; pin=$PIN_linux_x86_64 ;;
    "Linux aarch64") host=linux-arm64; pin=$PIN_linux_arm64 ;;
    "Darwin arm64") host=macos-arm64; pin=$PIN_macos_arm64 ;;
    *)
        echo "no pinned Blood ${VER} archive for ${platform}" >&2
        exit 1
        ;;
esac

archive="blood-${VER}-${host}.tar.gz"

sha256_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

if [ -x "$DEST/blood" ]; then
    installed=$("$DEST/blood" --version 2>/dev/null || true)
    case "$installed" in
        *" ${VER}"*|*"${VER} "*)
            echo "$DEST/blood"
            exit 0
            ;;
    esac
fi

tmp=$(mktemp -d "${TMPDIR:-/tmp}/blood-install.XXXXXX")
cleanup() { rm -rf "$tmp"; }
trap cleanup EXIT

curl -fsSL "$BASE/SHA256SUMS.txt" -o "$tmp/SHA256SUMS.txt"
curl -fsSL "$BASE/$archive" -o "$tmp/$archive"

sums_hash=$(awk -v name="$archive" '$2 == name { print $1 }' "$tmp/SHA256SUMS.txt")
if [ -z "$sums_hash" ]; then
    echo "SHA256SUMS.txt does not list $archive" >&2
    exit 1
fi
if [ "$sums_hash" != "$pin" ]; then
    echo "SHA256SUMS.txt hash for $archive does not match the pinned digest" >&2
    echo "  sums: $sums_hash" >&2
    echo "  pin:  $pin" >&2
    exit 1
fi

actual=$(sha256_file "$tmp/$archive")
if [ "$actual" != "$pin" ]; then
    echo "archive SHA-256 mismatch for $archive" >&2
    echo "  got:  $actual" >&2
    echo "  pin:  $pin" >&2
    exit 1
fi

mkdir -p "$tmp/extract"
tar -xzf "$tmp/$archive" -C "$tmp/extract"
if [ ! -x "$tmp/extract/blood" ] || [ ! -d "$tmp/extract/std-store" ]; then
    echo "expected blood and std-store at the archive root" >&2
    exit 1
fi

mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST"
mv "$tmp/extract" "$DEST"
echo "$DEST/blood"
