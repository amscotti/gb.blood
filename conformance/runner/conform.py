#!/usr/bin/env python3
"""Conformance runner and Phase 3 scoreboard writer."""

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


PHASE2_TIERS = frozenset({"cpu", "cartridge"})
PHASE2_OPTIONAL = frozenset({"blargg/oam_bug", "blargg/interrupt_time"})
PHASE3_TIERS = frozenset({"cpu", "cartridge", "dmg-ppu"})
FIBONACCI = (3, 5, 8, 13, 21, 34)


def run_gb_headless(
    case: dict, dump_fb: Path | None, dump_json: Path | None
) -> subprocess.CompletedProcess[str]:
    cmd = [
        str(GB),
        "--headless",
        "--model",
        case["model"],
        "--frames",
        str(case["checkpoint"]),
    ]
    if dump_fb is not None:
        cmd.extend(["--dump-fb", str(dump_fb)])
    if dump_json is not None:
        cmd.extend(["--dump-json", str(dump_json)])
    cmd.append(str(ROOT / case["path"]))
    return subprocess.run(cmd, text=True, capture_output=True, check=False)


def phase2_required(case: dict) -> bool:
    return case.get("tier") in PHASE2_TIERS and case["id"] not in PHASE2_OPTIONAL


def phase3_required(case: dict) -> bool:
    if case["id"] in PHASE2_OPTIONAL:
        return False
    if case.get("tier") not in PHASE3_TIERS:
        return False
    return case.get("model") == "dmg"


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


def evaluate_case(case: dict, tmp: Path) -> dict:
    protocol = require_protocol(case)
    stem = safe_name(case["id"])
    dump_fb = (
        tmp / f"{stem}.gb.rgb"
        if protocol in {"oracle-framebuffer", "reference-image"}
        else None
    )
    dump_json = tmp / f"{stem}.gb.json" if protocol == "fibonacci" else None
    proc = run_gb_headless(case, dump_fb, dump_json)
    stderr = ((proc.stderr or "") + (proc.stdout or "")).strip()
    status = "fail"
    detail = stderr
    if proc.returncode != 0:
        if "not implemented" not in stderr.lower() and "illegal opcode" not in stderr.lower():
            detail = stderr or f"gb exited {proc.returncode}"
    elif protocol == "fibonacci":
        state = json.loads(dump_json.read_text())
        regs = (state["b"], state["c"], state["d"], state["e"], state["h"], state["l"])
        if regs == FIBONACCI:
            status = "pass"
            detail = "fibonacci"
        else:
            detail = "registers " + ",".join(str(v) for v in regs)
    elif protocol == "oracle-framebuffer":
        oracle_rgb = tmp / f"{stem}.oracle.rgb"
        run_oracle(case["model"], ROOT / case["path"], case["checkpoint"], oracle_rgb, None)
        got = dump_fb.read_bytes()
        expect = oracle_rgb.read_bytes()
        if got == expect:
            status = "pass"
            detail = "oracle framebuffer match"
        else:
            diffs = sum(
                1
                for i in range(0, min(len(got), len(expect)), 3)
                if got[i : i + 3] != expect[i : i + 3]
            )
            detail = f"{diffs} differing pixels"
    elif protocol == "reference-image":
        if case.get("model") != "dmg":
            detail = "CGB mode is not implemented yet"
        else:
            got = dump_fb.read_bytes()
            ref = read_png_rgb(str(ROOT / case["reference"]))
            diffs = differing_pixels(got, ref)
            if diffs == 0:
                status = "pass"
                detail = "0 differing pixels out of 23040"
            else:
                detail = f"{diffs} differing pixels out of 23040"
    return {
        "id": case["id"],
        "suite": case["suite"],
        "tier": case["tier"],
        "model": case["model"],
        "protocol": protocol,
        "checkpoint": case["checkpoint"],
        "status": status,
        "gb_exit": proc.returncode,
        "oracle_exception": bool(case.get("oracle_exception")),
        "required": phase3_required(case),
        "detail": detail,
    }


def gb_phase3(manifest: dict) -> dict:
    validate_manifest(manifest)
    tmp = Path(tempfile.mkdtemp(prefix="phase3-conform-"))
    cases = []
    for case in manifest["cases"]:
        rec = evaluate_case(case, tmp)
        cases.append(rec)
        print(f"{rec['status']:4} {rec['id']} {rec['detail']}", flush=True)
    passing = sum(1 for rec in cases if rec["status"] == "pass")
    required = [rec for rec in cases if rec["required"]]
    required_pass = sum(1 for rec in required if rec["status"] == "pass")
    required_fail = [rec["id"] for rec in required if rec["status"] != "pass"]
    phase2 = [rec for rec in cases if phase2_required(rec)]
    phase2_pass = sum(1 for rec in phase2 if rec["status"] == "pass")
    exceptions = [rec["id"] for rec in cases if rec["oracle_exception"]]
    scoreboard = {
        "phase": 3,
        "engine": "gb",
        "cases": len(cases),
        "passing": passing,
        "failing": len(cases) - passing,
        "phase2_required": len(phase2),
        "phase2_passing": phase2_pass,
        "phase3_required": len(required),
        "phase3_passing": required_pass,
        "phase3_failing": required_fail,
        "oracle_exceptions": exceptions,
        "results": cases,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS / "phase-3.json"
    md_path = REPORTS / "phase-3.md"
    json_path.write_text(json.dumps(scoreboard, indent=2) + "\n")
    lines = [
        "# Phase 3 scoreboard",
        "",
        "Phase 3 implements the DMG pixel-processing unit: background, window and",
        "its internal line counter, 8x8 and 8x16 sprites, the 10-sprite line limit,",
        "sprite priority, background-to-sprite priority, scrolling, DMG palettes,",
        "STAT modes, LYC coincidence, and LCD enable and disable timing.",
        "DMG output uses shade values `0x00`, `0x55`, `0xAA`, and `0xFF`.",
        "`dmg-acid2` in DMG mode passes only on a pixel-exact match with",
        "`reference-dmg.png`. Mooneye cases pass on the Fibonacci register",
        "signature. Earlier CPU and cartridge gates remain required.",
        "`blargg/oam_bug` needs DMG OAM corruption and `blargg/interrupt_time` is",
        "a CGB ROM, so both stay outside the gate. CGB, APU, SDL, and MCP cases",
        "fail loudly because those phases are not implemented.",
        "",
        f"- Cases: {scoreboard['cases']}",
        f"- Passing: {scoreboard['passing']}",
        f"- Failing: {scoreboard['failing']}",
        f"- Phase 2 required: {scoreboard['phase2_passing']}/{scoreboard['phase2_required']}",
        f"- Phase 3 required: {scoreboard['phase3_passing']}/{scoreboard['phase3_required']}",
        f"- Known oracle exceptions (reported separately): {', '.join(exceptions)}",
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
        f"Phase 3 required passing: {required_pass}/{len(required)}; "
        f"Phase 2 required passing: {phase2_pass}/{len(phase2)}; "
        f"all passing: {passing}/{len(cases)}",
        flush=True,
    )
    if required_fail:
        raise SystemExit("Phase 3 required cases failed: " + ", ".join(required_fail))
    if phase2_pass != len(phase2):
        failed = [rec["id"] for rec in phase2 if rec["status"] != "pass"]
        raise SystemExit("Phase 2 required cases failed: " + ", ".join(failed))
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
    gb_phase3(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
