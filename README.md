# gb.blood

*A Game Boy and Game Boy Color (DMG/CGB) emulator written in Blood*

gb.blood is a Game Boy and Game Boy Color emulator written in Blood 0.0.25. It ships as `gb`, with an SDL3 desktop front end and a headless MCP server for observation and control.

## Build

Blood 0.0.25 is pinned in `package.blood`. Each `./dev` command installs that toolchain from the verified release archives, fetches the locked Blood packages (`jsonrpc`, `mcp`, `mcp.stdio`, and the test-only `verify` package) into the package cache, builds SDL 3.4.22 into `vendor/sdl3-3.4.22`, and runs the requested gate. Building needs Clang 16+, CMake, `make`, `curl`, and Python 3.11+ (for `tomllib`); the pinned archives cover macOS 15+ arm64, Linux x86-64, and Linux arm64. On Linux, building SDL also needs the usual X11, Wayland, ALSA, PulseAudio, D-Bus, udev, and GL development packages installed by CI (see `.github/workflows/ci.yml`). The oracle and conformance gates fetch pinned RGBDS and test ROMs into ignored directories.

```
./dev check
./dev lint
./dev format
./dev test
./dev build
./dev oracle
./dev conform
./dev conform --engine oracle
```

`./dev oracle` builds SameBoy 1.0.5 with color correction disabled and checks the three acid2 reference images. `./dev conform` runs the emulator against the pinned hardware suites and writes the current scoreboard under `conformance/reports/`. `./dev conform --engine oracle` verifies the oracle against itself. `./dev test` runs the Blood unit and seeded fuzz tests, then the ROM-free CLI, battery, save-state, and MCP integration checks in `tests/cli_tests.py`.

## Run

Desktop window:

```
./gb path/to/game.gb
./gb --model cgb path/to/game.gbc
./gb --scale aspect --controls my-controls.json path/to/game.zip
```

`gb <rom>` opens a resizable SDL3 window. `--model dmg|cgb` selects the console; when omitted, a cartridge whose header marks it CGB-only or CGB-compatible starts in CGB mode. `--scale integer|aspect` selects integer scaling (the default) or aspect-preserving letterboxing, and `--fullscreen` starts fullscreen. A `.gb`, `.gbc`, or a `.zip` that contains exactly one `.gb` or `.gbc` image loads. Dropping a ROM onto the window or choosing one with the Open dialog loads it; a failed load reports the error on stderr and keeps the current game running.

Hotkeys: `Esc` quits, `F11` toggles fullscreen, `O` opens the Open dialog, and `F2` toggles integer/aspect scaling.

Keyboard and gamepad mappings can be remapped with `controls.json` in the working directory, or with `--controls PATH`. Missing keys keep their defaults; unknown key names fail loudly:

```json
{
  "keyboard": { "a": "Z", "b": "X", "start": "Return", "select": "Backspace" },
  "gamepad": { "a": "south", "b": "east", "start": "start", "select": "back" }
}
```

Keyboard names are arrows (`Up`, `Down`, `Left`, `Right`), `Return`/`Enter`, `Backspace`, `Escape`, `Space`, `LShift`, `RShift`, or a single letter. Gamepad names are `south`/`a`, `east`/`b`, `west`/`x`, `north`/`y`, `back`/`select`, `start`, and `up`/`down`/`left`/`right` (`dpup`, `dpdown`, `dpleft`, `dpright`). Defaults are Z/X for A/B, Backspace for Select, Return for Start, arrows for the d-pad, and SDL's standard gamepad face buttons and d-pad.

Battery-backed cartridges write a `.sav` beside the ROM with the ROM extension replaced (`game.gb` becomes `game.sav`), using a durable temporary file and rename. The real-time clock advances from emulated CPU cycles and honours its halt bit and day carry. Save and rewind snapshots use the versioned `.bgb` container (version 3, with model, ROM CRC-32, payload length, and payload CRC-32; states for a different ROM are rejected).

Headless:

```
./gb --headless --model dmg --frames 300 --dump-fb frame.rgb --dump-audio audio.raw path/to/game.gb
./gb --headless --frames 90 --input script.txt --dump-fb frame.rgb path/to/game.gb
```

