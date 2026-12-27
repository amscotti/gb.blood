#!/usr/bin/env python3
"""Conformance runner and Phase 5 scoreboard writer."""

from __future__ import annotations

import argparse
import json
import math
import struct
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


def run_oracle(
    model: str,
    rom: Path,
    frames: int,
    out_rgb: Path,
    out_json: Path | None,
    out_audio: Path | None = None,
) -> None:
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
    if out_audio is not None:
        cmd.extend(["--out-audio", str(out_audio)])
    subprocess.check_call(cmd)


PHASE2_TIERS = frozenset({"cpu", "cartridge"})
PHASE2_OPTIONAL = frozenset({"blargg/oam_bug", "blargg/interrupt_time"})
PHASE3_TIERS = frozenset({"cpu", "cartridge", "dmg-ppu"})
PHASE4_SAMESUITE = (
    "samesuite/dma/",
    "samesuite/interrupt/",
    "samesuite/ppu/",
)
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


def phase4_required(case: dict) -> bool:
    if phase3_required(case):
        return True
    case_id = case["id"]
    if case_id in {"acid2/dmg-acid2-cgb", "acid2/cgb-acid2-cgb"}:
        return True
    if case_id.startswith("mooneye/misc/"):
        return True
    return case_id.startswith(PHASE4_SAMESUITE)


def phase5_required(case: dict) -> bool:
    if phase4_required(case):
        return True
    if case.get("oracle_exception"):
        return False
    return case.get("tier") == "apu"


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
        "required": phase5_required(case),
        "detail": detail,
    }


def pcm_samples(raw: bytes) -> tuple[int, ...]:
    if len(raw) % 2 != 0:
        raise SystemExit("audio capture length is not a whole number of 16-bit samples")
    count = len(raw) // 2
    return struct.unpack("<" + "h" * count, raw)


def audio_silent(samples: tuple[int, ...]) -> bool:
    return all(sample == 0 for sample in samples)


def compare_audio(manifest: dict, tmp: Path) -> dict:
    spec = manifest.get("audio")
    if not isinstance(spec, dict):
        raise SystemExit("manifest is missing the [audio] table")
    frames = int(spec["frames"])
    skip = int(spec["oracle_skip_samples"])
    rms_max = float(spec["rms_max"])
    max_abs_limit = int(spec["max_abs"])
    length_slack = int(spec["length_slack"])
    rom = ROOT / spec["path"]
    gb_audio = tmp / "gb.raw"
    oracle_audio = tmp / "oracle.raw"
    oracle_rgb = tmp / "oracle-audio.rgb"
    cmd = [
        str(GB),
        "--headless",
        "--model",
        spec["model"],
        "--frames",
        str(frames),
        "--dump-audio",
        str(gb_audio),
        str(rom),
    ]
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise SystemExit("gb audio capture failed: " + ((proc.stderr or "") + (proc.stdout or "")).strip())
    run_oracle(spec["model"], rom, frames, oracle_rgb, None, oracle_audio)
    gb_samples = pcm_samples(gb_audio.read_bytes())
    oracle_samples = pcm_samples(oracle_audio.read_bytes())
    if audio_silent(gb_samples) and not audio_silent(oracle_samples):
        raise SystemExit("audio capture is silent while the oracle capture is not")
    if abs(len(gb_samples) - len(oracle_samples)) > length_slack:
        raise SystemExit(
            f"audio capture length differs by {abs(len(gb_samples) - len(oracle_samples))} samples"
        )
    if skip < 0 or skip >= len(oracle_samples):
        raise SystemExit("oracle audio skip is outside the capture")
    oracle_aligned = oracle_samples[skip:]
    count = min(len(gb_samples), len(oracle_aligned))
    if count == 0:
        raise SystemExit("audio comparison has no overlapping samples")
    max_abs = 0
    square = 0.0
    for i in range(count):
        delta = abs(gb_samples[i] - oracle_aligned[i])
        if delta > max_abs:
            max_abs = delta
        square += float(delta * delta)
    rms = math.sqrt(square / count)
    ok = rms <= rms_max and max_abs <= max_abs_limit
    result = {
        "id": spec["id"],
        "frames": frames,
        "samples": count,
        "oracle_skip_samples": skip,
        "rms": rms,
        "rms_max": rms_max,
        "max_abs": max_abs,
        "max_abs_limit": max_abs_limit,
        "gb_silent": audio_silent(gb_samples),
        "oracle_silent": audio_silent(oracle_samples),
        "ok": ok,
    }
    print(
        f"audio {spec['id']}: rms {rms:.3f} / {rms_max:.3f}, "
        f"max_abs {max_abs} / {max_abs_limit}, samples {count}",
        flush=True,
    )
    if not ok:
        raise SystemExit("audio capture exceeded the manifest tolerance")
    return result


