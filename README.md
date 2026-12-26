# gb.blood

*A Game Boy and Game Boy Color (DMG/CGB) emulator written in Blood*

gb.blood is a Game Boy and Game Boy Color emulator written in Blood 0.0.23. It ships as `gb`, with an SDL3 desktop front end and a headless MCP server for observation and control.

## Spec-first conformance

The emulator is built against hardware test ROMs and a reference oracle from the start. Before any emulator code is written, the project sets up its validation system:

- **Reference oracle.** SameBoy 1.0.5, driven headlessly with color correction disabled, is the authority for framebuffer and audio checkpoints.
- **Hardware test ROMs.** Blargg's CPU, timing, halt, and sound tests; `dmg-acid2` and `cgb-acid2` against their published reference images; the Mooneye acceptance and mapper tests; and the SameSuite CGB tests.
- **Tiered scoreboard.** Each phase adds the tests for the hardware it implements, and a case counts only after the oracle or the reference image confirms the expected result.

Development is milestone-gated. Each phase ends with a committed scoreboard, so progress can be reviewed and work can pause or continue cleanly between phases.

## Development plan

The full plan, including architecture, phases, validation criteria, and definitions of done, is in [DEV_PLAN.md](DEV_PLAN.md).

## Phase 0 workflow

Blood 0.0.23 is pinned in `package.blood` and installed by `tools/install-blood.sh`. The `./dev` driver runs the same gates locally:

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

`gb --version` prints the version. Loading any ROM exits nonzero with `emulator not implemented yet`. The Phase 0 scoreboard is `conformance/reports/phase-0.md`.