`--headless` runs without a window. `--dump-fb` writes a 160×144 RGB framebuffer, `--dump-json` writes CPU registers, the serial log, and button state, and `--dump-audio` writes 48 kHz stereo s16le PCM (headless captures are bounded at 120 seconds of audio). `--probe PATH` writes a JSON summary of frames, cycles, rewind, audio, and button state for automation and conformance checks. `--frames N` runs N frames (default 600, at least 1); with `--load-state`, the N frames run after the loaded snapshot. `--input` applies a frame/button script whose lines are `FRAME BUTTONS` (decimal or `0x` hex; bit 0 Right, 1 Left, 2 Up, 3 Down, 4 A, 5 B, 6 Select, 7 Start); `#` starts a comment, and out-of-order frame numbers resolve to the greatest frame not after the current one. `--save-state` and `--load-state` use the versioned `.bgb` container, and `--rewind N` restores the machine N frames back from the bounded 120-frame rewind buffer (loading a state resets the rewind buffer). Bad usage exits 2; malformed input scripts, ROMs, and state files exit 1 with a clear error.

## MCP server

```
./gb --mcp
```

`gb --mcp` speaks the Model Context Protocol (protocol version `2025-11-25`) on standard input and output. After `initialize` and `notifications/initialized`, a client can call:

- `load` — `{ "path": "...", "model"?: "dmg"|"cgb" }` (model is inferred from the cartridge header when omitted)
- `reset` — restart the loaded machine and clear its rewind history
- `step` — `{ "frames": N }` and/or `{ "instructions": N }`; returns frame, PC, cycle, and rewind status
- `input` — `{ "buttons": MASK }`
- `memory_read` — `{ "address": ADDR, "length": N }`; returns `{ "address", "length", "hex" }`
- `memory_write` — `{ "address": ADDR, "value": BYTE }`
- `screenshot` — PNG of the current 160×144 framebuffer
- `audio_capture` — `{ "frames": N }` WAV of 48 kHz stereo PCM (1–470 frames, bounded at 8 seconds)
- `save_state` / `load_state` — `{ "path": "state.bgb" }` versioned `.bgb` save-state files
- `rewind` — `{ "frames": N }` or `{ "steps": N }`; restores an earlier snapshot and trims newer snapshots so repeated rewinds continue backwards

Identical ROM, model, and input produce identical framebuffers and audio. Invalid tool arguments return a tool error without advancing or changing the game. `load`, `save_state`, and `load_state` take arbitrary filesystem paths, so only connect this server to MCP clients you trust.

## Spec-first conformance

The emulator is built against hardware test ROMs and a reference oracle:

- **Reference oracle.** SameBoy 1.0.5, driven headlessly with color correction disabled, is the authority for framebuffer and audio checkpoints.
- **Hardware test ROMs.** Blargg's CPU, timing, halt, OAM-bug, and sound tests; `dmg-acid2` and `cgb-acid2` against their published reference images; the Mooneye acceptance and mapper tests; and the SameSuite CGB tests.
- **Tiered scoreboard.** Each phase adds the tests for the hardware it implements, and a case counts only after the oracle, the reference image, or the test ROM's own register protocol confirms the expected result.

Blood `test` blocks cover unit behavior and seeded register-traffic fuzzing without commercial ROMs. Larger unbounded input spaces use `std.Tape` property tests and the pinned `verify` package for shrinking and replay; finite state machines use `verify.Model` exploration and `Sut` conformance. The MBC1 register and bank-mapping implementation is model-checked over all 512 reachable canonical register states (non-multicart geometry, including raw-byte masking probes), and save-state payload mutations are property-tested to either canonicalize or leave the machine unchanged. The full plan is in [DEV_PLAN.md](DEV_PLAN.md). The current detailed scoreboard is [conformance/reports/phase-8.md](conformance/reports/phase-8.md): **201/203 cases pass**, including every required case (Phase 2: 86/86, Phase 3: 99/99, Phase 4: 112/112, Phases 5–8: 199/199); the two remaining failures are the documented SameSuite oracle exceptions `channel_1_sweep_restart_2` and `channel_4_freq_change`.
