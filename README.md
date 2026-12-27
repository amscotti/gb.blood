# gb.blood

*A Game Boy and Game Boy Color (DMG/CGB) emulator written in Blood*

gb.blood is a Game Boy and Game Boy Color emulator written in Blood 0.0.23. It ships as `gb`, with an SDL3 desktop front end and a headless MCP server for observation and control.

## Build

Blood 0.0.23 is pinned in `package.blood`. `./dev` installs that toolchain from the verified release archives, fetches the locked Blood packages (`jsonrpc`, `mcp`, and `mcp.stdio`) into the package cache, builds SDL 3.4.22, and runs every gate the same way locally:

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

`./dev oracle` builds SameBoy 1.0.5 with color correction disabled and checks the three acid2 reference images. `./dev conform` runs the emulator against the pinned hardware suites and writes the current scoreboard under `conformance/reports/`.

## Run

Desktop window:

```
./gb path/to/game.gb
./gb --model cgb path/to/game.gbc
```

`gb <rom>` opens a resizable SDL3 window. `--model dmg|cgb` selects the console. CGB mode is revision E, matching the SameBoy oracle. A `.zip` that contains exactly one `.gb` or `.gbc` image also loads. Keyboard and gamepad mappings can be remapped with `controls.json`.

Headless:

```
./gb --headless --model dmg --frames 300 --dump-fb frame.rgb --dump-audio audio.raw path/to/game.gb
./gb --headless --frames 90 --input script.txt --dump-fb frame.rgb path/to/game.gb
```

`--headless` runs without a window. `--dump-fb` writes a 160×144 RGB framebuffer, `--dump-json` writes CPU registers, and `--dump-audio` writes 48 kHz stereo s16le PCM. `--input` applies a frame/button script whose lines are `FRAME BUTTONS`. `--save-state` and `--load-state` use the versioned `.bgb` container. `--rewind N` restores the machine N frames back from the bounded rewind buffer.

## MCP server

```
./gb --mcp
```

`gb --mcp` speaks the Model Context Protocol on standard input and output. After `initialize` and `notifications/initialized`, a client can call:

- `load` — `{ "path": "...", "model": "dmg"|"cgb" }`
- `reset`
- `step` — `{ "frames": N }` and/or `{ "instructions": N }`
- `input` — `{ "buttons": MASK }`
- `memory_read` — `{ "address": ADDR, "length": N }`
- `memory_write` — `{ "address": ADDR, "value": BYTE }`
- `screenshot` — PNG of the current 160×144 framebuffer
- `audio_capture` — `{ "frames": N }` WAV of 48 kHz stereo PCM
- `save_state` / `load_state` — `{ "path": "state.bgb" }`

Identical ROM, model, and input produce identical framebuffers and audio.

## Spec-first conformance

The emulator is built against hardware test ROMs and a reference oracle:

- **Reference oracle.** SameBoy 1.0.5, driven headlessly with color correction disabled, is the authority for framebuffer and audio checkpoints.
- **Hardware test ROMs.** Blargg's CPU, timing, halt, and sound tests; `dmg-acid2` and `cgb-acid2` against their published reference images; the Mooneye acceptance and mapper tests; and the SameSuite CGB tests.
- **Tiered scoreboard.** Each phase adds the tests for the hardware it implements, and a case counts only after the oracle or the reference image confirms the expected result.

The full plan is in [DEV_PLAN.md](DEV_PLAN.md). The Phase 8 scoreboard is `conformance/reports/phase-8.md`.
