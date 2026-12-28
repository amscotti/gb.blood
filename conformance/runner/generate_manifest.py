#!/usr/bin/env python3
"""Generate conformance/manifest.toml from fetched and built suite files."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "conformance" / "cache"
ROMS = ROOT / "conformance" / "roms"
OUT = ROOT / "conformance" / "manifest.toml"

BLARGG_URL = "https://github.com/retrio/gb-test-roms/archive/c240dd7d700e5c0b00a7bbba52b53e4ee67b5f15.tar.gz"
BLARGG_SHA = "1e121842bc380cc69ec4d5946335c0e6656926af8a794ccc732d1b293f29e411"
MOONEYE_URL = "https://gekkio.fi/files/mooneye-test-suite/mts-20260714-0944-31510e1/mts-20260714-0944-31510e1.tar.gz"
MOONEYE_SHA = "5f0694e4e9e58441db23ff057a5ab681870d4cfaed91267e99885936db8e6f1d"
SAMESUITE_URL = "https://github.com/LIJI32/SameSuite/archive/f15645fb049a47ea235f6d2c9a033e72d8087901.tar.gz"
SAMESUITE_SHA = "3d0f3ca03ae38fa9ec5f8f4049009a5a37f51e6366761b7fec8d9cf85899de19"

MOONEYE_EXCLUDE = {
    "acceptance/boot_div2-S.gb",
    "acceptance/boot_div-dmg0.gb",
    "acceptance/boot_div-S.gb",
    "acceptance/boot_hwio-dmg0.gb",
    "acceptance/boot_hwio-S.gb",
    "acceptance/boot_regs-dmg0.gb",
    "acceptance/boot_regs-mgb.gb",
    "acceptance/boot_regs-sgb.gb",
    "acceptance/boot_regs-sgb2.gb",
}

# CGB cases target revision E, matching the SameBoy oracle.
# boot_div-cgb0 is excluded: Mooneye records pass only on CGB revision 0
# and fail on CGB ABCDE, matching the DMG revision 0 boot-test exclusion.
MOONEYE_CGB_MISC = {
    "misc/bits/unused_hwio-C.gb",
    "misc/boot_div-cgbABCDE.gb",
    "misc/boot_hwio-C.gb",
    "misc/boot_regs-cgb.gb",
    "misc/ppu/vblank_stat_intr-C.gb",
}

SAMESUITE_EXCLUDE_MARKERS = ("-cgb0B", "-cgb0BC", "-cgb0.", "-cgbB.", "-A.")
SAMESUITE_EXCEPTIONS = {
    "apu/channel_4/channel_4_freq_change.gb",
    "apu/channel_1/channel_1_sweep_restart_2.gb",
}
ACID2_PINS = {
    "dmg-acid2.gb": "464e14b7d42e7feea0b7ede42be7071dc88913f75b9ffa444299424b63d1dff1",
    "reference-dmg.png": "ca966d50895c7efef05838590d148c2cbfd7fba57dab986f25b35b4da71abb57",
    "reference-cgb.png": "cbf039fd613a6db3c3d830a6a1d887efbc892aea4578ffc569b61f66a9e07ced",
    "cgb-acid2.gbc": "197fb0bcec544f0400527fc707e0a94f55435974986e6986b424ace5de81720e",
    "reference.png": "9ea9c262c5383353e77d715d021a0f7c5ccbe438f88082cb225756e50c4fdf01",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pinned_acid2(name: str) -> str:
    actual = sha256_file(ROMS / "acid2" / name)
    if actual != ACID2_PINS[name]:
        raise SystemExit(f"acid2/{name} hash {actual} != pinned {ACID2_PINS[name]}")
    return actual


def download(url: str, dest: Path, pin: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.is_file() or sha256_file(dest) != pin:
        urllib.request.urlretrieve(url, dest)
    actual = sha256_file(dest)
    if actual != pin:
        raise SystemExit(f"{dest.name} hash {actual} != {pin}")


def extract(archive: Path, dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with tarfile.open(archive, "r:*") as tar:
        tar.extractall(dest, filter="data")
    kids = [p for p in dest.iterdir() if p.is_dir()]
    return kids[0] if len(kids) == 1 else dest


def toml_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def emit_case(lines: list[str], case: dict) -> None:
    lines.append("[[cases]]")
    for key in (
        "id",
        "suite",
        "path",
        "source_path",
        "sha256",
        "model",
        "tier",
        "protocol",
        "reference",
        "reference_sha256",
    ):
        if key in case and case[key] is not None:
            lines.append(f"{key} = {toml_str(case[key])}")
    lines.append(f"checkpoint = {case['checkpoint']}")
    if case.get("oracle_exception"):
        lines.append("oracle_exception = true")
    lines.append("")


def mooneye_tier(rel: str) -> str:
    if rel.startswith("emulator-only/"):
        return "cartridge"
    if "/ppu/" in rel or rel.startswith("acceptance/ppu/"):
        return "dmg-ppu"
    if rel.startswith("misc/"):
        return "cgb"
    return "cpu"


def samesuite_tier(rel: str) -> str:
    if rel.startswith("apu/"):
        return "apu"
    return "cgb"


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    blargg_archive = CACHE / "gb-test-roms-c240dd7d700e5c0b00a7bbba52b53e4ee67b5f15.tar.gz"
    mooneye_archive = CACHE / "mts-20260714-0944-31510e1.tar.gz"
    samesuite_archive = CACHE / "SameSuite-f15645fb049a47ea235f6d2c9a033e72d8087901.tar.gz"
    download(BLARGG_URL, blargg_archive, BLARGG_SHA)
    download(MOONEYE_URL, mooneye_archive, MOONEYE_SHA)
    download(SAMESUITE_URL, samesuite_archive, SAMESUITE_SHA)

    blargg_root = extract(blargg_archive, CACHE / "blargg-src")
    mooneye_root = extract(mooneye_archive, CACHE / "mooneye-src")
    samesuite_root = extract(samesuite_archive, CACHE / "samesuite-src")

    rgbds = subprocess.check_output([str(ROOT / "tools" / "install-rgbds.sh")], text=True).strip()
    env = os.environ.copy()
    env["PATH"] = rgbds + os.pathsep + env.get("PATH", "")
    subprocess.check_call(
        ["make", "-C", str(samesuite_root), "-j", str(os.cpu_count() or 2)],
        env=env,
        stdout=subprocess.DEVNULL,
    )

    cases: list[dict] = []

    acid2 = [
        {
            "id": "acid2/dmg-acid2-dmg",
            "suite": "acid2",
            "path": "conformance/roms/acid2/dmg-acid2.gb",
            "source_path": "dmg-acid2.gb",
            "sha256": pinned_acid2("dmg-acid2.gb"),
            "model": "dmg",
            "tier": "dmg-ppu",
            "protocol": "reference-image",
            "checkpoint": 300,
            "reference": "conformance/roms/acid2/reference-dmg.png",
            "reference_sha256": pinned_acid2("reference-dmg.png"),
        },
        {
            "id": "acid2/dmg-acid2-cgb",
            "suite": "acid2",
            "path": "conformance/roms/acid2/dmg-acid2.gb",
            "source_path": "dmg-acid2.gb",
            "sha256": pinned_acid2("dmg-acid2.gb"),
            "model": "cgb",
            "tier": "cgb",
            "protocol": "reference-image",
            "checkpoint": 300,
            "reference": "conformance/roms/acid2/reference-cgb.png",
            "reference_sha256": pinned_acid2("reference-cgb.png"),
        },
        {
            "id": "acid2/cgb-acid2-cgb",
            "suite": "acid2",
            "path": "conformance/roms/acid2/cgb-acid2.gbc",
            "source_path": "cgb-acid2.gbc",
            "sha256": pinned_acid2("cgb-acid2.gbc"),
            "model": "cgb",
            "tier": "cgb",
            "protocol": "reference-image",
            "checkpoint": 300,
            "reference": "conformance/roms/acid2/reference.png",
            "reference_sha256": pinned_acid2("reference.png"),
        },
    ]
    cases.extend(acid2)

    blargg_roms = [
        ("cpu_instrs/cpu_instrs.gb", "dmg", "cpu", 5400),
        ("instr_timing/instr_timing.gb", "dmg", "cpu", 600),
        ("mem_timing/mem_timing.gb", "dmg", "cpu", 600),
        ("halt_bug.gb", "dmg", "cpu", 600),
        ("oam_bug/oam_bug.gb", "dmg", "cpu", 3600),
        ("interrupt_time/interrupt_time.gb", "cgb", "cpu", 600),
        ("dmg_sound/dmg_sound.gb", "dmg", "apu", 4200),
        ("cgb_sound/cgb_sound.gb", "cgb", "apu", 4200),
    ]
    blargg_roms = list(blargg_roms)
    for folder, model in (("dmg_sound", "dmg"), ("cgb_sound", "cgb")):
        singles = sorted((blargg_root / folder / "rom_singles").glob("*.gb"))
        if len(singles) != 12:
            raise SystemExit(f"expected 12 {folder} single-test ROMs, got {len(singles)}")
        for src in singles:
            blargg_roms.append((f"{folder}/rom_singles/{src.name}", model, "apu", 4200))
    for rel, model, tier, frames in blargg_roms:
        src = blargg_root / rel
        rel_path = Path(rel)
        if "rom_singles" in rel_path.parts:
            dest_name = f"{rel_path.parts[0]}-{rel_path.name}"
            case_id = f"blargg/{rel_path.parts[0]}/{rel_path.stem}"
        else:
            dest_name = rel_path.name
            case_id = f"blargg/{rel_path.stem}"
        dest_rel = f"conformance/roms/blargg/{dest_name}"
        dest = ROOT / dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        cases.append(
            {
                "id": case_id,
                "suite": "blargg",
                "path": dest_rel,
                "source_path": rel,
                "sha256": sha256_file(src),
                "model": model,
                "tier": tier,
                "protocol": "oracle-framebuffer",
                "checkpoint": frames,
            }
        )

    for src in sorted(mooneye_root.rglob("*.gb")):
        rel = src.relative_to(mooneye_root).as_posix()
        include = False
        model = "dmg"
        if rel.startswith("acceptance/") and rel not in MOONEYE_EXCLUDE:
            include = True
        elif rel.startswith("emulator-only/mbc1/") or rel.startswith("emulator-only/mbc2/") or rel.startswith("emulator-only/mbc5/"):
            include = True
        elif rel in MOONEYE_CGB_MISC:
            include = True
            model = "cgb"
        if not include:
            continue
        dest_rel = f"conformance/roms/mooneye/{rel}"
        dest = ROOT / dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        cases.append(
            {
                "id": f"mooneye/{rel[:-3]}",
                "suite": "mooneye",
                "path": dest_rel,
                "source_path": rel,
                "sha256": sha256_file(src),
                "model": model,
                "tier": mooneye_tier(rel),
                "protocol": "fibonacci",
                "checkpoint": 600,
            }
        )

    for src in sorted(samesuite_root.rglob("*.gb")):
        rel = src.relative_to(samesuite_root).as_posix()
        if rel.startswith("sgb/"):
            continue
        if any(marker in rel for marker in SAMESUITE_EXCLUDE_MARKERS):
            continue
        if not (rel.startswith("dma/") or rel.startswith("interrupt/") or rel.startswith("ppu/") or rel.startswith("apu/")):
            continue
        dest_rel = f"conformance/roms/samesuite/{rel}"
        dest = ROOT / dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        cases.append(
            {
                "id": f"samesuite/{rel[:-3]}",
                "suite": "samesuite",
                "path": dest_rel,
                "source_path": rel,
                "sha256": sha256_file(src),
                "model": "cgb",
                "tier": samesuite_tier(rel),
                "protocol": "oracle-framebuffer",
                "checkpoint": 600,
                "oracle_exception": rel in SAMESUITE_EXCEPTIONS,
            }
        )

    lines = [
        "# Pinned conformance inputs for gb.blood.",
        "# Blargg ROM binaries are fetched into conformance/roms/blargg and are not committed.",
        "# CGB cases target revision E, matching the SameBoy oracle (GB_MODEL_CGB_E).",
        "# boot_div-cgb0 is excluded because Mooneye records it as pass only on CGB",
        "# revision 0 and fail on CGB ABCDE, matching the DMG revision 0 boot-test",
        "# exclusion. boot_div-cgbABCDE remains required.",
        "",
        "[suites.blargg]",
        f"url = {toml_str(BLARGG_URL)}",
        'archive = "gb-test-roms-c240dd7d700e5c0b00a7bbba52b53e4ee67b5f15.tar.gz"',
        f"sha256 = {toml_str(BLARGG_SHA)}",
        'commit = "c240dd7d700e5c0b00a7bbba52b53e4ee67b5f15"',
        "",
        "[suites.mooneye]",
        f"url = {toml_str(MOONEYE_URL)}",
        'archive = "mts-20260714-0944-31510e1.tar.gz"',
        f"sha256 = {toml_str(MOONEYE_SHA)}",
        'build = "mts-20260714-0944-31510e1"',
        'commit = "31510e12eea6286d36eea060a6adde755e1067aa"',
        "",
        "[suites.samesuite]",
        f"url = {toml_str(SAMESUITE_URL)}",
        'archive = "SameSuite-f15645fb049a47ea235f6d2c9a033e72d8087901.tar.gz"',
        f"sha256 = {toml_str(SAMESUITE_SHA)}",
        'commit = "f15645fb049a47ea235f6d2c9a033e72d8087901"',
        "",
        "[suites.acid2]",
        'license = "MIT"',
        "",
        "[oracle]",
        'name = "SameBoy"',
        'version = "1.0.5"',
        'commit = "ea667ad79aa28409f034b1fd6da7304e1844750d"',
        'archive_sha256 = "919125922211e630f244b979010ba394fee2b23b80147aa98c38c23c8496d365"',
        "",
        "[audio]",
        'id = "blargg/dmg_sound"',
        'path = "conformance/roms/blargg/dmg_sound.gb"',
        'model = "dmg"',
        "frames = 600",
        "sample_rate = 48000",
        "oracle_skip_samples = 134774",
        "rms_max = 250",
        "max_abs = 11000",
        "length_slack = 2048",
        "",
    ]
    for case in cases:
        emit_case(lines, case)
    OUT.write_text("\n".join(lines) + "\n")
    print(f"wrote {OUT} with {len(cases)} cases")


if __name__ == "__main__":
    main()
