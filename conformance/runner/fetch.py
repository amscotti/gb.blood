#!/usr/bin/env python3
"""Fetch and verify every pinned conformance input."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "conformance" / "manifest.toml"
CACHE = ROOT / "conformance" / "cache"
ROMS = ROOT / "conformance" / "roms"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def extract_tar(archive: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:*") as tar:
        tar.extractall(dest, filter="data")
    children = [p for p in dest.iterdir() if p.is_dir()]
    if len(children) == 1:
        return children[0]
    return dest


def load_manifest() -> dict:
    with MANIFEST.open("rb") as fh:
        return tomllib.load(fh)


def ensure_archive(name: str, spec: dict) -> Path:
    archive = CACHE / spec["archive"]
    if not archive.is_file():
        print(f"fetch {name}: {spec['url']}", flush=True)
        download(spec["url"], archive)
    actual = sha256_file(archive)
    if actual != spec["sha256"]:
        raise SystemExit(
            f"{name} archive SHA-256 mismatch\n  got {actual}\n  pin {spec['sha256']}"
        )
    return archive


def copy_verified(src: Path, dest: Path, expected: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    actual = sha256_file(dest)
    if actual != expected:
        raise SystemExit(
            f"{dest.relative_to(ROOT)} SHA-256 mismatch\n  got {actual}\n  pin {expected}"
        )


def fetch_blargg(manifest: dict) -> None:
    spec = manifest["suites"]["blargg"]
    archive = ensure_archive("blargg", spec)
    extracted = CACHE / "blargg-src"
    if extracted.exists():
        shutil.rmtree(extracted)
    root = extract_tar(archive, extracted)
    for case in manifest["cases"]:
        if case["suite"] != "blargg":
            continue
        src = root / case["source_path"]
        dest = ROOT / case["path"]
        if not src.is_file():
            raise SystemExit(f"missing Blargg ROM {src}")
        copy_verified(src, dest, case["sha256"])


def fetch_mooneye(manifest: dict) -> None:
    spec = manifest["suites"]["mooneye"]
    archive = ensure_archive("mooneye", spec)
    extracted = CACHE / "mooneye-src"
    if extracted.exists():
        shutil.rmtree(extracted)
    root = extract_tar(archive, extracted)
    for case in manifest["cases"]:
        if case["suite"] != "mooneye":
            continue
        src = root / case["source_path"]
        dest = ROOT / case["path"]
        if not src.is_file():
            raise SystemExit(f"missing Mooneye ROM {src}")
        copy_verified(src, dest, case["sha256"])


def fetch_samesuite(manifest: dict) -> None:
    spec = manifest["suites"]["samesuite"]
    archive = ensure_archive("samesuite", spec)
    extracted = CACHE / "samesuite-src"
    if extracted.exists():
        shutil.rmtree(extracted)
    root = extract_tar(archive, extracted)
    rgbds = subprocess.check_output([str(ROOT / "tools" / "install-rgbds.sh")], text=True).strip()
    env = os.environ.copy()
    env["PATH"] = rgbds + os.pathsep + env.get("PATH", "")
    subprocess.check_call(
        ["make", "-C", str(root), "-j", str(os.cpu_count() or 2)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for case in manifest["cases"]:
        if case["suite"] != "samesuite":
            continue
        src = root / case["source_path"]
        dest = ROOT / case["path"]
        if not src.is_file():
            raise SystemExit(f"missing SameSuite ROM {src}")
        copy_verified(src, dest, case["sha256"])


def verify_acid2(manifest: dict) -> None:
    for case in manifest["cases"]:
        if case["suite"] != "acid2":
            continue
        path = ROOT / case["path"]
        if not path.is_file():
            raise SystemExit(f"missing committed acid2 file {path}")
        actual = sha256_file(path)
        if actual != case["sha256"]:
            raise SystemExit(
                f"{case['path']} SHA-256 mismatch\n  got {actual}\n  pin {case['sha256']}"
            )
        ref = case.get("reference")
        if ref:
            ref_path = ROOT / ref
            if not ref_path.is_file():
                raise SystemExit(f"missing acid2 reference {ref}")
            actual_ref = sha256_file(ref_path)
            if actual_ref != case["reference_sha256"]:
                raise SystemExit(
                    f"{ref} SHA-256 mismatch\n  got {actual_ref}\n  pin {case['reference_sha256']}"
                )


def fetch_all() -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    ROMS.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()
    verify_acid2(manifest)
    fetch_blargg(manifest)
    fetch_mooneye(manifest)
    fetch_samesuite(manifest)
    for case in manifest["cases"]:
        path = ROOT / case["path"]
        if not path.is_file():
            raise SystemExit(f"missing fetched ROM {case['path']}")
        actual = sha256_file(path)
        if actual != case["sha256"]:
            raise SystemExit(
                f"{case['path']} SHA-256 mismatch\n  got {actual}\n  pin {case['sha256']}"
            )
    print(f"verified {len(manifest['cases'])} manifest cases", flush=True)
    return manifest


def main() -> int:
    fetch_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
