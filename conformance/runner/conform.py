#!/usr/bin/env python3
"""Conformance runner and Phase 8 scoreboard writer."""

from __future__ import annotations

import argparse
import atexit
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from fetch import (
    ROOT,
    fetch_all,
    load_manifest,
    require_protocol,
    validate_manifest,
    verify_acid2,
)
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
_TMP_DIRS: list[Path] = []


def make_tmp(prefix: str) -> Path:
    path = Path(tempfile.mkdtemp(prefix=prefix))
    _TMP_DIRS.append(path)
    return path


def _cleanup_tmp() -> None:
    for path in _TMP_DIRS:
        shutil.rmtree(path, ignore_errors=True)


atexit.register(_cleanup_tmp)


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
    subprocess.check_call(cmd, timeout=120)


PHASE2_TIERS = frozenset({"cpu", "cartridge"})
# Extra timing coverage listed in DEV_PLAN; reported but not part of the Phase 2 gate.
PHASE2_OPTIONAL = frozenset({"blargg/oam_bug", "blargg/interrupt_time"})
PHASE3_TIERS = frozenset({"cpu", "cartridge", "dmg-ppu"})
PHASE4_SAMESUITE = (
    "samesuite/dma/",
    "samesuite/interrupt/",
    "samesuite/ppu/",
)
FIBONACCI = (3, 5, 8, 13, 21, 34)
# Revision-specific boot cases whose Mooneye Fibonacci protocol gb passes from its
# DMG-ABC / CGB-ABCDE post-boot state, while the oracle's DMG-B / CGB-E boot-ROM
# timing reports the 0x42 failure signature at the same checkpoint.
ORACLE_FIBONACCI_EXCEPTIONS = frozenset(
    {
        "mooneye/acceptance/boot_div-dmgABCmgb",
        "mooneye/acceptance/boot_hwio-dmgABCmgb",
        "mooneye/acceptance/serial/boot_sclk_align-dmgABCmgb",
        "mooneye/misc/boot_div-cgbABCDE",
    }
)


def isolated_rom(src: Path, tmp: Path, stem: str) -> Path:
    dest = tmp / f"{stem}{src.suffix}"
    dest.write_bytes(src.read_bytes())
    return dest


def run_gb_headless(
    case: dict, dump_fb: Path | None, dump_json: Path | None, tmp: Path
) -> subprocess.CompletedProcess[str]:
    rom = isolated_rom(ROOT / case["path"], tmp, safe_name(case["id"]))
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
    cmd.append(str(rom))
    return subprocess.run(cmd, text=True, capture_output=True, check=False, timeout=180)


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


def phase6_required(case: dict) -> bool:
    return phase5_required(case)


def phase7_required(case: dict) -> bool:
    return phase6_required(case)


def phase8_required(case: dict) -> bool:
    return phase7_required(case)


def acid2_oracle_gate(manifest: dict) -> list[dict]:
    results = []
    tmp = make_tmp("acid2-oracle-")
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
    tmp = make_tmp("oracle-self-")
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
        if same and protocol == "fibonacci" and case["id"] not in ORACLE_FIBONACCI_EXCEPTIONS:
            oracle_regs = json.loads(a_json.read_text())
            regs = tuple(int(oracle_regs.get(name, -1)) for name in ("b", "c", "d", "e", "h", "l"))
            if regs != FIBONACCI:
                same = False
        if same:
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
    proc = run_gb_headless(case, dump_fb, dump_json, tmp)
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
        "required": phase8_required(case),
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
    rom = isolated_rom(ROOT / spec["path"], tmp, "audio-rom")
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
    run_oracle(spec["model"], ROOT / spec["path"], frames, oracle_rgb, None, oracle_audio)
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


def run_gb(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(GB), "--headless", *args], text=True, capture_output=True, check=False, timeout=180)


def write_button_marker_rom(path: Path) -> None:
    """A ROM whose background palette turns black once A has been pressed."""
    rom = bytearray(32 * 1024)
    title = b"BTNMARK"
    rom[0x134 : 0x134 + len(title)] = title
    rom[0x147] = 0x00
    rom[0x148] = 0x00
    rom[0x149] = 0x00
    code: list[int] = []
    labels: dict[str, int] = {}
    fixups: list[tuple[int, str]] = []

    def emit(*bs: int) -> None:
        code.extend(bs)

    def label(name: str) -> None:
        labels[name] = 0x100 + len(code)

    def jr(op: int, name: str) -> None:
        emit(op)
        idx = len(code)
        emit(0)
        fixups.append((idx, name))

    label("loop")
    emit(0x3E, 0x10, 0xE0, 0x00)  # ld a,0x10; ldh (P1),a: select action buttons
    emit(0xF0, 0x00)  # ldh a,(P1)
    emit(0xE6, 0x01)  # and 1
    jr(0x20, "skip")  # jr nz, skip (bit0 high = A not pressed)
    emit(0x3E, 0x01, 0xEA, 0x00, 0xC0)  # ld a,1; ld (C000),a
    label("skip")
    emit(0xFA, 0x00, 0xC0)  # ld a,(C000)
    emit(0xE6, 0x01)  # and 1
    jr(0x28, "zero")
    emit(0x3E, 0x1B)  # ld a,0x1B
    jr(0x18, "write")
    label("zero")
    emit(0x3E, 0xE4)  # ld a,0xE4
    label("write")
    emit(0xE0, 0x47)  # ldh (BGP),a
    jr(0x18, "loop")
    for idx, name in fixups:
        next_pc = 0x100 + idx + 1
        offset = labels[name] - next_pc
        if not -128 <= offset <= 127:
            raise SystemExit("button marker ROM branch out of range")
        code[idx] = offset & 0xFF
    rom[0x100 : 0x100 + len(code)] = bytes(code)
    path.write_bytes(rom)