def gb_phase5(manifest: dict) -> dict:
    validate_manifest(manifest)
    tmp = Path(tempfile.mkdtemp(prefix="phase5-conform-"))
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
    phase3 = [rec for rec in cases if phase3_required(rec)]
    phase3_pass = sum(1 for rec in phase3 if rec["status"] == "pass")
    exceptions = [rec["id"] for rec in cases if rec["oracle_exception"]]
    exception_results = [
        {"id": rec["id"], "status": rec["status"], "detail": rec["detail"]}
        for rec in cases
        if rec["oracle_exception"]
    ]
    phase4 = [rec for rec in cases if phase4_required(rec)]
    phase4_pass = sum(1 for rec in phase4 if rec["status"] == "pass")
    audio = compare_audio(manifest, tmp)
    scoreboard = {
        "phase": 5,
        "engine": "gb",
        "cases": len(cases),
        "passing": passing,
        "failing": len(cases) - passing,
        "phase2_required": len(phase2),
        "phase2_passing": phase2_pass,
        "phase3_required": len(phase3),
        "phase3_passing": phase3_pass,
        "phase4_required": len(phase4),
        "phase4_passing": phase4_pass,
        "phase5_required": len(required),
        "phase5_passing": required_pass,
        "phase5_failing": required_fail,
        "oracle_exceptions": exceptions,
        "oracle_exception_results": exception_results,
        "audio": audio,
        "results": cases,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS / "phase-5.json"
    md_path = REPORTS / "phase-5.md"
    json_path.write_text(json.dumps(scoreboard, indent=2) + "\n")
    exception_bits = []
    for rec in exception_results:
        exception_bits.append(f"{rec['id']} ({rec['status']}: {rec['detail']})")
    lines = [
        "# Phase 5 scoreboard",
        "",
        "Phase 5 implements the four audio channels, the frame sequencer,",
        "stereo mixing, and sample capture. Blargg `dmg_sound`, `cgb_sound`,",
        "and their single-test ROMs pass only when the framebuffer matches the",
        "oracle at the checkpoint. SameSuite APU cases use the same framebuffer",
        "gate, except `channel_4_freq_change` and `channel_1_sweep_restart_2`,",
        "which are known oracle exceptions and are reported without being",
        "treated as passes. A headless `dmg_sound` audio capture is compared",
        "with the oracle after skipping the oracle boot ROM samples, using the",
        "RMS and peak tolerances recorded in the manifest. The audio gate fails",
        "if gb.blood is silent while the oracle is not. Earlier CPU, cartridge,",
        "PPU, and CGB gates remain required. Desktop and MCP still fail loudly.",
        "CGB mode targets revision E, matching the SameBoy oracle.",
        "`boot_div-cgb0` stays excluded.",
        "",
        f"- Cases: {scoreboard['cases']}",
        f"- Passing: {scoreboard['passing']}",
        f"- Failing: {scoreboard['failing']}",
        f"- Phase 2 required: {scoreboard['phase2_passing']}/{scoreboard['phase2_required']}",
        f"- Phase 3 required: {scoreboard['phase3_passing']}/{scoreboard['phase3_required']}",
        f"- Phase 4 required: {scoreboard['phase4_passing']}/{scoreboard['phase4_required']}",
        f"- Phase 5 required: {scoreboard['phase5_passing']}/{scoreboard['phase5_required']}",
        f"- Known oracle exceptions (reported separately): {', '.join(exception_bits)}",
        f"- Audio: rms {audio['rms']:.3f} / {audio['rms_max']:.3f}, max_abs {audio['max_abs']} / {audio['max_abs_limit']}",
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
        f"Phase 5 required passing: {required_pass}/{len(required)}; "
        f"Phase 4 required passing: {phase4_pass}/{len(phase4)}; "
        f"Phase 3 required passing: {phase3_pass}/{len(phase3)}; "
        f"Phase 2 required passing: {phase2_pass}/{len(phase2)}; "
        f"all passing: {passing}/{len(cases)}",
        flush=True,
    )
    if required_fail:
        raise SystemExit("Phase 5 required cases failed: " + ", ".join(required_fail))
    if phase4_pass != len(phase4):
        failed = [rec["id"] for rec in phase4 if rec["status"] != "pass"]
        raise SystemExit("Phase 4 required cases failed: " + ", ".join(failed))
    if phase3_pass != len(phase3):
        failed = [rec["id"] for rec in phase3 if rec["status"] != "pass"]
        raise SystemExit("Phase 3 required cases failed: " + ", ".join(failed))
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
    gb_phase5(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
