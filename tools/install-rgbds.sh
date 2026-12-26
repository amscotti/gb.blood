#!/bin/sh
# Install RGBDS 1.0.5 for SameBoy boot ROMs and SameSuite.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
VER=1.0.5
DEST="${RGBDS_INSTALL_DIR:-$ROOT/.tools/rgbds-${VER}}"

if [ -x "$DEST/rgbasm" ]; then
    echo "$DEST"
    exit 0
fi

platform=$(uname -sm)
case "$platform" in
    "Linux x86_64")
        archive=rgbds-linux-x86_64.tar.xz
        pin=442bcfc3c18e0ca8c1746640a4808cee3f4c5b234c2965d5f8d648aba1b9dba8
        kind=tarxz
        ;;
    "Darwin arm64"|"Darwin x86_64")
        archive=rgbds-macos.zip
        pin=4fe65fcf3383de06e048e6af2b7524fff1966315307a49c6a37d2c2df1ad969c
        kind=zip
        ;;
    *)
        echo "no pinned RGBDS ${VER} binary for ${platform}" >&2
        exit 1
        ;;
esac

sha256_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

tmp=$(mktemp -d "${TMPDIR:-/tmp}/rgbds-install.XXXXXX")
cleanup() { rm -rf "$tmp"; }
trap cleanup EXIT

url="https://github.com/gbdev/rgbds/releases/download/v${VER}/${archive}"
curl -fsSL "$url" -o "$tmp/$archive"
actual=$(sha256_file "$tmp/$archive")
if [ "$actual" != "$pin" ]; then
    echo "RGBDS archive SHA-256 mismatch" >&2
    echo "  got: $actual" >&2
    echo "  pin: $pin" >&2
    exit 1
fi

mkdir -p "$tmp/extract"
if [ "$kind" = tarxz ]; then
    tar -xJf "$tmp/$archive" -C "$tmp/extract"
else
    unzip -q "$tmp/$archive" -d "$tmp/extract"
fi

rgbasm_path=$(find "$tmp/extract" -type f -name rgbasm | head -n 1)
if [ -z "$rgbasm_path" ]; then
    echo "RGBDS archive did not contain rgbasm" >&2
    exit 1
fi
bindir=$(dirname "$rgbasm_path")
mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST"
mkdir -p "$DEST"
cp -a "$bindir"/. "$DEST/"
chmod +x "$DEST"/rgbasm "$DEST"/rgblink "$DEST"/rgbfix "$DEST"/rgbgfx
echo "$DEST"
