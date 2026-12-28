#!/bin/sh
# Fetch, verify, and build SameBoy 1.0.5 plus the headless oracle driver.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
ORACLE_DIR="$ROOT/conformance/oracle"
BUILD="$ORACLE_DIR/build"
CACHE="$ROOT/conformance/cache"
COMMIT=ea667ad79aa28409f034b1fd6da7304e1844750d
ARCHIVE_SHA=919125922211e630f244b979010ba394fee2b23b80147aa98c38c23c8496d365
ARCHIVE_URL="https://github.com/LIJI32/SameBoy/archive/${COMMIT}.tar.gz"
SRC="$BUILD/SameBoy-${COMMIT}"

sha256_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

RGBDS_BIN=$("$ROOT/tools/install-rgbds.sh")
export PATH="$RGBDS_BIN:$PATH"

mkdir -p "$CACHE" "$BUILD"
ARCHIVE="$CACHE/SameBoy-${COMMIT}.tar.gz"
if [ ! -f "$ARCHIVE" ]; then
    curl -fsSL "$ARCHIVE_URL" -o "$ARCHIVE"
fi
actual=$(sha256_file "$ARCHIVE")
if [ "$actual" != "$ARCHIVE_SHA" ]; then
    echo "SameBoy source archive SHA-256 mismatch" >&2
    echo "  got: $actual" >&2
    echo "  pin: $ARCHIVE_SHA" >&2
    exit 1
fi

if [ ! -d "$SRC/Core" ]; then
    rm -rf "$SRC"
    tar -xzf "$ARCHIVE" -C "$BUILD"
fi

# Build SameBoy open-source boot ROMs with RGBDS.
if ! make -C "$SRC" bootroms -j"$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)" >"$BUILD/bootroms.log" 2>&1; then
    cat "$BUILD/bootroms.log" >&2
    echo "SameBoy boot ROM build failed" >&2
    exit 1
fi

BOOT="$SRC/build/bin/BootROMs"
for rom in dmg_boot.bin cgb_boot.bin cgb0_boot.bin mgb_boot.bin; do
    if [ ! -s "$BOOT/$rom" ]; then
        echo "missing boot ROM $BOOT/$rom" >&2
        exit 1
    fi
done

OBJ="$BUILD/obj"
mkdir -p "$OBJ"
CFLAGS="-std=gnu11 -D_GNU_SOURCE -DGB_INTERNAL -DGB_VERSION=\"1.0.5\" -I$SRC -O2 -fPIC -Wno-deprecated-declarations"
for src in "$SRC"/Core/*.c; do
    base=$(basename "$src" .c)
    cc $CFLAGS -c "$src" -o "$OBJ/$base.o"
done

cc $CFLAGS "$ORACLE_DIR/driver.c" "$OBJ"/*.o -lm -o "$BUILD/sameboy_oracle"

if [ ! -x "$BUILD/sameboy_oracle" ]; then
    echo "oracle driver failed to build" >&2
    exit 1
fi

echo "$BUILD/sameboy_oracle"
