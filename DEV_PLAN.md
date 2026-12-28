# gb.blood Development Plan

*A Game Boy and Game Boy Color (DMG/CGB) emulator written in Blood*

## Product Idea

gb.blood is a cycle-accurate emulator of the original Game Boy (DMG) and the Game Boy Color (CGB), written in Blood 0.0.25 and shipped as the command-line program `gb`. It loads cartridge images (`.gb`, `.gbc`, and `.zip` archives that contain one of those), runs the Sharp SM83 CPU together with the timer, interrupts, memory bus, cartridge mapper, pixel-processing unit, and four-channel audio unit, and presents the 160×144 picture and stereo sound through an SDL3 desktop window. The same core also runs headless, and a Model Context Protocol (MCP) server lets an AI client observe and control that headless machine: load a ROM, step frames or instructions, press buttons, read memory, capture screenshots, and save or restore state.

Correctness is defined by hardware behavior as captured by the public DMG and CGB test-ROM suites, and by pixel- and sample-level agreement with a pinned reference emulator. The validation system is built and proven against that reference before any emulator code is written. Every later feature is added together with the tests that show it matches the hardware suites and the reference.

## PM-Friendly Overview

The project delivers a Game Boy and Game Boy Color emulator that a person can use as a desktop application, and that an automated client can drive without a window. Work proceeds in nine phases, numbered 0 through 8. Phase 0 builds the validation system: the Blood 0.0.23 toolchain and `./dev` workflow, a pinned reference oracle, a manifest of test ROMs fetched and checked by SHA-256, a tiered conformance runner with a scoreboard, and a unit-test harness that needs no commercial ROMs. Phases 1 through 8 then implement the machine one layer at a time: cartridges and mappers, the CPU with its timer and interrupts, the DMG picture, CGB-specific hardware, audio, saves and rewind, the SDL3 desktop front end, and finally the MCP server with determinism, memory-stability, and release checks. Each phase ends at a milestone gate with a committed scoreboard, so progress can be reviewed and the project can pause or continue cleanly between phases.

## Software-Engineering Practices

All emulator code is Blood 0.0.25, pinned in `package.blood` (`toolchain: "0.0.25"`) and installed from the verified release archives under `https://github.com/anomalyco/blood/releases/download/v0.0.25`, checked against that release's `SHA256SUMS.txt` (linux-x86_64 `0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84`, linux-arm64 `68a0dd09f4386ee8a39c4120857e015fc94afa1830ca98341bb7a0fb294b2249`, macos-arm64 `d480f13c805a11a829297fd5dcc9cb0cef71fbcbbacae87725dd3edaabdbe566`). The code uses Blood's strict static typing, algebraic data types, and exhaustive pattern matching for CPU registers, interrupt sources, PPU modes, mapper kinds, cartridge header fields, and audio-channel state, so invalid hardware states are unrepresentable rather than checked only at runtime. Effects and failures are declared in signatures (`needs { ... }`, `fails { ... }`). Host video, audio, file, clock, gamepad, and save access stay behind Blood host services and are provided only at the desktop, MCP, and test roots. The emulation core itself performs no host I/O, reads no wall clock, and uses no host randomness, so a headless run is fully determined by the ROM, the chosen model, the initial state, and the input script. Cartridge and save errors are ordinary Blood failure values, never host panics, and open files are released with `defer`/`errdefer`.

Testing has four layers. Blood `test` blocks cover units with hand-built ROM images and register fixtures, including seeded fuzzing, `std.Tape`/`pkg/verify` property tests with shrinking and replay, and finite-state model checking, and they do not depend on commercial games. Property testing is used for large or open input spaces such as register/IO traffic and mutated save-state payloads; finite-state model checking with `pkg/verify` is used for small state machines such as MBC1 register and bank-mapping conformance over all 512 reachable canonical states (non-multicart geometry, including raw-byte masking probes), while full-chip behavior remains covered by the hardware conformance suites. `./dev test` also runs ROM-free CLI, battery, save-state, and MCP integration checks. Hardware test ROMs are the conformance layer: Blargg's CPU, timing, halt, and sound tests; `dmg-acid2` and `cgb-acid2` against their published reference images; the Mooneye acceptance tests and the Mooneye mapper tests; and the SameSuite CGB tests. The reference oracle is SameBoy 1.0.5, driven by a small headless program built on SameBoy's core, and it is the authority for framebuffer and audio checkpoints wherever a test ROM reports its result on screen rather than through a machine-readable protocol. Every conformance case is first executed on the oracle; oracle-framebuffer and reference-image cases count only after the oracle or reference confirms the expected result, Fibonacci cases are self-asserting through Mooneye's register protocol (with the oracle register signature also checked, apart from the four revision-specific boot cases listed in the runner), and the oracle driver must itself match the three acid2 reference images. `blood check`, `blood lint`, and `blood lint --fix` (Blood 0.0.25 has no separate formatter) must be clean. A single `./dev` driver exposes `check`, `build`, `test`, `lint`, `format`, `oracle`, and `conform` so every check runs the same way locally and in CI.