def save_and_rewind_roundtrip(tmp: Path) -> dict:
    src = ROOT / "conformance" / "roms" / "acid2" / "dmg-acid2.gb"
    rom = isolated_rom(src, tmp, "phase6-roundtrip")
    state = tmp / "phase6.bgb"
    live_fb = tmp / "phase6-live.rgb"
    live_audio = tmp / "phase6-live.raw"
    loaded_fb = tmp / "phase6-loaded.rgb"
    loaded_audio = tmp / "phase6-loaded.raw"
    rewind_fb = tmp / "phase6-rewind.rgb"
    earlier_fb = tmp / "phase6-earlier.rgb"
    save_audio = tmp / "phase6-save.raw"

    saved = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "8",
            "--dump-audio",
            str(save_audio),
            "--save-state",
            str(state),
            str(rom),
        ]
    )
    if saved.returncode != 0:
        raise SystemExit("phase 6 save-state run failed: " + ((saved.stderr or "") + (saved.stdout or "")).strip())
    if not state.is_file() or state.stat().st_size < 13:
        raise SystemExit("phase 6 save state was not written")
    magic = state.read_bytes()[:4]
    version = int.from_bytes(state.read_bytes()[4:8], "little")
    if magic != b"BGB1" or version != 3:
        raise SystemExit("phase 6 save state is not a versioned .bgb container")

    live = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "12",
            "--dump-fb",
            str(live_fb),
            "--dump-audio",
            str(live_audio),
            str(rom),
        ]
    )
    if live.returncode != 0:
        raise SystemExit("phase 6 uninterrupted run failed: " + ((live.stderr or "") + (live.stdout or "")).strip())

    loaded = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "4",
            "--load-state",
            str(state),
            "--dump-fb",
            str(loaded_fb),
            "--dump-audio",
            str(loaded_audio),
            str(rom),
        ]
    )
    if loaded.returncode != 0:
        raise SystemExit("phase 6 load-state run failed: " + ((loaded.stderr or "") + (loaded.stdout or "")).strip())
    if live_fb.read_bytes() != loaded_fb.read_bytes():
        raise SystemExit("phase 6 load-state frames did not match the uninterrupted run")
    if live_audio.read_bytes() != loaded_audio.read_bytes():
        raise SystemExit("phase 6 load-state audio did not match the uninterrupted run")

    unknown = tmp / "phase6-unknown.bgb"
    blob = bytearray(state.read_bytes())
    blob[4] = 99
    unknown.write_bytes(blob)
    rejected = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "1",
            "--load-state",
            str(unknown),
            str(rom),
        ]
    )
    reject_text = ((rejected.stderr or "") + (rejected.stdout or "")).strip()
    if rejected.returncode == 0 or "unsupported save state version" not in reject_text:
        raise SystemExit("phase 6 unknown save-state version was not rejected: " + reject_text)

    rewound = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "12",
            "--rewind",
            "3",
            "--dump-fb",
            str(rewind_fb),
            str(rom),
        ]
    )
    earlier = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "9",
            "--dump-fb",
            str(earlier_fb),
            str(rom),
        ]
    )
    if rewound.returncode != 0 or earlier.returncode != 0:
        raise SystemExit("phase 6 rewind run failed")
    if rewind_fb.read_bytes() != earlier_fb.read_bytes():
        raise SystemExit("phase 6 rewind did not restore the earlier frame")

    marker = tmp / "phase6-marker.gb"
    write_button_marker_rom(marker)
    save_script = tmp / "phase6-save-input.txt"
    save_script.write_text("0 16\n")
    live_script = tmp / "phase6-live-input.txt"
    live_script.write_text("0 16\n8 0\n")
    release_script = tmp / "phase6-release-input.txt"
    release_script.write_text("0 0\n")
    marker_state = tmp / "phase6-marker.bgb"
    marker_save = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "8",
            "--input",
            str(save_script),
            "--save-state",
            str(marker_state),
            str(marker),
        ]
    )
    if marker_save.returncode != 0:
        raise SystemExit(
            "phase 6 marker save failed: "
            + ((marker_save.stderr or "") + (marker_save.stdout or "")).strip()
        )
    marker_live_fb = tmp / "phase6-marker-live.rgb"
    marker_loaded_fb = tmp / "phase6-marker-loaded.rgb"
    marker_fresh_fb = tmp / "phase6-marker-fresh.rgb"
    marker_live = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "12",
            "--input",
            str(live_script),
            "--dump-fb",
            str(marker_live_fb),
            str(marker),
        ]
    )
    marker_loaded = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "4",
            "--input",
            str(release_script),
            "--load-state",
            str(marker_state),
            "--dump-fb",
            str(marker_loaded_fb),
            str(marker),
        ]
    )
    marker_fresh = run_gb(
        [
            "--model",
            "dmg",
            "--frames",
            "12",
            "--input",
            str(release_script),
            "--dump-fb",
            str(marker_fresh_fb),
            str(marker),
        ]
    )
    if marker_live.returncode != 0 or marker_loaded.returncode != 0 or marker_fresh.returncode != 0:
        raise SystemExit("phase 6 observable load-state run failed")
    if marker_live_fb.read_bytes() != marker_loaded_fb.read_bytes():
        raise SystemExit("phase 6 loaded state did not reproduce the live button history")
    if marker_fresh_fb.read_bytes() == marker_live_fb.read_bytes():
        raise SystemExit("phase 6 load-state check is not observable without the state")

    result = {
        "save_state_roundtrip": True,
        "state_observable": True,
        "audio_roundtrip": True,
        "unknown_version_rejected": True,
        "rewind_restored_earlier_frame": True,
        "save_frames": 8,
        "continue_frames": 12,
        "rewind_back": 3,
    }
    print(
        "phase 6 round-trip: save/load frames and audio match; "
        "unknown version rejected; rewind restored frame 9",
        flush=True,
    )
    return result


def desktop_env() -> dict[str, str]:
    env = os.environ.copy()
    sdl_lib = Path("/usr/local/lib")
    env["LD_LIBRARY_PATH"] = str(sdl_lib) + (
        ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else ""
    )
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
        env.setdefault("SDL_VIDEODRIVER", "dummy")
    runtime = Path("/tmp/runtime-gb-blood")
    runtime.mkdir(parents=True, exist_ok=True)
    env.setdefault("XDG_RUNTIME_DIR", str(runtime))
    env.setdefault("DISPLAY", ":1")
    return env


