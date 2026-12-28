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

KNOWN_PROTOCOLS = frozenset({"fibonacci", "reference-image", "oracle-framebuffer"})
SUITE_PROTOCOLS = {
    "acid2": "reference-image",
    "mooneye": "fibonacci",
    "blargg": "oracle-framebuffer",
    "samesuite": "oracle-framebuffer",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as out:
        shutil.copyfileobj(response, out)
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


def require_protocol(case: dict) -> str:
    case_id = case.get("id", "<unknown>")
    if "protocol" not in case:
        raise SystemExit(f"{case_id}: missing result protocol")
    protocol = case["protocol"]
    if not isinstance(protocol, str) or protocol.strip() == "":
        raise SystemExit(f"{case_id}: empty result protocol")
    if protocol not in KNOWN_PROTOCOLS:
        raise SystemExit(f"{case_id}: unknown result protocol {protocol!r}")
    suite = case.get("suite")
    expected = SUITE_PROTOCOLS.get(suite)
    if expected is None:
        raise SystemExit(f"{case_id}: unknown suite {suite!r}")
    if protocol != expected:
        raise SystemExit(
            f"{case_id}: protocol {protocol!r} does not match suite {suite!r} "
            f"(expected {expected!r})"
        )
    return protocol


MODELS = frozenset({"dmg", "cgb"})
TIERS = frozenset({"cpu", "cartridge", "dmg-ppu", "cgb", "apu"})
SUITES = frozenset({"acid2", "blargg", "mooneye", "samesuite"})
CASE_KEYS = ("id", "suite", "path", "sha256", "model", "tier", "protocol", "checkpoint")


def validate_manifest(manifest: dict) -> None:
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise SystemExit("manifest has no cases")
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise SystemExit("manifest case is not a table")
        for key in CASE_KEYS:
            if key not in case:
                raise SystemExit(f"{case.get('id', '<unknown>')}: missing {key}")
        case_id = case["id"]
        if not isinstance(case_id, str) or not case_id:
            raise SystemExit("manifest case has invalid id")
        if case_id in seen:
            raise SystemExit(f"duplicate manifest case id {case_id}")
        seen.add(case_id)
        if case.get("suite") not in SUITES:
            raise SystemExit(f"{case_id}: unknown suite {case.get('suite')!r}")
        require_protocol(case)
        if case.get("model") not in MODELS:
            raise SystemExit(f"{case_id}: invalid model {case.get('model')!r}")
        if case.get("tier") not in TIERS:
            raise SystemExit(f"{case_id}: invalid tier {case.get('tier')!r}")
        checkpoint = case.get("checkpoint")
        if not isinstance(checkpoint, int) or checkpoint < 1:
            raise SystemExit(f"{case_id}: invalid checkpoint {checkpoint!r}")
        sha = case.get("sha256")
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise SystemExit(f"{case_id}: invalid sha256")
        rel = case.get("path")
        if not isinstance(rel, str) or not rel.startswith("conformance/roms/") or ".." in Path(rel).parts:
            raise SystemExit(f"{case_id}: invalid path {rel!r}")
        if case["protocol"] == "reference-image":
            ref = case.get("reference")
            ref_sha = case.get("reference_sha256")
            if not isinstance(ref, str) or not ref.startswith("conformance/roms/") or not isinstance(ref_sha, str) or len(ref_sha) != 64:
                raise SystemExit(f"{case_id}: reference-image case needs reference and reference_sha256")
    suites = manifest.get("suites")
    if not isinstance(suites, dict):
        raise SystemExit("manifest is missing [suites]")
    for name in ("blargg", "mooneye", "samesuite"):
        spec = suites.get(name)
        if not isinstance(spec, dict) or not all(isinstance(spec.get(k), str) and spec.get(k) for k in ("url", "archive", "sha256")):
            raise SystemExit(f"manifest suite {name} is incomplete")
    oracle = manifest.get("oracle")
    if not isinstance(oracle, dict) or oracle.get("name") != "SameBoy" or not isinstance(oracle.get("commit"), str) or not isinstance(oracle.get("archive_sha256"), str):
        raise SystemExit("manifest [oracle] table is incomplete")
    audio = manifest.get("audio")
    audio_keys = ("id", "path", "model", "frames", "sample_rate", "oracle_skip_samples", "rms_max", "max_abs", "length_slack")
    if not isinstance(audio, dict) or not all(k in audio for k in audio_keys):
        raise SystemExit("manifest [audio] table is incomplete")
    if audio.get("model") not in MODELS or audio.get("sample_rate") != 48000:
        raise SystemExit("manifest [audio] table has invalid model or sample rate")
    if audio.get("id") not in seen:
        raise SystemExit("manifest [audio] id is not a case")


def ensure_archive(name: str, spec: dict) -> Path:
    archive = CACHE / spec["archive"]
    if not archive.is_file() or sha256_file(archive) != spec["sha256"]:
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
    validate_manifest(manifest)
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