No stubs, placeholders, `TODO`s, or fake passes are allowed in delivered features. A feature that is not implemented yet must fail loudly with a clear "not implemented" error and must show as failing or pending on the scoreboard. It must never silently succeed. Tests are never weakened, skipped, or deleted to make a phase pass. If a test or an oracle expectation turns out to be wrong, it is corrected, re-validated against the reference image or the oracle, and the change is recorded in the scoreboard notes.

Work is milestone-gated. Each phase is developed on its own branch and lands through a pull request that includes that phase's scoreboard report. A phase is complete only when its validation criteria and its definition of done are both met. After each gate the repository is in a consistent, buildable, fully tested state, so work can stop there or resume later with the next phase and no rework.

## Architecture and Layout

The `gb` binary is the desktop emulator and the headless runner. `gb <rom>` opens the SDL3 window. `gb --headless <rom>` runs without a window and can write a framebuffer, JSON machine state with the serial log, or an audio capture. `gb --mcp` serves the MCP protocol on standard input and output. `gb --model dmg|cgb` selects the console; CGB mode is revision E, matching the SameBoy oracle. When the flag is omitted, a cartridge whose header marks it CGB-only or CGB-compatible starts in CGB mode, and every other cartridge starts in DMG mode. `gb --version` prints the version. Loading a ROM that cannot be read, or that uses an unsupported mapper, exits nonzero with a clear error.

The CPU is the Sharp SM83. It implements the documented opcode map, including the CB-prefixed bit operations, and treats the eleven illegal opcodes as locked-up instructions that raise a loud diagnostic rather than silently continuing. Instruction timing is counted in T-cycles (four T-cycles per machine cycle) and matches the cycle counts checked by Blargg's `instr_timing` and `mem_timing` ROMs and by the Mooneye timing tests. `HALT` stops the CPU until an interrupt is pending. When `HALT` is executed with IME clear and an interrupt already pending, the halt bug causes the following byte to be read twice. `STOP` enters the low-power state, and on CGB a prepared speed switch toggles double-speed mode. Interrupts cover VBlank, LCD STAT, timer, serial, and joypad, with IME, IE, and IF, the one-instruction delay of `EI`, and the interrupt dispatch timing checked by the Mooneye interrupt tests.

The memory bus maps the cartridge, VRAM, external RAM, WRAM, OAM, I/O registers, HRAM, and IE. It models OAM DMA and, on CGB, VRAM DMA (GDMA and HDMA), WRAM banking through SVBK, and VRAM banking through VBK. On DMG hardware it also models the OAM corruption bug, including 16-bit register operations, stack and interrupt dispatch accesses, and blocked OAM reads and writes during PPU mode 2; CGB mode is unaffected. Boot behavior does not use a Nintendo boot ROM. The machine starts in the documented post-boot state for the selected model, matching the register and I/O values checked by the Mooneye `boot_regs`, `boot_hwio`, and `boot_div` tests for DMG-ABC and for CGB-E. CGB mode targets CPU revision E, matching the SameBoy oracle. The emulator starts directly in the post-boot state; boot ROMs are not required at runtime, and the only boot ROMs the conformance oracle builds are SameBoy's open-source boot ROMs.

Cartridges are identified from the header at `0x0147`–`0x0149`. The supported mappers are ROM-only, MBC1 (including the mode bit, RAM enable, and the multicart wiring checked by Mooneye), MBC2 (including its 512×4-bit built-in RAM), MBC3 with the real-time clock and its latch, and MBC5 (including the rumble bit as a no-op output and the 9-bit ROM bank). Unsupported mapper types fail loudly. A `.zip` input is parsed in Blood and inflated with Blood's standard-library DEFLATE and CRC-32 routines, and the archive must contain exactly one `.gb` or `.gbc` image; zero or several images is an error.