def run_desktop(args: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(GB), *args],
        text=True,
        capture_output=True,
        check=False,
        env=desktop_env(),
        timeout=timeout,
    )


def load_probe(path: Path) -> dict:
    return json.loads(path.read_text())


def recover_frame(present: bytes, probe: dict) -> bytes:
    width = int(probe.get("present_w") or probe["window_w"])
    height = int(probe.get("present_h") or probe["window_h"])
    if len(present) != width * height * 3:
        raise SystemExit(
            f"phase 7 present dump size {len(present)} does not match {width}x{height}"
        )
    dest_x = 0
    dest_y = 0
    dest_w = width
    dest_h = height
    if width == int(probe["window_w"]) and height == int(probe["window_h"]):
        dest_x = int(probe["dest_x"])
        dest_y = int(probe["dest_y"])
        dest_w = int(probe["dest_w"])
        dest_h = int(probe["dest_h"])
    if dest_w == 160 and dest_h == 144 and dest_x == 0 and dest_y == 0 and width == 160:
        return present
    out = bytearray(160 * 144 * 3)
    for y in range(144):
        src_y = dest_y + (y * dest_h) // 144
        for x in range(160):
            src_x = dest_x + (x * dest_w) // 160
            src = (src_y * width + src_x) * 3
            dst = (y * 160 + x) * 3
            out[dst : dst + 3] = present[src : src + 3]
    return bytes(out)


def undistorted(probe: dict) -> bool:
    dest_w = int(probe["dest_w"])
    dest_h = int(probe["dest_h"])
    if dest_w <= 0 or dest_h <= 0:
        return False
    return abs((dest_w / dest_h) - (160 / 144)) < 0.02


