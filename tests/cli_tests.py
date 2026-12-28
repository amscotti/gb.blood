#!/usr/bin/env python3
"""ROM-free CLI, battery/save-state, and MCP integration checks for gb.blood."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
GB = ROOT / "gb"
FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"PASS {label}")
        return
    FAILURES.append(label)
    print(f"FAIL {label}{': ' + detail if detail else ''}")


def run(args: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(GB), *args],
        text=True,
        capture_output=True,
        check=False,
        **kwargs,
    )


def make_rom(path: pathlib.Path, battery: bool = False) -> None:
    rom = bytearray(32 * 1024)
    # Post-boot entry point jumps over the header to 0x0150.
    rom[0x100:0x104] = bytes([0x00, 0xC3, 0x50, 0x01])
    title = b"CLITEST"
    rom[0x134 : 0x134 + len(title)] = title
    rom[0x147] = 0x09 if battery else 0x00
    rom[0x148] = 0x00
    rom[0x149] = 0x02 if battery else 0x00
    x = 0
    for i in range(0x134, 0x14D):
        x = (x - rom[i] - 1) & 0xFF
    rom[0x14D] = x
    total = sum(rom) - rom[0x14E] - rom[0x14F]
    rom[0x14E] = (total >> 8) & 0xFF
    rom[0x14F] = total & 0xFF
    if battery:
        # ld a,$5a; ld ($a000),a; jp $0155
        code = bytes([0x3E, 0x5A, 0xEA, 0x00, 0xA0, 0xC3, 0x55, 0x01])
    else:
        code = bytes([0xC3, 0x50, 0x01])
    rom[0x150 : 0x150 + len(code)] = code
    path.write_bytes(bytes(rom))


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

    def send_raw(self, line: str) -> dict:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        reply = self.proc.stdout.readline()
        if not reply:
            err = self.proc.stderr.read() if self.proc.stderr else ""
            raise RuntimeError("MCP server closed stdout: " + err)
        return json.loads(reply)

    def rpc(self, method: str, params: dict | None = None) -> dict:
        msg: dict = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        self.next_id += 1
        if params is not None:
            msg["params"] = params
        return self.send_raw(json.dumps(msg))

    def notify(self, method: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.proc.stdin.flush()

    def initialize(self) -> None:
        reply = self.rpc(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "gb-cli-tests", "version": "0"},
            },
        )
        if "protocolVersion" not in reply.get("result", {}):
            raise RuntimeError(f"MCP initialize failed: {reply}")
        self.notify("notifications/initialized")

    def tool_raw(self, name: str, arguments: dict | None = None) -> dict:
        reply = self.rpc("tools/call", {"name": name, "arguments": arguments or {}})
        if "result" not in reply:
            raise RuntimeError(f"MCP tool {name} returned {reply}")
        return reply["result"]

    def tool(self, name: str, arguments: dict | None = None) -> dict:
        result = self.tool_raw(name, arguments)
        if result.get("isError"):
            raise RuntimeError(f"MCP tool {name} failed: {result}")
        return result

    def payload(self, name: str, arguments: dict | None = None) -> dict:
        result = self.tool(name, arguments)
        content = (result.get("content") or [None])[0]
        if not content or content.get("type") != "text":
            raise RuntimeError(f"MCP tool {name} did not return text: {result}")
        return json.loads(content["text"])

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)


def main() -> int:
    if not GB.is_file():
        print("gb binary is missing; run ./dev build", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(prefix="gb-cli-tests-") as tmp_name:
        tmp = pathlib.Path(tmp_name)
        plain = tmp / "plain.gb"
        battery = tmp / "battery.gb"
        make_rom(plain, battery=False)
        make_rom(battery, battery=True)

        # CLI version, help, and usage/runtime exit codes.
        version = run(["--version"])
        check("cli-version", version.returncode == 0 and version.stdout == "gb 0.0.0\n", version.stdout + version.stderr)
        help_result = run(["--help"])
        check("cli-help", help_result.returncode == 0 and "usage: gb" in help_result.stdout, help_result.stderr)
        for label, args in (
            ("cli-no-args", []),
            ("cli-version-extra", ["--version", "--bogus"]),
            ("cli-mcp-extra", ["--mcp", "extra"]),
            ("cli-model-empty", ["--headless", "--frames", "1", "--model", "", str(plain)]),
            ("cli-missing-rom", ["--headless"]),
            ("cli-bad-frames", ["--headless", "--frames", "abc", str(plain)]),
            ("cli-bad-model", ["--headless", "--model", "nope", str(plain)]),
            ("cli-unknown-option", ["--headless", "--bogus", str(plain)]),
            ("cli-desktop-unknown-option", ["--bogus"]),
        ):
            result = run(args)
            check(label, result.returncode == 2, f"exit {result.returncode}: {result.stderr.strip()}")
        missing = run(["--headless", "--frames", "1", str(tmp / "missing.gb")])
        check("cli-missing-file-exit-1", missing.returncode == 1 and "failed to read ROM" in missing.stderr, missing.stderr.strip())
        bad_rom = tmp / "bad.gb"
        bad_rom.write_bytes(b"\x00" * 64)
        corrupt = run(["--headless", "--frames", "1", str(bad_rom)])
        check("cli-corrupt-rom-exit-1", corrupt.returncode == 1 and corrupt.stderr.strip() != "", corrupt.stderr.strip())

        # Headless execution, flag order, and deterministic JSON state.
        dump = tmp / "state.json"
        result = run(["--headless", "--frames", "2", "--dump-json", str(dump), str(plain)])
        state = json.loads(dump.read_text()) if dump.is_file() else {}
        check(
            "headless-run",
            result.returncode == 0 and state.get("pc") == 0x150 and state.get("sp") == 0xFFFE,
            result.stderr.strip() or str(state),
        )
        rewind_dump = tmp / "rewind.json"
        rewound_run = run(["--headless", "--frames", "2", "--rewind", "2", "--dump-json", str(rewind_dump), str(plain)])
        rewound_state = json.loads(rewind_dump.read_text()) if rewind_dump.is_file() else {}
        check(
            "headless-rewind-to-start",
            rewound_run.returncode == 0 and rewound_state.get("pc") == 0x100,
            rewound_run.stderr.strip() or str(rewound_state),
        )

        # Battery save write, reload, wrong-size rejection, and no temp leftovers.
        sav = tmp / "battery.sav"
        result = run(["--headless", "--frames", "2", str(battery)])
        check(
            "battery-write",
            result.returncode == 0 and sav.is_file() and sav.stat().st_size == 8192 and sav.read_bytes()[0] == 0x5A and not (tmp / "battery.sav.tmp").exists(),
            result.stderr.strip() or (f"size {sav.stat().st_size} byte {sav.read_bytes()[0]:#x}" if sav.is_file() else "missing"),
        )
        sav.write_bytes(b"xx")
        bad_sav = run(["--headless", "--frames", "1", str(battery)])
        check("battery-wrong-size", bad_sav.returncode == 1 and "battery save" in bad_sav.stderr and sav.read_bytes() == b"xx", bad_sav.stderr.strip())

        # Save-state round-trip, error handling, and unknown-version rejection.
        live = tmp / "live.bgb"
        live_fb = tmp / "live.rgb"
        mid = tmp / "mid.bgb"
        resumed = tmp / "resumed.bgb"
        resumed_fb = tmp / "resumed.rgb"
        r1 = run(["--headless", "--frames", "8", "--save-state", str(live), "--dump-fb", str(live_fb), str(plain)])
        r2 = run(["--headless", "--frames", "4", "--save-state", str(mid), str(plain)])
        r3 = run(["--headless", "--frames", "4", "--load-state", str(mid), "--save-state", str(resumed), "--dump-fb", str(resumed_fb), str(plain)])
        check(
            "state-roundtrip",
            r1.returncode == 0 and r2.returncode == 0 and r3.returncode == 0 and live_fb.read_bytes() == resumed_fb.read_bytes() and live.read_bytes()[:4] == b"BGB1" and live.read_bytes()[4:8] == (3).to_bytes(4, "little") and live.read_bytes() == resumed.read_bytes(),
            (r1.stderr + r2.stderr + r3.stderr).strip(),
        )
        unknown = tmp / "unknown.bgb"
        blob = bytearray(mid.read_bytes())
        blob[4] = 99
        unknown.write_bytes(blob)
        bad_state = run(["--headless", "--frames", "1", "--load-state", str(unknown), str(plain)])
        check("state-unknown-version", bad_state.returncode == 1 and "unsupported save state version" in bad_state.stderr and "99" in bad_state.stderr, bad_state.stderr.strip())
        truncated = tmp / "truncated.bgb"
        truncated.write_bytes(mid.read_bytes()[:12])
        bad_trunc = run(["--headless", "--frames", "1", "--load-state", str(truncated), str(plain)])
        check("state-truncated", bad_trunc.returncode == 1 and "truncated" in bad_trunc.stderr, bad_trunc.stderr.strip())

        # MCP: malformed input, tool argument validation, rewind, state, and battery flush.
        mcp = McpClient()
        try:
            malformed = mcp.send_raw("not json")
            check("mcp-malformed-json", "error" in malformed and malformed["error"].get("code") == -32700, str(malformed))
            mcp.initialize()
            listed = mcp.rpc("tools/list", {})
            names = [tool["name"] for tool in listed.get("result", {}).get("tools", [])]
            check("mcp-tools", all(name in names for name in ("load", "step", "rewind", "save_state", "load_state")), str(names))
            loaded = mcp.payload("load", {"path": str(plain), "model": "dmg"})
            check("mcp-load", loaded.get("loaded") is True, str(loaded))
            bad_model = mcp.tool_raw("load", {"path": str(plain), "model": 123})
            check("mcp-load-bad-model-type", bad_model.get("isError") is True, str(bad_model))
            bad_step = mcp.tool_raw("step", {"frames": "9", "instructions": 1})
            check("mcp-step-bad-frames-type", bad_step.get("isError") is True, str(bad_step))
            duplicate = mcp.send_raw('{"jsonrpc":"2.0","id":900,"method":"tools/call","params":{"name":"step","arguments":{"frames":1,"frames":2}}}')
            check("mcp-duplicate-argument", duplicate.get("result", {}).get("isError") is True, str(duplicate))
            unknown_arg = mcp.tool_raw("step", {"frames": 1, "bogus": 999})
            check("mcp-unknown-argument", unknown_arg.get("isError") is True, str(unknown_arg))
            bad_rewind_arg = mcp.tool_raw("rewind", {"frames": 1.5, "steps": 1})
            check("mcp-rewind-bad-frames-type", bad_rewind_arg.get("isError") is True, str(bad_rewind_arg))
            mcp.tool("memory_write", {"address": 0xC000, "value": 0x5A})
            readback = mcp.payload("memory_read", {"address": 0xC000, "length": 1})
            check("mcp-memory", readback.get("hex") == "5a", str(readback))
            stepped = mcp.payload("step", {"frames": 4})
            check("mcp-step-frames", stepped.get("frames") == 4 and stepped.get("rewind_len") == 5, str(stepped))
            rewound = mcp.payload("rewind", {"frames": 2})
            check("mcp-rewind-frames", rewound.get("frames") == 2 and rewound.get("rewound") == 2 and rewound.get("rewind_len") == 3, str(rewound))
            rewound2 = mcp.payload("rewind", {"steps": 1})
            check("mcp-rewind-steps", rewound2.get("frames") == 1 and rewound2.get("rewind_len") == 2, str(rewound2))
            invalid_rewind = mcp.tool_raw("rewind", {"frames": 1, "steps": 1})
            check("mcp-rewind-requires-one", invalid_rewind.get("isError") is True, str(invalid_rewind))
            invalid_step = mcp.tool_raw("step", {"frames": 5, "instructions": 20_000_000})
            check("mcp-step-validates-before-moving", invalid_step.get("isError") is True, str(invalid_step))
            unchanged = mcp.payload("step", {"instructions": 1})
            check("mcp-invalid-step-did-not-advance", unchanged.get("frames") == 1, str(unchanged))
            state_path = tmp / "mcp.bgb"
            mcp.tool("save_state", {"path": str(state_path)})
            mcp.tool("memory_write", {"address": 0xC000, "value": 0x00})
            mcp.tool("step", {"frames": 2})
            mcp.tool("load_state", {"path": str(state_path)})
            restored = mcp.payload("memory_read", {"address": 0xC000, "length": 1})
            check("mcp-state-restore", restored.get("hex") == "5a", str(restored))
            bad_path = tmp / "bad-mcp.bgb"
            bad_path.write_bytes(b"BN")
            failed_load = mcp.tool_raw("load_state", {"path": str(bad_path)})
            after_failed = mcp.payload("memory_read", {"address": 0xC000, "length": 1})
            check("mcp-bad-state-keeps-machine", failed_load.get("isError") is True and after_failed.get("hex") == "5a", f"{failed_load} {after_failed}")
        finally:
            mcp.close()

        # Battery save is flushed when an MCP session ends via EOF.
        battery_path = tmp / "battery.sav"
        if battery_path.exists():
            battery_path.unlink()
        mcp_battery = McpClient()
        try:
            mcp_battery.initialize()
            mcp_battery.tool("load", {"path": str(battery), "model": "dmg"})
            mcp_battery.tool("step", {"frames": 2})
        finally:
            mcp_battery.close()
        check(
            "mcp-battery-flush",
            battery_path.is_file() and battery_path.stat().st_size == 8192 and battery_path.read_bytes()[0] == 0x5A,
            "battery save was not flushed at EOF",
        )

    if FAILURES:
        print("FAILURES: " + ", ".join(FAILURES), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