The PPU renders 160×144 frames. DMG mode implements the background, the window and its internal line counter, sprites in 8×8 and 8×16 sizes, the 10-sprite-per-line limit, sprite priority, background-to-sprite priority, scrolling, the DMG palettes, STAT modes and LYC coincidence, and LCD enable and disable timing. CGB mode adds two VRAM banks, background tile attributes (palette, bank, horizontal and vertical flip, and priority), eight background palettes and eight sprite palettes, the CGB priority rules, and the DMG-compatibility palettes used when a DMG cartridge runs on CGB. DMG output uses the shade values `0x00`, `0x55`, `0xAA`, and `0xFF`. CGB output expands each 5-bit channel with `(c << 3) | (c >> 2)`. Both expansions are the ones the acid2 reference images require, and neither applies a display color-correction curve.

The APU has two pulse channels (channel 1 with frequency sweep), a wave channel with wave RAM, and a noise channel with its linear-feedback shift register. It models length counters, envelopes, the frame sequencer clocked from DIV, DAC enable, NR50/NR51 stereo routing, and the CGB PCM registers. Samples are produced at a fixed rate into a buffer that the front end drains. The serial port records transferred bytes, which is enough for test ROMs that report results over the link cable, and it does not emulate a second console. The joypad implements the P1 register, the direction and button nibbles, and the joypad interrupt.

Battery-backed cartridge RAM and MBC3 RTC state are written to a `.sav` file beside the ROM by writing a temporary file and renaming it into place, so a crash cannot leave a truncated save. Save states use a versioned `.bgb` container that records the format version, the model, the ROM CRC-32, the payload length and CRC-32, and the full machine state; legacy version 2 states still load, and a state from an unknown version or a different ROM is rejected. Rewind keeps a bounded ring buffer of recent states. The SDL3 front end, built against SDL 3.4.22 from `https://github.com/libsdl-org/SDL/releases/download/release-3.4.22/SDL3-3.4.22.tar.gz` (SHA-256 `60311d7eb782ba4db8dcf29c01c25e04071973a464a31dd96016dcdbe3ec9427`), provides a resizable window, fullscreen, integer and aspect-preserving scaling, drag-and-drop and an Open dialog for ROMs, gamepads, remapping through `controls.json`, and a bounded audio queue that does not grow without limit. The MCP server exposes tools for loading a ROM, resetting, running or stepping frames and instructions, rewinding, setting button state, reading and writing memory, taking a screenshot, capturing audio, and saving or loading state; tool arguments are validated before any emulated time advances. Identical inputs produce identical framebuffers and audio.

The repository layout is:

- `src/` — the emulator core (`cpu`, `bus`, `cartridge`, `ppu`, `apu`, `timer`, `joypad`, `serial`), save and state handling, the SDL3 front end, the MCP server, and the `gb` entry point.
- `tests/` — ROM-free Blood unit tests and fixtures built by the tests themselves.
- `conformance/manifest.toml` — every pinned test ROM, reference image, suite archive, model, result protocol, tier, and SHA-256.
- `conformance/roms/` — fetched test ROMs and reference images, verified by checksum. Suites whose license permits redistribution may be committed; Blargg's ROMs are fetched into this directory and are not committed, because the mirror publishes no license file.
- `conformance/oracle/` — the pinned SameBoy source, the headless oracle driver, and its build script.
- `conformance/runner/` — the conformance runner and scoreboard writer.
- `conformance/reports/` — `phase-N.md` and `phase-N.json` scoreboards.
- `dev`, `tools/install-blood.sh`, `tools/install-sdl.sh`, `tools/install-rgbds.sh`, `package.blood` — the Blood 0.0.25 workflow.

The reference oracle is SameBoy 1.0.5, built from source at commit `ea667ad79aa28409f034b1fd6da7304e1844750d` (source archive SHA-256 `919125922211e630f244b979010ba394fee2b23b80147aa98c38c23c8496d365`). SameBoy is used under the Expat license and includes its own open-source boot ROMs, which the oracle build compiles with RGBDS. The stock `sameboy_tester` is not sufficient for pixel checkpoints: it sets color correction to the hardware-emulation curve, and its BMP output is a 32-bit bitfield image whose channel masks must be decoded explicitly. With that default, the acid2 screenshots differ from the published reference images. The oracle driver therefore links SameBoy's core, disables color correction, selects the DMG or CGB-E model, runs for a requested number of frames, and writes raw RGB pixels plus optional audio samples. Gambatte, available on Debian and Ubuntu as `libretro-gambatte` and as `gambatte_libretro.so` from the libretro buildbot, is a secondary cross-check only. It is a libretro core rather than a headless checkpoint tool, and the packaged build is old, so it is not the oracle.

The pinned conformance inputs are:

| Input | Source | Pin | SHA-256 | License |
| --- | --- | --- | --- | --- |
| Blargg GB test ROMs | `https://github.com/retrio/gb-test-roms` archive of commit `c240dd7d700e5c0b00a7bbba52b53e4ee67b5f15` | `cpu_instrs`, `instr_timing`, `mem_timing`, `dmg_sound`, `cgb_sound`, `halt_bug`, plus `oam_bug` and `interrupt_time` as extra timing coverage | archive `1e121842bc380cc69ec4d5946335c0e6656926af8a794ccc732d1b293f29e411`; `cpu_instrs.gb` `8c5e12f41e0ba5bbca796944f92ffe6de28809198682c4332e38d1b3cf56fcf2`; `instr_timing.gb` `646067b3d6c79fda810e9c3f1cb7c0efd5abb0a7ac06437c54e65720c15d9925`; `mem_timing.gb` `791cb418fd054b482a6ada5017e2405b96c2373a0f3914c6b23afeee76fa98ce`; `dmg_sound.gb` `c34e740664eb14b42c39750434e3e105fc92d774a98fb671594a48e972401630`; `cgb_sound.gb` `de2101eb718a2bf5f778df76e73a63f4598d9b471559f9a85adc26efa692053b`; `halt_bug.gb` `ddebfb81f992132954a5580e16cfb97346a4e061c762634d7701328e23fea7c6` | No license file in the mirror. Fetch and verify; do not commit the ROMs. |
| dmg-acid2 v1.0 | `https://github.com/mattcurrie/dmg-acid2/releases/download/v1.0/dmg-acid2.gb` | reference `img/reference-dmg.png` for DMG, `img/reference-cgb.png` for a CGB running a DMG cartridge | ROM `464e14b7d42e7feea0b7ede42be7071dc88913f75b9ffa444299424b63d1dff1`; `reference-dmg.png` `ca966d50895c7efef05838590d148c2cbfd7fba57dab986f25b35b4da71abb57`; `reference-cgb.png` `cbf039fd613a6db3c3d830a6a1d887efbc892aea4578ffc569b61f66a9e07ced` | MIT |
| cgb-acid2 v1.1 | `https://github.com/mattcurrie/cgb-acid2/releases/download/v1.1/cgb-acid2.gbc` | reference `img/reference.png` | ROM `197fb0bcec544f0400527fc707e0a94f55435974986e6986b424ace5de81720e`; `reference.png` `9ea9c262c5383353e77d715d021a0f7c5ccbe438f88082cb225756e50c4fdf01` | MIT |
| Mooneye Test Suite | `https://gekkio.fi/files/mooneye-test-suite/mts-20260714-0944-31510e1/mts-20260714-0944-31510e1.tar.gz` | build `mts-20260714-0944-31510e1`, source commit `31510e12eea6286d36eea060a6adde755e1067aa` | `5f0694e4e9e58441db23ff057a5ab681870d4cfaed91267e99885936db8e6f1d` | MIT |
| SameSuite | `https://github.com/LIJI32/SameSuite` commit `f15645fb049a47ea235f6d2c9a033e72d8087901`, built with RGBDS | CGB subset: DMA, interrupt, PPU, and APU tests that apply to CGB-E | source archive `3d0f3ca03ae38fa9ec5f8f4049009a5a37f51e6366761b7fec8d9cf85899de19` | X11 |

Mooneye reports pass or fail through registers and the serial port: a pass leaves B, C, D, E, H, L equal to 3, 5, 8, 13, 21, 34, and a failure leaves those registers equal to `0x42`. It also draws the assertion results on screen. The runner uses the register and serial protocol for Mooneye. Blargg's combined ROMs print their result on screen, and SameSuite draws hexadecimal result values on screen, so those cases pass only when the emulator framebuffer matches the oracle framebuffer at the manifest's checkpoint frame. acid2 cases pass only when the emulator framebuffer matches the published reference PNG pixel for pixel, after the shade and 5-bit expansions above. The oracle must itself match those three acid2 reference images before any acid2 case is used as a gate.

The acceptance subset excludes tests that target only Super Game Boy, DMG revision 0, MGB-only, or AGB. It includes the model-independent acceptance tests and the DMG-ABC boot tests. CGB mode targets revision E, matching the SameBoy oracle. The CGB `misc` tests that apply to CGB-E are part of the CGB tier. `boot_div-cgb0` is excluded because Mooneye records it as pass only on CGB revision 0 and fail on CGB ABCDE, matching the DMG revision 0 boot-test exclusion. `boot_div-cgbABCDE` remains required. The mapper tests under Mooneye `emulator-only` are part of the cartridge tier. SameSuite's SGB tests are out of scope. SameSuite documents that SameBoy, emulating CGB CPU revision E, does not pass `channel_4_freq_change` and `channel_1_sweep_restart_2`. Those two ROMs are recorded in the manifest as known oracle exceptions: they are run and reported, but they are not required to match the oracle, and they are not silently dropped.