def desktop_frontend_gate(tmp: Path) -> dict:
    rom = isolated_rom(ROOT / "conformance" / "roms" / "acid2" / "dmg-acid2.gb", tmp, "phase7-acid2")
    zip_path = tmp / "phase7-acid2.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.write(rom, "dmg-acid2.gb")

    opened = subprocess.Popen(
        [str(GB), str(rom)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=desktop_env(),
    )
    time.sleep(1.0)
    if opened.poll() is not None:
        err = (opened.stderr.read() if opened.stderr else "") + (
            opened.stdout.read() if opened.stdout else ""
        )
        raise SystemExit("gb <rom> did not keep the SDL3 window open: " + err.strip())
    opened.terminate()
    try:
        opened.wait(timeout=5)
    except subprocess.TimeoutExpired:
        opened.kill()
        opened.wait(timeout=5)

    headless_fb = tmp / "phase7-headless.rgb"
    desktop_fb = tmp / "phase7-desktop.rgb"
    headless = run_gb(["--model", "dmg", "--frames", "60", "--dump-fb", str(headless_fb), str(rom)])
    if headless.returncode != 0:
        raise SystemExit("phase 7 headless acid2 run failed")
    probe_int = tmp / "phase7-integer.json"
    present_path = tmp / "phase7-present.rgb"
    integer = run_desktop(
        [
            "--model",
            "dmg",
            "--frames",
            "60",
            "--scale",
            "integer",
            "--resize",
            "500x400",
            "--dump-fb",
            str(desktop_fb),
            "--dump-present",
            str(present_path),
            "--probe",
            str(probe_int),
            str(rom),
        ]
    )
    if integer.returncode != 0:
        raise SystemExit(
            "phase 7 integer desktop run failed: "
            + ((integer.stderr or "") + (integer.stdout or "")).strip()
        )
    if desktop_fb.read_bytes() != headless_fb.read_bytes():
        raise SystemExit("phase 7 desktop framebuffer did not match the headless frame")
    integer_probe = load_probe(probe_int)
    recovered = recover_frame(present_path.read_bytes(), integer_probe)
    if recovered != headless_fb.read_bytes():
        raise SystemExit("phase 7 SDL3 present output did not match the headless frame")
    if integer_probe.get("sdl") != 3004022:
        raise SystemExit(f"phase 7 SDL version is {integer_probe.get('sdl')}, expected 3004022")
    if not undistorted(integer_probe):
        raise SystemExit("phase 7 integer scaling distorted the 160x144 image")
    if int(integer_probe["dest_w"]) % 160 != 0 or int(integer_probe["dest_h"]) % 144 != 0:
        raise SystemExit("phase 7 integer scaling did not use an integer multiple")
    if int(integer_probe["window_w"]) != 500 or int(integer_probe["window_h"]) != 400:
        raise SystemExit("phase 7 resize was not applied")

    probe_aspect = tmp / "phase7-aspect.json"
    aspect = run_desktop(
        [
            "--model",
            "dmg",
            "--frames",
            "8",
            "--scale",
            "aspect",
            "--resize",
            "500x400",
            "--probe",
            str(probe_aspect),
            str(rom),
        ]
    )
    if aspect.returncode != 0:
        raise SystemExit("phase 7 aspect desktop run failed")
    aspect_probe = load_probe(probe_aspect)
    if not undistorted(aspect_probe):
        raise SystemExit("phase 7 aspect scaling distorted the 160x144 image")
    if int(aspect_probe["scale_mode"]) != 1:
        raise SystemExit("phase 7 aspect scale mode was not applied after resize")

    probe_fs = tmp / "phase7-fs.json"
    fullscreen = run_desktop(
        ["--model", "dmg", "--frames", "4", "--fullscreen", "--probe", str(probe_fs), str(rom)]
    )
    if fullscreen.returncode != 0:
        raise SystemExit("phase 7 fullscreen run failed")
    fs_probe = load_probe(probe_fs)
    if int(fs_probe["fullscreen"]) != 1:
        raise SystemExit("phase 7 fullscreen was not entered")
    if not undistorted(fs_probe):
        raise SystemExit("phase 7 fullscreen scaling distorted the image")

    probe_fs_back = tmp / "phase7-fs-back.json"
    fullscreen_back = run_desktop(
        [
            "--model",
            "dmg",
            "--frames",
            "4",
            "--fullscreen",
            "--leave-fullscreen",
            "--probe",
            str(probe_fs_back),
            str(rom),
        ]
    )
    if fullscreen_back.returncode != 0:
        raise SystemExit("phase 7 fullscreen return run failed")
    fs_back_probe = load_probe(probe_fs_back)
    if int(fs_back_probe["fullscreen"]) != 0:
        raise SystemExit("phase 7 window did not leave fullscreen")
    if not undistorted(fs_back_probe):
        raise SystemExit("phase 7 windowed scaling distorted the image after fullscreen")

    starter = isolated_rom(
        ROOT / "conformance" / "roms" / "acid2" / "cgb-acid2.gbc", tmp, "phase7-starter"
    )
    starter_fb = tmp / "phase7-starter.rgb"
    starter_run = run_gb(
        ["--model", "cgb", "--frames", "60", "--dump-fb", str(starter_fb), str(starter)]
    )
    if starter_run.returncode != 0:
        raise SystemExit("phase 7 starter cgb-acid2 run failed")
    if starter_fb.read_bytes() == headless_fb.read_bytes():
        raise SystemExit("phase 7 starter frame matched dmg-acid2; drop/dialog check is not distinct")

    drop_fb = tmp / "phase7-drop.rgb"
    drop = run_desktop(
        [
            "--frames",
            "60",
            "--drop",
            str(zip_path),
            "--dump-fb",
            str(drop_fb),
            str(starter),
        ]
    )
    if drop.returncode != 0:
        raise SystemExit("phase 7 drag-and-drop zip load failed")
    if drop_fb.read_bytes() != headless_fb.read_bytes():
        raise SystemExit("phase 7 dropped zip did not produce the acid2 frame")

    dialog_fb = tmp / "phase7-dialog.rgb"
    dialog = run_desktop(
        [
            "--frames",
            "60",
            "--dialog-file",
            str(zip_path),
            "--dump-fb",
            str(dialog_fb),
            str(starter),
        ]
    )
    if dialog.returncode != 0:
        raise SystemExit(
            "phase 7 Open dialog zip load failed: "
            + ((dialog.stderr or "") + (dialog.stdout or "")).strip()
        )
    if dialog_fb.read_bytes() != headless_fb.read_bytes():
        raise SystemExit("phase 7 Open dialog zip did not produce the acid2 frame")

    probe_key = tmp / "phase7-key.json"
    keyed = run_desktop(
        ["--model", "dmg", "--frames", "4", "--press-key", "29", "--probe", str(probe_key), str(rom)]
    )
    if keyed.returncode != 0:
        raise SystemExit("phase 7 keyboard run failed")
    key_probe = load_probe(probe_key)
    if int(key_probe["buttons"]) & 0x10 == 0:
        raise SystemExit("phase 7 keyboard A did not reach the joypad")

    controls = tmp / "controls.json"
    controls.write_text('{"keyboard":{"a":"Q"},"gamepad":{"a":"west"}}\n')
    probe_remap = tmp / "phase7-remap.json"
    remapped = run_desktop(
        [
            "--model",
            "dmg",
            "--frames",
            "4",
            "--controls",
            str(controls),
            "--press-key",
            "20",
            "--probe",
            str(probe_remap),
            str(rom),
        ]
    )
    if remapped.returncode != 0:
        raise SystemExit("phase 7 controls.json remap run failed")
    remap_probe = load_probe(probe_remap)
    if int(remap_probe["buttons"]) != 0x10:
        raise SystemExit("phase 7 controls.json did not remap keyboard A")
    probe_old = tmp / "phase7-old-key.json"
    old_key = run_desktop(
        [
            "--model",
            "dmg",
            "--frames",
            "4",
            "--controls",
            str(controls),
            "--press-key",
            "29",
            "--probe",
            str(probe_old),
            str(rom),
        ]
    )
    if old_key.returncode != 0:
        raise SystemExit("phase 7 remapped default-key run failed")
    if int(load_probe(probe_old)["buttons"]) & 0x10:
        raise SystemExit("phase 7 default keyboard A still fired after remap")

    probe_pad = tmp / "phase7-pad.json"
    padded = run_desktop(
        [
            "--model",
            "dmg",
            "--frames",
            "4",
            "--pad-button",
            "0",
            "--probe",
            str(probe_pad),
            str(rom),
        ]
    )
    if padded.returncode != 0:
        raise SystemExit("phase 7 gamepad run failed")
    pad_probe = load_probe(probe_pad)
    if int(pad_probe["buttons"]) & 0x10 == 0:
        raise SystemExit("phase 7 gamepad A did not reach the joypad")

    probe_pad_remap = tmp / "phase7-pad-remap.json"
    pad_remap = run_desktop(
        [
            "--model",
            "dmg",
            "--frames",
            "4",
            "--controls",
            str(controls),
            "--pad-button",
            "2",
            "--probe",
            str(probe_pad_remap),
            str(rom),
        ]
    )
    if pad_remap.returncode != 0:
        raise SystemExit("phase 7 gamepad remap run failed")
    pad_remap_probe = load_probe(probe_pad_remap)
    if int(pad_remap_probe["buttons"]) != 0x10:
        raise SystemExit("phase 7 controls.json did not remap gamepad A")

    probe_stall = tmp / "phase7-stall.json"
    stalled = run_desktop(
        [
            "--model",
            "dmg",
            "--frames",
            "90",
            "--stall-audio",
            "--probe",
            str(probe_stall),
            str(rom),
        ]
    )
    if stalled.returncode != 0:
        raise SystemExit("phase 7 stalled audio run failed")
    stall_probe = load_probe(probe_stall)
    if int(stall_probe["audio_queued"]) <= 0:
        raise SystemExit("phase 7 stalled audio queued no data")
    if int(stall_probe["audio_queued"]) > int(stall_probe["audio_bound"]):
        raise SystemExit("phase 7 audio queue grew past its bound")
    if int(stall_probe["audio_live"]) > int(stall_probe["audio_live_bound"]):
        raise SystemExit("phase 7 live audio buffer grew past its bound")

    result = {
        "window_opened": True,
        "integer_undistorted": True,
        "aspect_undistorted": True,
        "resize_applied": True,
        "fullscreen": True,
        "fullscreen_back": True,
        "drop_zip": True,
        "open_dialog_zip": True,
        "keyboard": True,
        "gamepad": True,
        "controls_json": True,
        "audio_queue_bounded": True,
        "sdl_version": 3004022,
        "integer_dest": [integer_probe["dest_w"], integer_probe["dest_h"]],
        "aspect_dest": [aspect_probe["dest_w"], aspect_probe["dest_h"]],
        "stall_queued": stall_probe["audio_queued"],
        "stall_bound": stall_probe["audio_bound"],
    }
    print(
        "phase 7 desktop: window, fullscreen, integer/aspect scaling, drop, "
        "Open dialog, keyboard, gamepad, controls.json, bounded audio",
        flush=True,
    )
    return result


REQUIRED_MCP_TOOLS = (
    "load",
    "reset",
    "step",
    "input",
    "memory_read",
    "memory_write",
    "screenshot",
    "audio_capture",
    "save_state",
    "load_state",
    "rewind",
)


class McpClient:
    def __init__(self) -> None:
        self.proc = subprocess.Popen(
            [str(GB), "--mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.next_id = 1

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)

    def notify(self, method: str, params: dict | None = None) -> None:
        msg: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def rpc(self, method: str, params: dict | None = None) -> dict:
        msg: dict = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        self.next_id += 1
        if params is not None:
            msg["params"] = params
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read() if self.proc.stderr else ""
            raise SystemExit("MCP server closed stdout: " + err)
        reply = json.loads(line)
        if "error" in reply:
            raise SystemExit(f"MCP {method} failed: {reply['error']}")
        return reply["result"]

    def call(self, name: str, arguments: dict | None = None) -> dict:
        result = self.rpc("tools/call", {"name": name, "arguments": arguments or {}})
        if result.get("isError"):
            text = ""
            for item in result.get("content") or []:
                if item.get("type") == "text":
                    text += item.get("text") or ""
            raise SystemExit(f"MCP tool {name} failed: {text}")
        return result


def mcp_handshake(client: McpClient) -> list[str]:
    init = client.rpc(
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "gb-conform", "version": "0"},
        },
    )
    if init.get("protocolVersion") != "2025-11-25":
        raise SystemExit("MCP initialize did not return protocol version 2025-11-25")
    client.notify("notifications/initialized")
    listed = client.rpc("tools/list", {})
    names = [tool["name"] for tool in listed.get("tools") or []]
    missing = [name for name in REQUIRED_MCP_TOOLS if name not in names]
    if missing:
        raise SystemExit("MCP tools missing: " + ", ".join(missing))
    return names


