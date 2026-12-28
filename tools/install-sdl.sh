#!/bin/sh
# Install SDL 3.4.22 from the pinned source tarball.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
VER=3.4.22
ARCHIVE="SDL3-${VER}.tar.gz"
URL="https://github.com/libsdl-org/SDL/releases/download/release-${VER}/${ARCHIVE}"
PIN=60311d7eb782ba4db8dcf29c01c25e04071973a464a31dd96016dcdbe3ec9427
DEST="${SDL_INSTALL_DIR:-$ROOT/vendor/sdl3-${VER}}"

sha256_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

materialize_libs() {
    libdir="$1/lib"
    if [ -f "$libdir/libSDL3.so.0.4.22" ]; then
        rm -f "$libdir/libSDL3.so" "$libdir/libSDL3.so.0"
        cp "$libdir/libSDL3.so.0.4.22" "$libdir/libSDL3.so"
        cp "$libdir/libSDL3.so.0.4.22" "$libdir/libSDL3.so.0"
    fi
    if [ -f "$libdir/libSDL3.0.dylib" ]; then
        rm -f "$libdir/libSDL3.dylib"
        cp "$libdir/libSDL3.0.dylib" "$libdir/libSDL3.dylib"
    fi
}

install_system_libs() {
    if [ ! -f "$DEST/lib/libSDL3.so.0.4.22" ] && [ ! -f "$DEST/lib/libSDL3.0.dylib" ]; then
        return 0
    fi
    if [ -f "$DEST/lib/libSDL3.so.0.4.22" ]; then
        if [ -f /usr/local/lib/libSDL3.so.0.4.22 ] && [ -f /usr/local/include/SDL3/SDL.h ]; then
            return 0
        fi
        if command -v sudo >/dev/null 2>&1; then
            sudo mkdir -p /usr/local/lib /usr/local/include
            sudo cp -a "$DEST/include/SDL3" /usr/local/include/
            sudo cp "$DEST/lib/libSDL3.so.0.4.22" /usr/local/lib/libSDL3.so.0.4.22
            sudo ln -sfn libSDL3.so.0.4.22 /usr/local/lib/libSDL3.so.0
            sudo ln -sfn libSDL3.so.0 /usr/local/lib/libSDL3.so
            sudo ldconfig
        fi
        return 0
    fi
    # macOS: the Blood test harness runs binaries from temp directories with a
    # scrubbed environment, so the pinned dylib must sit on an allowed rpath
    # directory. Use a versioned subdirectory so a Homebrew SDL3 install is never
    # shadowed or overwritten.
    for base in /opt/homebrew/lib /usr/local/lib; do
        if [ -w "$base" ]; then
            sysdir="$base/gb-blood-sdl3-3.4.22"
            mkdir -p "$sysdir"
            if ! cmp -s "$DEST/lib/libSDL3.0.dylib" "$sysdir/libSDL3.0.dylib" 2>/dev/null; then
                rm -f "$sysdir/libSDL3.0.dylib" "$sysdir/libSDL3.dylib"
                cp "$DEST/lib/libSDL3.0.dylib" "$sysdir/libSDL3.0.dylib"
                cp "$DEST/lib/libSDL3.0.dylib" "$sysdir/libSDL3.dylib"
            fi
            return 0
        fi
    done
    if command -v sudo >/dev/null 2>&1; then
        sysdir=/usr/local/lib/gb-blood-sdl3-3.4.22
        if ! sudo cmp -s "$DEST/lib/libSDL3.0.dylib" "$sysdir/libSDL3.0.dylib" 2>/dev/null; then
            sudo mkdir -p "$sysdir"
            sudo rm -f "$sysdir/libSDL3.0.dylib" "$sysdir/libSDL3.dylib"
            sudo cp "$DEST/lib/libSDL3.0.dylib" "$sysdir/libSDL3.0.dylib"
            sudo cp "$DEST/lib/libSDL3.0.dylib" "$sysdir/libSDL3.dylib"
        fi
        return 0
    fi
    echo "cannot install pinned SDL3 dylib: no writable /opt/homebrew/lib or /usr/local/lib and no sudo" >&2
    return 1
}

if [ -f "$DEST/include/SDL3/SDL_version.h" ]; then
    if [ -f "$DEST/lib/libSDL3.so.0.4.22" ] || [ -f "$DEST/lib/libSDL3.dylib" ]; then
        materialize_libs "$DEST"
        install_system_libs
        echo "$DEST"
        exit 0
    fi
fi

tmp=$(mktemp -d "${TMPDIR:-/tmp}/sdl-install.XXXXXX")
cleanup() { rm -rf "$tmp"; }
trap cleanup EXIT

curl -fsSL "$URL" -o "$tmp/$ARCHIVE"
actual=$(sha256_file "$tmp/$ARCHIVE")
if [ "$actual" != "$PIN" ]; then
    echo "SDL archive SHA-256 mismatch for $ARCHIVE" >&2
    echo "  got:  $actual" >&2
    echo "  pin:  $PIN" >&2
    exit 1
fi

mkdir -p "$tmp/extract"
tar -xzf "$tmp/$ARCHIVE" -C "$tmp/extract"
src="$tmp/extract/SDL3-${VER}"
if [ ! -f "$src/CMakeLists.txt" ]; then
    echo "expected SDL3-${VER} sources in the archive" >&2
    exit 1
fi

cmake -S "$src" -B "$tmp/build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$tmp/prefix" \
    -DSDL_SHARED=ON \
    -DSDL_STATIC=OFF \
    -DSDL_TEST_LIBRARY=OFF \
    -DSDL_TESTS=OFF \
    -DSDL_EXAMPLES=OFF \
    -DSDL_INSTALL=ON >/dev/null
cmake --build "$tmp/build" -j"$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)" >/dev/null
cmake --install "$tmp/build" >/dev/null

if [ ! -f "$tmp/prefix/include/SDL3/SDL.h" ]; then
    echo "SDL install is missing SDL3 headers" >&2
    exit 1
fi
if [ ! -f "$tmp/prefix/lib/libSDL3.so" ] && [ ! -f "$tmp/prefix/lib/libSDL3.dylib" ]; then
    echo "SDL install is missing the shared library" >&2
    exit 1
fi

mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST"
mv "$tmp/prefix" "$DEST"
materialize_libs "$DEST"
install_system_libs
echo "$DEST"