## Phases

### Phase 0: Repository, Oracle, and Conformance Harness

Phase 0 sets up the repository and builds the whole validation system before any emulator code exists. It creates the Blood 0.0.23 package and the `./dev` driver for `check`, `build`, `test`, `lint`, `format`, `oracle`, and `conform`. It pins and builds SameBoy 1.0.5 and the headless oracle driver with color correction disabled. It fetches every suite in the manifest, verifies each SHA-256, builds the SameSuite ROMs with RGBDS, and records the model, tier, result protocol, and checkpoint for each case. It proves the oracle by matching `dmg-acid2` on DMG to `reference-dmg.png`, `dmg-acid2` on CGB to `reference-cgb.png`, and `cgb-acid2` on CGB to `reference.png`, with zero differing pixels. It runs the oracle self-comparison, and it writes the ROM-free unit-test harness. The `gb` entry point built in this phase reports its version with `--version` and exits nonzero with a clear "emulator not implemented yet" error for any ROM, so the baseline scoreboard honestly shows zero passing conformance cases.

**Validation Criteria**

- [ ] `package.blood` pins Blood 0.0.23, and `tools/install-blood.sh` installs that version from the verified release archives after checking `SHA256SUMS.txt`.
- [ ] `./dev check`, `./dev test`, `./dev lint`, and `./dev format` run and pass on the initial repository, and CI runs the same commands.
- [ ] `./dev oracle` builds SameBoy 1.0.5 from the pinned source archive after verifying SHA-256 `919125922211e630f244b979010ba394fee2b23b80147aa98c38c23c8496d365`, builds SameBoy's open-source boot ROMs, and builds the headless oracle driver with color correction disabled.
- [ ] The oracle driver reproduces `dmg-acid2` on DMG against `reference-dmg.png`, `dmg-acid2` on CGB against `reference-cgb.png`, and `cgb-acid2` on CGB against `reference.png`, with 0 differing pixels out of 23040 in each comparison.
- [ ] `conformance/manifest.toml` lists the Blargg ROMs, both acid2 ROMs and their reference images, the Mooneye acceptance subset, the Mooneye mapper tests, and the SameSuite CGB subset, each with source, model, tier, result protocol, and SHA-256. Every fetched file matches its recorded checksum.
- [ ] The manifest classifies Mooneye results by the Fibonacci register protocol, acid2 results by reference-image comparison, and Blargg and SameSuite screen results by oracle framebuffer comparison, and it lists `channel_4_freq_change` and `channel_1_sweep_restart_2` as known oracle exceptions.
- [ ] `./dev conform --engine oracle` compares the oracle with itself and reports 100% identical results.
- [ ] The ROM-free unit-test harness runs under `./dev test` and includes at least one passing test that builds a synthetic cartridge header in memory.
- [ ] `./dev conform` against the Phase 0 `gb` writes `conformance/reports/phase-0.md` and `phase-0.json`, with zero conformance cases passing, and `gb` exits nonzero with a clear "not implemented" message for any ROM.
- [ ] No test is skipped or marked passing by a stub, and Blargg ROM binaries are not committed.

**Definition of Done**

Phase 0 is done when the repository builds, checks, tests, lints, and formats cleanly with Blood 0.0.23; the pinned oracle is built and matches all three acid2 reference images exactly; the manifest accounts for every suite in the table above and every fetched checksum matches; the oracle self-comparison is 100% identical; the ROM-free unit-test harness runs; and the Phase 0 scoreboard is committed and shows the honest zero baseline. The phase ends at milestone gate 0, where the scoreboard and the oracle verification are reviewed before Phase 1 starts.

### Phase 1: Cartridge Loader and MBCs

Phase 1 implements ROM loading and the cartridge mappers, before the CPU exists, and tests them through the bus interface and through synthetic images. It parses the cartridge header, selects ROM-only, MBC1, MBC2, MBC3 with RTC, or MBC5, and rejects unsupported mapper types with a clear error. It loads a `.zip` archive that contains exactly one `.gb` or `.gbc` image. The Mooneye mapper tests are wired into the runner, but they execute CPU code, so they remain pending until the CPU phase and are not counted as passes here.

**Validation Criteria**