def mcp_screenshot_rgb(client: McpClient, tmp: Path, stem: str) -> bytes:
    shot = client.call("screenshot")
    content = (shot.get("content") or [None])[0]
    if not content or content.get("type") != "image" or content.get("mimeType") != "image/png":
        raise SystemExit("MCP screenshot did not return a PNG image")
    png_path = tmp / f"{stem}.mcp.png"
    png_path.write_bytes(base64.b64decode(content["data"]))
    return read_png_rgb(str(png_path))


def mcp_acid2_gate(tmp: Path) -> dict:
    results = []
    cases = (
        ("dmg-acid2-dmg", "dmg", ROOT / "conformance" / "roms" / "acid2" / "dmg-acid2.gb", ROOT / "conformance" / "roms" / "acid2" / "reference-dmg.png"),
        ("dmg-acid2-cgb", "cgb", ROOT / "conformance" / "roms" / "acid2" / "dmg-acid2.gb", ROOT / "conformance" / "roms" / "acid2" / "reference-cgb.png"),
        ("cgb-acid2-cgb", "cgb", ROOT / "conformance" / "roms" / "acid2" / "cgb-acid2.gbc", ROOT / "conformance" / "roms" / "acid2" / "reference.png"),
    )
    for stem, model, src, ref in cases:
        rom = isolated_rom(src, tmp, "mcp-" + stem)
        client = McpClient()
        try:
            mcp_handshake(client)
            client.call("load", {"path": str(rom), "model": model})
            client.call("step", {"frames": 300})
            got = mcp_screenshot_rgb(client, tmp, stem)
        finally:
            client.close()
        diffs = differing_pixels(got, read_png_rgb(str(ref)))
        rec = {"id": stem, "model": model, "differing_pixels": diffs, "pixels": 23040, "ok": diffs == 0}
        results.append(rec)
        print(f"mcp acid2 {stem}: {diffs} differing pixels out of 23040", flush=True)
        if diffs != 0:
            raise SystemExit(f"MCP acid2 mismatch for {stem}: {diffs} pixels")
    return {"cases": results}


def mcp_read_u8(client: McpClient, address: int) -> int:
    mem = client.call("memory_read", {"address": address, "length": 1})
    payload = json.loads(mem["content"][0]["text"])
    if payload.get("hex") in (None, ""):
        raise SystemExit("MCP memory_read returned no bytes")
    return int(payload["hex"], 16)


