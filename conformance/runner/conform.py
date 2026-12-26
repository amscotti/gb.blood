#!/usr/bin/env python3
"""Conformance runner and Phase 1 scoreboard writer."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from fetch import ROOT, fetch_all, require_protocol, validate_manifest
from png import differing_pixels, read_png_rgb

ORACLE = ROOT / "conformance" / "oracle" / "build" / "sameboy_oracle"
BOOT = (
    ROOT
    / "conformance"
    / "oracle"
    / "build"
    / "SameBoy-ea667ad79aa28409f034b1fd6da7304e1844750d"
    / "build"
    / "bin"
    / "BootROMs"
)
GB = ROOT / "gb"
REPORTS = ROOT / "conformance" / "reports"


def safe_name(case_id: str) -> str:
    return case_id.replace("/", "__")


def run_oracle(model: str, rom: Path, frames: int, out_rgb: Path, out_json: Path | None) -> None:
    cmd = [
        str(ORACLE),
        "--model",
        model,
        "--rom",
        str(rom),
        "--frames",
        str(frames),
        "--boot-roms",
        str(BOOT),
        "--out-rgb",
        str(out_rgb),
    ]
    if out_json is not None:
        cmd.extend(["--out-json", str(out_json)])
    subprocess.check_call(cmd)


def run_gb(rom: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(GB), str(rom)],
        text=True,
        capture_output=True,
        check=False,
    )


def acid2_oracle_gate(manifest: dict) -> list[dict]:
    results = []
    tmp = Path(tempfile.mkdtemp(prefix="acid2-oracle-"))
    for case in manifest["cases"]:
        if case["suite"] != "acid2":
            continue
        protocol = require_protocol(case)
        if protocol != "reference-image":
            raise SystemExit(f"{case['id']}: acid2 requires the reference-image protocol")
        rgb_path = tmp / f"{safe_name(case['id'])}.rgb"
        run_oracle(case["model"], ROOT / case["path"], case["checkpoint"], rgb_path, None)
        got = rgb_path.read_bytes()
        ref = read_png_rgb(str(ROOT / case["reference"]))
        diffs = differing_pixels(got, ref)
        rec = {
            "id": case["id"],
            "model": case["model"],
            "differing_pixels": diffs,
            "pixels": 23040,
            "ok": diffs == 0,
        }
        results.append(rec)
        print(
            f"acid2 {case['id']}: {diffs} differing pixels out of 23040",
            flush=True,
        )
        if diffs != 0:
            raise SystemExit(f"oracle acid2 mismatch for {case['id']}: {diffs} pixels")
    if len(results) != 3:
        raise SystemExit(f"expected 3 acid2 oracle comparisons, got {len(results)}")
    return results


def oracle_self_compare(manifest: dict) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="oracle-self-"))
    identical = 0
    total = 0
    mismatches = []
    validate_manifest(manifest)
    for case in manifest["cases"]:
        protocol = require_protocol(case)
        total += 1
        rom = ROOT / case["path"]
        stem = safe_name(case["id"])
        a_rgb = tmp / f"{stem}.a.rgb"
        b_rgb = tmp / f"{stem}.b.rgb"
        a_json = tmp / f"{stem}.a.json"
        b_json = tmp / f"{stem}.b.json"
        run_oracle(case["model"], rom, case["checkpoint"], a_rgb, a_json)
        run_oracle(case["model"], rom, case["checkpoint"], b_rgb, b_json)
        same = a_rgb.read_bytes() == b_rgb.read_bytes() and a_json.read_text() == b_json.read_text()
        if same and protocol in {"fibonacci", "reference-image", "oracle-framebuffer"}:
            identical += 1
        else:
            mismatches.append(case["id"])
    report = {
        "engine": "oracle",
        "cases": total,
        "identical": identical,
        "percent_identical": (100.0 * identical / total) if total else 0.0,
        "mismatches": mismatches,
    }
    print(
        f"oracle self-compare: {identical}/{total} identical "
        f"({report['percent_identical']:.1f}%)",
        flush=True,
    )
    if identical != total:
        raise SystemExit("oracle self-compare was not 100% identical")
    return report


def is_mapper_case(case: dict) -> bool:
    return case.get("tier") == "cartridge" or str(case.get("id", "")).startswith(
        "mooneye/emulator-only/"
    )


def gb_baseline(manifest: dict) -> dict:
    cases = []
    passing = 0
    pending = 0
    validate_manifest(manifest)
    for case in manifest["cases"]:
        protocol = require_protocol(case)
        rom = ROOT / case["path"]
        proc = run_gb(rom)
        stderr = (proc.stderr or "") + (proc.stdout or "")
        implemented = proc.returncode == 0
        mapper = is_mapper_case(case)
        if implemented:
            raise SystemExit(
                f"gb unexpectedly succeeded on {case['id']}; Phase 1 must not pass ROMs"
            )
        if mapper:
            if "unsupported cartridge type" in stderr.lower():
                raise SystemExit(
                    f"mapper ROM {case['id']} failed to load as a supported cartridge:\n{stderr}"
                )
            if "not implemented" not in stderr.lower():
                raise SystemExit(
                    f"mapper ROM {case['id']} failed without a clear pending/not-implemented error:\n{stderr}"
                )
            status = "pending"
            pending += 1
        else:
            if "not implemented" not in stderr.lower():
                raise SystemExit(
                    f"gb failed {case['id']} without a clear not-implemented error:\n{stderr}"
                )
            status = "fail"
        rec = {
            "id": case["id"],
            "suite": case["suite"],
            "tier": case["tier"],
            "model": case["model"],
            "protocol": protocol,
            "checkpoint": case["checkpoint"],
            "status": status,
            "gb_exit": proc.returncode,
            "oracle_exception": bool(case.get("oracle_exception")),
            "detail": stderr.strip(),
        }
        cases.append(rec)
    exceptions = [c for c in cases if c["oracle_exception"]]
    failing = len(cases) - passing - pending
    scoreboard = {
        "phase": 1,
        "engine": "gb",
        "cases": len(cases),
        "passing": passing,
        "pending": pending,
        "failing": failing,
        "oracle_exceptions": [c["id"] for c in exceptions],
        "results": cases,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS / "phase-1.json"
    md_path = REPORTS / "phase-1.md"
    json_path.write_text(json.dumps(scoreboard, indent=2) + "\n")
    lines = [
        "# Phase 1 scoreboard",
        "",
        "Phase 1 loads `.gb`, `.gbc`, and `.zip` cartridges and implements ROM-only,",
        "MBC1, MBC2, MBC3, and MBC5 through the cartridge bus. The CPU is not",
        "implemented yet, so `gb` still exits nonzero with a clear",
        "`emulator not implemented yet` error after a successful cartridge load.",
        "Mooneye mapper tests are wired into the runner and remain pending until",
        "the CPU phase. They are not counted as passes. No conformance case passes.",
        "",
        f"- Cases: {scoreboard['cases']}",
        f"- Passing: {scoreboard['passing']}",
        f"- Pending: {scoreboard['pending']}",
        f"- Failing: {scoreboard['failing']}",
        f"- Known oracle exceptions (reported separately): {', '.join(scoreboard['oracle_exceptions'])}",
        "",
        "| Case | Suite | Tier | Model | Protocol | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for rec in cases:
        extra = " (oracle exception)" if rec["oracle_exception"] else ""
        lines.append(
            f"| `{rec['id']}` | {rec['suite']} | {rec['tier']} | {rec['model']} | "
            f"{rec['protocol']} | {rec['status']}{extra} |"
        )
    lines.append("")
    md_path.write_text("\n".join(lines))
    print(f"wrote {md_path.relative_to(ROOT)} and {json_path.relative_to(ROOT)}", flush=True)
    print(
        f"Phase 1 passing cases: {passing}; pending mapper cases: {pending}",
        flush=True,
    )
    return scoreboard


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=("gb", "oracle"), default="gb")
    parser.add_argument("--acid2-only", action="store_true")
    args = parser.parse_args()

    if not ORACLE.is_file():
        raise SystemExit("oracle driver is missing; run ./dev oracle first")

    manifest = fetch_all()
    validate_manifest(manifest)
    if args.acid2_only:
        acid2_oracle_gate(manifest)
        return 0

    acid2_oracle_gate(manifest)
    if args.engine == "oracle":
        oracle_self_compare(manifest)
        return 0

    if not GB.is_file():
        raise SystemExit("gb binary is missing; run ./dev build first")
    version = subprocess.run([str(GB), "--version"], text=True, capture_output=True, check=False)
    if version.returncode != 0:
        raise SystemExit("gb --version failed")
    gb_baseline(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