- [ ] Header parsing reports title, CGB flag, cartridge type, ROM size, and RAM size for ROM-only, MBC1, MBC2, MBC3, and MBC5 images built by the unit tests.
- [ ] Unit tests cover MBC1 ROM and RAM banking, the MBC1 mode bit, and MBC1 multicart bank wiring; MBC2 ROM banking and 4-bit RAM; MBC3 ROM and RAM banking plus RTC latch behavior; and MBC5 9-bit ROM banking and RAM banking.
- [ ] RAM enable and disable are enforced for each mapper that has a RAM-enable register.
- [ ] A `.zip` containing one supported ROM loads to the same bytes as the bare ROM, and a zip with no ROM or with more than one ROM fails with a clear error.
- [ ] An unsupported cartridge type fails loudly and is not treated as ROM-only.
- [ ] `./dev check`, `./dev test`, `./dev lint`, and `./dev format` pass, and the phase scoreboard is written to `conformance/reports/phase-1.md`.

**Definition of Done**

Phase 1 is done when cartridges load from `.gb`, `.gbc`, and `.zip`, the five supported mapper families behave as specified in the unit tests, unsupported cartridges fail loudly, and the Phase 1 scoreboard is committed. The phase ends at milestone gate 1.

### Phase 2: SM83 CPU, Timer, Interrupts, and Blargg CPU Tests

Phase 2 implements the SM83 CPU, the timer, interrupt dispatch, OAM DMA as seen by the CPU, and the post-boot machine state, on top of the cartridge bus. It matches instruction results and T-cycle timing, including the halt bug. The gate is Blargg `cpu_instrs`, `instr_timing`, `mem_timing`, and `halt_bug`, plus the Mooneye acceptance tests for CPU instructions, timing, timer, interrupts, halt, boot registers, and OAM DMA, compared by the Mooneye protocol or against the oracle as the manifest specifies. The Mooneye mapper tests become runnable in this phase and are part of this gate.

**Validation Criteria**

- [ ] Unit tests cover the documented opcode map, flag results, CB-prefixed operations, and the cycle counts of representative instructions.
- [ ] The halt bug is reproduced by a unit test, and Blargg `halt_bug` matches the oracle framebuffer at its checkpoint.
- [ ] Blargg `cpu_instrs`, `instr_timing`, and `mem_timing` match the oracle framebuffer at their checkpoints.
- [ ] The Mooneye acceptance tests assigned to this phase report the Fibonacci pass signature, including the DMG-ABC boot register, hardware-I/O, and DIV tests, and the timer and interrupt timing tests.
- [ ] The Mooneye `emulator-only` MBC1, MBC2, and MBC5 tests report the Fibonacci pass signature.
- [ ] Illegal opcodes fail loudly rather than being treated as successful NOPs.
- [ ] `./dev check`, `./dev test`, `./dev lint`, and `./dev format` pass, and `conformance/reports/phase-2.md` records the results.

**Definition of Done**

Phase 2 is done when the CPU, timer, interrupts, and DMA timing pass the Blargg CPU and timing ROMs and the Mooneye tests assigned to this phase, mapper tests pass on the running CPU, and the Phase 2 scoreboard is committed. The phase ends at milestone gate 2.

### Phase 3: DMG PPU

Phase 3 implements the DMG pixel-processing unit: background, window, sprites, palettes, STAT, and LCD timing. The gate is a pixel-exact match of `dmg-acid2` against `reference-dmg.png`, the Mooneye PPU timing tests assigned to DMG, and oracle framebuffer checkpoints for DMG scenes exercised by the test ROMs.

**Validation Criteria**

- [ ] `dmg-acid2` run in DMG mode matches `reference-dmg.png` with 0 differing pixels out of 23040, using shade values `0x00`, `0x55`, `0xAA`, and `0xFF`.
- [ ] The Mooneye DMG PPU tests, including STAT interrupt timing, LYC, and LCD-on timing, report the Fibonacci pass signature.
- [ ] Unit tests cover sprite limits, 8×16 sprites, window line counting, and background-to-sprite priority.
- [ ] Headless framebuffer checkpoints for the DMG cases in this tier match the oracle.
- [ ] `./dev check`, `./dev test`, `./dev lint`, and `./dev format` pass, and `conformance/reports/phase-3.md` records the results.

**Definition of Done**

Phase 3 is done when DMG rendering is pixel-exact on `dmg-acid2`, the DMG PPU timing tests pass, oracle checkpoints match, and the Phase 3 scoreboard is committed. The phase ends at milestone gate 3.

### Phase 4: CGB Mode

Phase 4 implements CGB hardware: double-speed mode, VRAM and WRAM banking, GDMA and HDMA, CGB palettes and tile attributes, CGB priority, and DMG compatibility palettes. CGB mode targets revision E. The gate is a pixel-exact match of `cgb-acid2` against `reference.png`, a pixel-exact match of `dmg-acid2` on CGB against `reference-cgb.png`, the Mooneye CGB-E `misc` tests, and the SameSuite DMA, interrupt, and PPU tests.