def mcp_control_gate(tmp: Path) -> dict:
    src = ROOT / "conformance" / "roms" / "acid2" / "dmg-acid2.gb"
    rom = isolated_rom(src, tmp, "mcp-control")
    state = tmp / "mcp-state.bgb"
    client = McpClient()
    try:
        names = mcp_handshake(client)
        client.call("load", {"path": str(rom), "model": "dmg"})
        invalid_step = client.rpc(
            "tools/call",
            {
                "name": "step",
                "arguments": {"frames": 5, "instructions": 20_000_000},
            },
        )
        if not invalid_step.get("isError"):
            raise SystemExit("MCP step accepted an oversized instruction count")
        after_invalid = client.call("step", {"instructions": 1})
        after_invalid_payload = json.loads(after_invalid["content"][0]["text"])
        if int(after_invalid_payload.get("frames", -1)) != 0:
            raise SystemExit("MCP invalid step advanced time before rejecting the request")
        initial = mcp_screenshot_rgb(client, tmp, "mcp-initial")
        if mcp_read_u8(client, 0xFF00) & 0x01 == 0:
            raise SystemExit("MCP P1 reported A pressed before any input")
        client.call("input", {"buttons": 16})
        if mcp_read_u8(client, 0xFF00) & 0x01 != 0:
            raise SystemExit("MCP input did not pull P1 A bit low")
        client.call("input", {"buttons": 0})
        if mcp_read_u8(client, 0xFF00) & 0x01 == 0:
            raise SystemExit("MCP input release did not restore P1 A bit")
        client.call("memory_write", {"address": 0xC000, "value": 0x5A})
        if mcp_read_u8(client, 0xC000) != 0x5A:
            raise SystemExit("MCP memory_write did not round-trip")
        stepped = client.call("step", {"instructions": 8})
        step_payload = json.loads(stepped["content"][0]["text"])
        if int(step_payload.get("cycles", 0)) <= 0:
            raise SystemExit("MCP step instructions did not advance cycles")
        client.call("step", {"frames": 4})
        rewound = client.call("rewind", {"frames": 2})
        rewound_payload = json.loads(rewound["content"][0]["text"])
        if int(rewound_payload.get("frames", -1)) != 2 or int(rewound_payload.get("rewound", -1)) != 2:
            raise SystemExit(f"MCP rewind did not move to frame 2: {rewound_payload}")
        invalid_rewind = client.rpc(
            "tools/call",
            {"name": "rewind", "arguments": {"frames": 1, "steps": 1}},
        )
        if not invalid_rewind.get("isError"):
            raise SystemExit("MCP rewind accepted both frames and steps")
        client.call("step", {"frames": 2})
        before = mcp_screenshot_rgb(client, tmp, "mcp-before-save")
        client.call("save_state", {"path": str(state)})
        client.call("memory_write", {"address": 0xC000, "value": 0x00})
        client.call("step", {"frames": 6})
        client.call("load_state", {"path": str(state)})
        if mcp_read_u8(client, 0xC000) != 0x5A:
            raise SystemExit("MCP load_state did not restore memory")
        after = mcp_screenshot_rgb(client, tmp, "mcp-after-load")
        if before != after:
            raise SystemExit("MCP save/load state did not restore the framebuffer")
        audio = client.call("audio_capture", {"frames": 8})
        audio_item = (audio.get("content") or [None])[0]
        if not audio_item or audio_item.get("type") != "audio":
            raise SystemExit("MCP audio_capture did not return audio")
        wav = base64.b64decode(audio_item["data"])
        if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE" or len(wav) < 44:
            raise SystemExit("MCP audio_capture did not return a WAV payload")
        fmt = struct.unpack("<HHIIHH", wav[20:36])
        if fmt[0] != 1 or fmt[1] != 2 or fmt[2] != 48000 or fmt[5] != 16:
            raise SystemExit(f"MCP audio_capture WAV format is wrong: {fmt}")
        data_len = struct.unpack("<I", wav[40:44])[0]
        if data_len == 0 or len(wav) != 44 + data_len:
            raise SystemExit("MCP audio_capture returned no PCM samples")
        if all(b == 0 for b in wav[44:]):
            raise SystemExit("MCP audio_capture returned silent PCM")
        client.call("reset")
        reset_shot = mcp_screenshot_rgb(client, tmp, "mcp-reset")
        if reset_shot != initial:
            raise SystemExit("MCP reset did not restore the initial machine state")
    finally:
        client.close()
    if not state.is_file() or state.read_bytes()[:4] != b"BGB1":
        raise SystemExit("MCP save_state did not write a versioned .bgb container")
    print("phase 8 MCP: load, reset, step, input, memory, screenshot, audio, save-state, rewind", flush=True)
    return {"tools": names, "memory_roundtrip": True, "state_roundtrip": True, "audio_wav": True, "rewind": True}


def rss_kb(pid: int) -> int:
    status = Path(f"/proc/{pid}/status")
    if status.is_file():
        for line in status.read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    result = subprocess.run(
        ["ps", "-o", "rss=", "-p", str(pid)],
        text=True,
        capture_output=True,
        check=False,
    )
    text = result.stdout.strip()
    if text:
        return int(text.splitlines()[0].strip())
    raise SystemExit("could not read resident memory")


def determinism_gate(tmp: Path) -> dict:
    src = ROOT / "conformance" / "roms" / "blargg" / "dmg_sound.gb"
    rom = isolated_rom(src, tmp, "phase8-determinism")
    script = tmp / "phase8-input.txt"
    script.write_text("0 0\n20 16\n40 0\n60 32\n80 0\n")
    runs = []
    for i in range(2):
        fb = tmp / f"phase8-det-{i}.rgb"
        audio = tmp / f"phase8-det-{i}.raw"
        proc = run_gb(
            [
                "--model",
                "dmg",
                "--frames",
                "90",
                "--input",
                str(script),
                "--dump-fb",
                str(fb),
                "--dump-audio",
                str(audio),
                str(rom),
            ]
        )
        if proc.returncode != 0:
            raise SystemExit("phase 8 determinism run failed: " + ((proc.stderr or "") + (proc.stdout or "")).strip())
        runs.append((fb.read_bytes(), audio.read_bytes()))
    if runs[0][0] != runs[1][0]:
        raise SystemExit("phase 8 determinism framebuffers differed")
    if runs[0][1] != runs[1][1]:
        raise SystemExit("phase 8 determinism audio captures differed")
    if not runs[0][1]:
        raise SystemExit("phase 8 determinism audio capture was empty")
    print("phase 8 determinism: identical framebuffers and audio across two headless runs", flush=True)
    return {"framebuffer_bytes": len(runs[0][0]), "audio_bytes": len(runs[0][1]), "identical": True}


AUDIO_CAPTURE_BOUND = 48000 * 4 * 120
LINUX_AUDIO_GROWTH_LIMIT_KB = 20480
DARWIN_AUDIO_GROWTH_LIMIT_KB = 32768


def audio_growth_limit_kb() -> int:
    # macOS's ps rss includes allocator/accounting pages that are not in the
    # physical footprint; Linux /proc VmRSS allows the tighter bound.
    if Path("/proc/self/status").is_file():
        return LINUX_AUDIO_GROWTH_LIMIT_KB
    return DARWIN_AUDIO_GROWTH_LIMIT_KB