**Validation Criteria**

- [ ] `cgb-acid2` matches `reference.png` with 0 differing pixels out of 23040, using the 5-bit expansion `(c << 3) | (c >> 2)`.
- [ ] `dmg-acid2` run on CGB matches `reference-cgb.png` with 0 differing pixels out of 23040.
- [ ] Double-speed mode, VBK, SVBK, GDMA, and HDMA are covered by unit tests, and the SameSuite DMA tests match the oracle framebuffer at their checkpoints.
- [ ] The Mooneye CGB-E `misc` tests report the Fibonacci pass signature, including `boot_div-cgbABCDE`. `boot_div-cgb0` is excluded as a CGB revision 0 boot test.
- [ ] The SameSuite PPU and interrupt tests assigned to this phase match the oracle framebuffer at their checkpoints.
- [ ] `./dev check`, `./dev test`, `./dev lint`, and `./dev format` pass, and `conformance/reports/phase-4.md` records the results.

**Definition of Done**

Phase 4 is done when CGB rendering is pixel-exact on both acid2 CGB references, CGB banking, speed switching, and VRAM DMA pass their tests, and the Phase 4 scoreboard is committed. The phase ends at milestone gate 4.

### Phase 5: Four-Channel APU and Audio Verification

Phase 5 implements the four audio channels, the frame sequencer, stereo mixing, and sample capture. The gate is Blargg `dmg_sound` and `cgb_sound`, compared against the oracle framebuffer at their checkpoints, and the SameSuite APU tests, compared the same way except for the two known oracle exceptions, which are reported separately. Audio captures are compared with the oracle for a fixed input and a fixed number of frames.

**Validation Criteria**

- [ ] Unit tests cover length counters, envelopes, sweep, wave RAM access, the noise LFSR, DAC enable, and NR51 routing.
- [ ] Blargg `dmg_sound` and its single-test ROMs match the oracle framebuffer at their checkpoints.
- [ ] Blargg `cgb_sound` and its single-test ROMs match the oracle framebuffer at their checkpoints.
- [ ] The SameSuite APU tests match the oracle framebuffer, except `channel_4_freq_change` and `channel_1_sweep_restart_2`, which are listed as known oracle exceptions and reported without being treated as passes.
- [ ] A headless audio capture of a fixed test ROM matches the oracle capture within the tolerance recorded in the manifest, and the comparison fails if audio output is silent when the oracle is not.
- [ ] `./dev check`, `./dev test`, `./dev lint`, and `./dev format` pass, and `conformance/reports/phase-5.md` records the results.

**Definition of Done**

Phase 5 is done when the APU passes the Blargg sound ROMs and the SameSuite APU tests that the oracle itself passes, audio captures agree with the oracle, and the Phase 5 scoreboard is committed. The phase ends at milestone gate 5.

### Phase 6: Battery Saves, Versioned Save States, and Rewind

Phase 6 implements battery saves, save states, and rewind. Cartridge RAM and MBC3 RTC data are written atomically to `.sav`. Save states use a versioned `.bgb` container. Rewind keeps a bounded ring buffer of recent states. The gate is round-trip equality: saving and loading restores the machine so that subsequent frames and audio match an uninterrupted run.

**Validation Criteria**

- [ ] A battery-backed cartridge writes a `.sav` file by temporary file plus rename, and a reload restores RAM and, for MBC3, RTC state.
- [ ] An interrupted save cannot replace a good `.sav` with a truncated file, shown by a unit test that fails the write before the rename.
- [ ] A versioned `.bgb` save state round-trips CPU, bus, mapper, PPU, APU, timer, and RTC state, and an unknown version is rejected with a clear error.
- [ ] After loading a state, the next frames match the frames produced by continuing without the save and load.
- [ ] Rewind restores an earlier frame from the ring buffer, and the buffer stays within its configured bound.
- [ ] `./dev check`, `./dev test`, `./dev lint`, and `./dev format` pass, and `conformance/reports/phase-6.md` records the results.

**Definition of Done**

Phase 6 is done when atomic battery saves, versioned save states, and bounded rewind round-trip correctly, earlier conformance gates still pass, and the Phase 6 scoreboard is committed. The phase ends at milestone gate 6.

### Phase 7: SDL3 Desktop Front End