def sample_headless_rss(args: list[str]) -> tuple[list[int], subprocess.CompletedProcess[str]]:
    proc = subprocess.Popen(
        [str(GB), "--headless", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    samples: list[int] = []
    while proc.poll() is None:
        try:
            samples.append(rss_kb(proc.pid))
        except (FileNotFoundError, ProcessLookupError, SystemExit):
            break
        time.sleep(0.02)
    stdout, stderr = proc.communicate()
    finished = subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)
    return samples, finished


def rss_growth(samples: list[int]) -> tuple[int, int, int]:
    if len(samples) < 4:
        raise SystemExit("phase 8 memory run produced too few RSS samples")
    warmup = samples[len(samples) // 4]
    later = samples[len(samples) // 4 :]
    peak = max(later)
    return warmup, peak, peak - warmup


def memory_stability_gate(tmp: Path) -> dict:
    src = ROOT / "conformance" / "roms" / "acid2" / "dmg-acid2.gb"
    rom = isolated_rom(src, tmp, "phase8-memory")
    probe = tmp / "phase8-memory.json"
    audio_probe = tmp / "phase8-memory-audio.json"
    audio_path = tmp / "phase8-memory.raw"
    idle_samples, idle_proc = sample_headless_rss(
        [
            "--model",
            "dmg",
            "--frames",
            "2400",
            "--probe",
            str(probe),
            str(rom),
        ]
    )
    if idle_proc.returncode != 0:
        raise SystemExit(
            "phase 8 memory run failed: " + ((idle_proc.stderr or "") + (idle_proc.stdout or "")).strip()
        )
    idle_warmup, idle_peak, idle_growth = rss_growth(idle_samples)
    if idle_growth > 8192:
        raise SystemExit(f"phase 8 resident memory grew by {idle_growth} KiB after warmup")
    info = json.loads(probe.read_text())
    if int(info["rewind_cap"]) != 120 or int(info["rewind_len"]) != int(info["rewind_cap"]):
        raise SystemExit(
            f"phase 8 rewind buffer did not fill its bound: {info['rewind_len']}/{info['rewind_cap']}"
        )
    if int(info["audio_live"]) > int(info["audio_live_bound"]):
        raise SystemExit("phase 8 audio queue exceeded its bound")

    audio_samples, audio_proc = sample_headless_rss(
        [
            "--model",
            "dmg",
            "--frames",
            "2400",
            "--dump-audio",
            str(audio_path),
            "--probe",
            str(audio_probe),
            str(rom),
        ]
    )
    if audio_proc.returncode != 0:
        raise SystemExit(
            "phase 8 audio memory run failed: "
            + ((audio_proc.stderr or "") + (audio_proc.stdout or "")).strip()
        )
    audio_warmup, audio_peak, audio_growth = rss_growth(audio_samples)
    growth_limit = audio_growth_limit_kb()
    if audio_growth > growth_limit:
        raise SystemExit(
            f"phase 8 audio-capture resident memory grew by {audio_growth} KiB after warmup "
            f"(limit {growth_limit} KiB)"
        )
    if not audio_path.is_file() or audio_path.stat().st_size == 0:
        raise SystemExit("phase 8 audio memory run wrote no capture")
    audio_info = json.loads(audio_probe.read_text())
    if int(audio_info["rewind_cap"]) != 120 or int(audio_info["rewind_len"]) != int(audio_info["rewind_cap"]):
        raise SystemExit(
            f"phase 8 audio rewind buffer did not fill its bound: "
            f"{audio_info['rewind_len']}/{audio_info['rewind_cap']}"
        )
    if int(audio_info["audio_len"]) <= 0:
        raise SystemExit("phase 8 audio memory run captured no PCM")
    if int(audio_info["audio_len"]) > AUDIO_CAPTURE_BOUND:
        raise SystemExit("phase 8 audio capture exceeded its bound")
    if int(audio_info["audio_live"]) > int(audio_info["audio_live_bound"]):
        raise SystemExit("phase 8 audio queue exceeded its bound")
    print(
        f"phase 8 memory: RSS warmup {idle_warmup} KiB, peak {idle_peak} KiB, growth {idle_growth} KiB; "
        f"rewind {info['rewind_len']}/{info['rewind_cap']}",
        flush=True,
    )
    print(
        f"phase 8 audio memory: RSS warmup {audio_warmup} KiB, peak {audio_peak} KiB, "
        f"growth {audio_growth} KiB; capture {audio_info['audio_len']} bytes; "
        f"rewind {audio_info['rewind_len']}/{audio_info['rewind_cap']}",
        flush=True,
    )
    return {
        "samples": len(idle_samples),
        "rss_warmup_kb": idle_warmup,
        "rss_peak_kb": idle_peak,
        "rss_growth_kb": idle_growth,
        "rewind_len": info["rewind_len"],
        "rewind_cap": info["rewind_cap"],
        "audio_live": info["audio_live"],
        "audio_live_bound": info["audio_live_bound"],
        "audio_samples": len(audio_samples),
        "audio_rss_warmup_kb": audio_warmup,
        "audio_rss_peak_kb": audio_peak,
        "audio_rss_growth_kb": audio_growth,
        "audio_len": audio_info["audio_len"],
        "audio_rewind_len": audio_info["rewind_len"],
        "audio_rewind_cap": audio_info["rewind_cap"],
    }


def gb_phase8(manifest: dict) -> dict:
    validate_manifest(manifest)
    tmp = make_tmp("phase8-conform-")
    workers = max(1, min(8, os.cpu_count() or 2))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        cases = list(pool.map(lambda case: evaluate_case(case, tmp), manifest["cases"]))
    for rec in cases:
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
    phase5 = [rec for rec in cases if phase5_required(rec)]
    phase5_pass = sum(1 for rec in phase5 if rec["status"] == "pass")
    audio = compare_audio(manifest, tmp)
    roundtrip = save_and_rewind_roundtrip(tmp)
    desktop = desktop_frontend_gate(tmp)
    mcp_acid2 = mcp_acid2_gate(tmp)
    mcp_control = mcp_control_gate(tmp)
    determinism = determinism_gate(tmp)
    memory = memory_stability_gate(tmp)
    phase6 = [rec for rec in cases if phase6_required(rec)]
    phase6_pass = sum(1 for rec in phase6 if rec["status"] == "pass")
    phase7 = [rec for rec in cases if phase7_required(rec)]
    phase7_pass = sum(1 for rec in phase7 if rec["status"] == "pass")
    scoreboard = {
        "phase": 8,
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
        "phase5_required": len(phase5),
        "phase5_passing": phase5_pass,
        "phase6_required": len(phase6),
        "phase6_passing": phase6_pass,
        "phase7_required": len(phase7),
        "phase7_passing": phase7_pass,
        "phase8_required": len(required),
        "phase8_passing": required_pass,
        "phase8_failing": required_fail,
        "oracle_exceptions": exceptions,
        "oracle_exception_results": exception_results,
        "audio": audio,
        "roundtrip": roundtrip,
        "desktop": desktop,
        "mcp_acid2": mcp_acid2,
        "mcp": mcp_control,
        "determinism": determinism,
        "memory": memory,
        "results": cases,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS / "phase-8.json"
    md_path = REPORTS / "phase-8.md"
    json_path.write_text(json.dumps(scoreboard, indent=2) + "\n")
    exception_bits = []
    for rec in exception_results:
        exception_bits.append(f"{rec['id']} ({rec['status']}: {rec['detail']})")
    lines = [
        "# Phase 8 scoreboard",
        "",
        "Phase 8 implements the MCP server for headless observation and control,",
        "then finishes determinism, memory stability, and release polish. An MCP",
        "client can load a ROM, reset, step frames or instructions, set buttons,",
        "read memory, capture a screenshot or audio, and save or load state.",
        "Earlier CPU, cartridge, PPU, CGB, APU, save, and SDL3 gates remain",
        "required. Known SameSuite oracle exceptions stay reported separately",
        "and are not treated as passes. CGB mode targets revision E, matching",
        "the SameBoy oracle. `boot_div-cgb0` stays excluded.",
        "",
        f"- Cases: {scoreboard['cases']}",
        f"- Passing: {scoreboard['passing']}",
        f"- Failing: {scoreboard['failing']}",
        f"- Phase 2 required: {scoreboard['phase2_passing']}/{scoreboard['phase2_required']}",
        f"- Phase 3 required: {scoreboard['phase3_passing']}/{scoreboard['phase3_required']}",
        f"- Phase 4 required: {scoreboard['phase4_passing']}/{scoreboard['phase4_required']}",
        f"- Phase 5 required: {scoreboard['phase5_passing']}/{scoreboard['phase5_required']}",
        f"- Phase 6 required: {scoreboard['phase6_passing']}/{scoreboard['phase6_required']}",
        f"- Phase 7 required: {scoreboard['phase7_passing']}/{scoreboard['phase7_required']}",
        f"- Phase 8 required: {scoreboard['phase8_passing']}/{scoreboard['phase8_required']}",
        f"- Known oracle exceptions (reported separately): {', '.join(exception_bits)}",
        f"- Audio: rms {audio['rms']:.3f} / {audio['rms_max']:.3f}, max_abs {audio['max_abs']} / {audio['max_abs_limit']}",
        "- Save/load round-trip: frames and audio match an uninterrupted run",
        "- Unknown `.bgb` version: rejected",
        "- Rewind: restored the earlier frame from the ring buffer",
        "- SDL3 desktop: window, fullscreen, both scaling modes, drop, Open dialog, keyboard, gamepad, controls.json, bounded audio",
        "- MCP: load, reset, step, input, memory read, screenshot, audio capture, save-state, rewind",
        "- MCP acid2: dmg-acid2 and cgb-acid2 match the reference images",
        "- Determinism: identical framebuffers and audio across repeated headless runs",
        f"- Memory: RSS growth {memory['rss_growth_kb']} KiB after warmup; rewind {memory['rewind_len']}/{memory['rewind_cap']}",
        f"- Audio memory: RSS growth {memory['audio_rss_growth_kb']} KiB after warmup; capture {memory['audio_len']} bytes; rewind {memory['audio_rewind_len']}/{memory['audio_rewind_cap']}",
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
        f"Phase 8 required passing: {required_pass}/{len(required)}; "
        f"Phase 7 required passing: {phase7_pass}/{len(phase7)}; "
        f"Phase 6 required passing: {phase6_pass}/{len(phase6)}; "
        f"Phase 5 required passing: {phase5_pass}/{len(phase5)}; "
        f"Phase 4 required passing: {phase4_pass}/{len(phase4)}; "
        f"Phase 3 required passing: {phase3_pass}/{len(phase3)}; "
        f"Phase 2 required passing: {phase2_pass}/{len(phase2)}; "
        f"all passing: {passing}/{len(cases)}",
        flush=True,
    )
    if required_fail:
        raise SystemExit("Phase 8 required cases failed: " + ", ".join(required_fail))
    if phase7_pass != len(phase7):
        failed = [rec["id"] for rec in phase7 if rec["status"] != "pass"]
        raise SystemExit("Phase 7 required cases failed: " + ", ".join(failed))
    if phase6_pass != len(phase6):
        failed = [rec["id"] for rec in phase6 if rec["status"] != "pass"]
        raise SystemExit("Phase 6 required cases failed: " + ", ".join(failed))
    if phase5_pass != len(phase5):
        failed = [rec["id"] for rec in phase5 if rec["status"] != "pass"]
        raise SystemExit("Phase 5 required cases failed: " + ", ".join(failed))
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

    manifest = load_manifest()
    validate_manifest(manifest)
    verify_acid2(manifest)
    if args.acid2_only:
        acid2_oracle_gate(manifest)
        return 0

    manifest = fetch_all()
    acid2_oracle_gate(manifest)
    if args.engine == "oracle":
        oracle_self_compare(manifest)
        return 0

    if not GB.is_file():
        raise SystemExit("gb binary is missing; run ./dev build first")
    version = subprocess.run([str(GB), "--version"], text=True, capture_output=True, check=False)
    if version.returncode != 0:
        raise SystemExit("gb --version failed")
    gb_phase8(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