Phase 7 implements the shippable SDL3 desktop front end on SDL 3.4.22. It provides a resizable window, fullscreen, integer and aspect-preserving scaling, drag-and-drop and an Open dialog, keyboard and gamepad input, remapping through `controls.json`, and audio playback through a bounded queue. The emulation core remains free of SDL calls.

**Validation Criteria**

- [ ] `gb <rom>` opens a window and displays frames, and the window can be resized and switched to fullscreen and back.
- [ ] Integer scaling and aspect-preserving scaling both keep the 160×144 image undistorted, and the selected mode is applied after a resize.
- [ ] A ROM can be opened by drag-and-drop and by the Open dialog, including a `.zip` ROM.
- [ ] Keyboard and gamepad input reach the joypad, and `controls.json` remaps those inputs.
- [ ] Audio plays through SDL3, and the audio queue stays bounded when the window is stalled.
- [ ] Headless conformance from earlier phases still passes, and `conformance/reports/phase-7.md` records the results.

**Definition of Done**

Phase 7 is done when the SDL3 front end supports windowing, fullscreen, both scaling modes, drag-and-drop, the Open dialog, gamepads, `controls.json`, and bounded audio, the core is still deterministic and headless-capable, and the Phase 7 scoreboard is committed. The phase ends at milestone gate 7.

### Phase 8: MCP Server, Determinism, Memory Stability, and Release Polish

Phase 8 implements the MCP server for headless observation and control, then finishes determinism, memory stability, and release polish. An MCP client can load a ROM, reset, step frames or instructions, set buttons, read memory, capture a screenshot or audio, and save or load state. The same ROM, model, and input script produce identical framebuffers and audio across repeated runs. A long headless run keeps resident memory stable. The README documents how to build, run, and validate `gb`.

**Validation Criteria**

- [ ] `gb --mcp` speaks MCP on standard input and output and exposes load, reset, step, input, memory read, screenshot, audio capture, and save-state tools.
- [ ] An MCP screenshot of `dmg-acid2` and of `cgb-acid2` matches the corresponding reference image pixel for pixel.
- [ ] Two headless runs with the same ROM, model, and input script produce identical framebuffers and identical audio captures.
- [ ] A long headless run shows no unbounded growth in resident memory, and the rewind buffer and audio queue stay within their bounds.
- [ ] All earlier conformance gates still pass, and `conformance/reports/phase-8.md` records the full scoreboard.
- [ ] The README documents building with Blood 0.0.23, running the desktop and headless modes, starting the MCP server, and running `./dev oracle` and `./dev conform`.
- [ ] `./dev check`, `./dev test`, `./dev lint`, and `./dev format` pass, and the delivered code contains no stubs.

**Definition of Done**

Phase 8 is done when the MCP server can observe and control a deterministic headless machine, screenshots taken through it match the acid2 references, memory stays stable, the full conformance scoreboard is committed, and the README describes the finished emulator. The phase ends at milestone gate 8.

## Final Validation Checklist

- [ ] Blood 0.0.25 is pinned, and `./dev check`, `./dev test`, `./dev lint`, and `./dev format` are clean.
- [ ] The SameBoy 1.0.5 oracle is built from the pinned source with color correction disabled, and it matches `reference-dmg.png`, `reference-cgb.png` for `dmg-acid2` on CGB, and the `cgb-acid2` `reference.png`.
- [ ] Every manifest entry is fetched or built and matches its SHA-256, and Blargg ROM binaries are not committed.
- [ ] `dmg-acid2` and `cgb-acid2` match their reference images pixel for pixel in the emulator.
- [ ] Blargg `cpu_instrs`, `instr_timing`, `mem_timing`, `halt_bug`, `dmg_sound`, and `cgb_sound` match the oracle at their checkpoints.
- [ ] The Mooneye acceptance subset and mapper tests report the Fibonacci pass signature.
- [ ] The SameSuite CGB subset matches the oracle, with the two known oracle exceptions reported separately.
- [ ] ROM-only, MBC1, MBC2, MBC3 with RTC, and MBC5 cartridges run, and `.zip` loading accepts exactly one ROM.
- [ ] Battery `.sav` writes are atomic, `.bgb` save states are versioned, and rewind is bounded.
- [ ] The SDL3 front end supports resizing, fullscreen, integer and aspect scaling, drag-and-drop, the Open dialog, gamepads, `controls.json`, and a bounded audio queue.
- [ ] The MCP server can load, step, control input, inspect memory, and capture screenshots, and repeated runs are deterministic.
- [ ] The code contains no stubs, placeholders, or skipped tests, and unimplemented behavior fails loudly.
- [ ] Each phase scoreboard `conformance/reports/phase-N.md` is committed, and the README documents how to build, run, and validate `gb`.
