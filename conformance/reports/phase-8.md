# Phase 8 scoreboard

Phase 8 implements the MCP server for headless observation and control,
then finishes determinism, memory stability, and release polish. An MCP
client can load a ROM, reset, step frames or instructions, set buttons,
read memory, capture a screenshot or audio, and save or load state.
Earlier CPU, cartridge, PPU, CGB, APU, save, and SDL3 gates remain
required. Known SameSuite oracle exceptions stay reported separately
and are not treated as passes. CGB mode targets revision E, matching
the SameBoy oracle. `boot_div-cgb0` stays excluded.

- Cases: 203
- Passing: 201
- Failing: 2
- Phase 2 required: 86/86
- Phase 3 required: 99/99
- Phase 4 required: 112/112
- Phase 5 required: 199/199
- Phase 6 required: 199/199
- Phase 7 required: 199/199
- Phase 8 required: 199/199
- Known oracle exceptions (reported separately): samesuite/apu/channel_1/channel_1_sweep_restart_2 (fail: 3729 differing pixels), samesuite/apu/channel_4/channel_4_freq_change (fail: 1053 differing pixels)
- Audio: rms 209.720 / 250.000, max_abs 10008 / 11000
- Save/load round-trip: frames and audio match an uninterrupted run
- Unknown `.bgb` version: rejected
- Rewind: restored the earlier frame from the ring buffer
- SDL3 desktop: window, fullscreen, both scaling modes, drop, Open dialog, keyboard, gamepad, controls.json, bounded audio
- MCP: load, reset, step, input, memory read, screenshot, audio capture, save-state, rewind
- MCP acid2: dmg-acid2 and cgb-acid2 match the reference images
- Determinism: identical framebuffers and audio across repeated headless runs
- Memory: RSS growth 1600 KiB after warmup; rewind 120/120
- Audio memory: RSS growth 13696 KiB after warmup; capture 7715036 bytes; rewind 120/120

| Case | Suite | Tier | Model | Protocol | Status |
| --- | --- | --- | --- | --- | --- |
| `acid2/dmg-acid2-dmg` | acid2 | dmg-ppu | dmg | reference-image | pass |
| `acid2/dmg-acid2-cgb` | acid2 | cgb | cgb | reference-image | pass |
| `acid2/cgb-acid2-cgb` | acid2 | cgb | cgb | reference-image | pass |
| `blargg/cpu_instrs` | blargg | cpu | dmg | oracle-framebuffer | pass |
| `blargg/instr_timing` | blargg | cpu | dmg | oracle-framebuffer | pass |
| `blargg/mem_timing` | blargg | cpu | dmg | oracle-framebuffer | pass |
| `blargg/halt_bug` | blargg | cpu | dmg | oracle-framebuffer | pass |
| `blargg/oam_bug` | blargg | cpu | dmg | oracle-framebuffer | pass |
| `blargg/interrupt_time` | blargg | cpu | cgb | oracle-framebuffer | pass |
| `blargg/dmg_sound` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/cgb_sound` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/dmg_sound/01-registers` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/02-len ctr` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/03-trigger` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/04-sweep` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/05-sweep details` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/06-overflow on trigger` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/07-len sweep period sync` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/08-len ctr during power` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/09-wave read while on` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/10-wave trigger while on` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/11-regs after power` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/dmg_sound/12-wave write while on` | blargg | apu | dmg | oracle-framebuffer | pass |
| `blargg/cgb_sound/01-registers` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/02-len ctr` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/03-trigger` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/04-sweep` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/05-sweep details` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/06-overflow on trigger` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/07-len sweep period sync` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/08-len ctr during power` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/09-wave read while on` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/10-wave trigger while on` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/11-regs after power` | blargg | apu | cgb | oracle-framebuffer | pass |
| `blargg/cgb_sound/12-wave` | blargg | apu | cgb | oracle-framebuffer | pass |
| `mooneye/acceptance/add_sp_e_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/bits/mem_oam` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/bits/reg_f` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/bits/unused_hwio-GS` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/boot_div-dmgABCmgb` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/boot_hwio-dmgABCmgb` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/boot_regs-dmgABC` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/call_cc_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/call_cc_timing2` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/call_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/call_timing2` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/di_timing-GS` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/div_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/ei_sequence` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/ei_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/halt_ime0_ei` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/halt_ime0_nointr_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/halt_ime1_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/halt_ime1_timing2-GS` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/if_ie_registers` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/instr/daa` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/interrupts/ie_push` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/intr_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/jp_cc_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/jp_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/ld_hl_sp_e_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/oam_dma/basic` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/oam_dma/reg_read` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/oam_dma/sources-GS` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/oam_dma_restart` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/oam_dma_start` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/oam_dma_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/pop_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/hblank_ly_scx_timing-GS` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/intr_1_2_timing-GS` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/intr_2_0_timing` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/intr_2_mode0_timing` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/intr_2_mode0_timing_sprites` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/intr_2_mode3_timing` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/intr_2_oam_ok_timing` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/lcdon_timing-GS` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/lcdon_write_timing-GS` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/stat_irq_blocking` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/stat_lyc_onoff` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/ppu/vblank_stat_intr-GS` | mooneye | dmg-ppu | dmg | fibonacci | pass |
| `mooneye/acceptance/push_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/rapid_di_ei` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/ret_cc_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/ret_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/reti_intr_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/reti_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/rst_timing` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/serial/boot_sclk_align-dmgABCmgb` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/div_write` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/rapid_toggle` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tim00` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tim00_div_trigger` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tim01` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tim01_div_trigger` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tim10` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tim10_div_trigger` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tim11` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tim11_div_trigger` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tima_reload` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tima_write_reloading` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/acceptance/timer/tma_write_reloading` | mooneye | cpu | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/bits_bank1` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/bits_bank2` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/bits_mode` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/bits_ramg` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/multicart_rom_8Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/ram_256kb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/ram_64kb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/rom_16Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/rom_1Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/rom_2Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/rom_4Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/rom_512kb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc1/rom_8Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc2/bits_ramg` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc2/bits_romb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc2/bits_unused` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc2/ram` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc2/rom_1Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc2/rom_2Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc2/rom_512kb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc5/rom_16Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc5/rom_1Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc5/rom_2Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc5/rom_32Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc5/rom_4Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc5/rom_512kb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc5/rom_64Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/emulator-only/mbc5/rom_8Mb` | mooneye | cartridge | dmg | fibonacci | pass |
| `mooneye/misc/bits/unused_hwio-C` | mooneye | cgb | cgb | fibonacci | pass |
| `mooneye/misc/boot_div-cgbABCDE` | mooneye | cgb | cgb | fibonacci | pass |
| `mooneye/misc/boot_hwio-C` | mooneye | cgb | cgb | fibonacci | pass |
| `mooneye/misc/boot_regs-cgb` | mooneye | cgb | cgb | fibonacci | pass |
| `mooneye/misc/ppu/vblank_stat_intr-C` | mooneye | dmg-ppu | cgb | fibonacci | pass |
| `samesuite/apu/channel_1/channel_1_align` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_align_cpu` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_duty` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_duty_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_freq_change` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_freq_change_timing-cgbDE` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_nrx2_glitch` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_nrx2_speed_change` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_restart` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_restart_nrx2_glitch` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_stop_div` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_stop_restart` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_sweep` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_sweep_restart` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_sweep_restart_2` | samesuite | apu | cgb | oracle-framebuffer | fail (oracle exception) |
| `samesuite/apu/channel_1/channel_1_volume` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_1/channel_1_volume_div` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_align` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_align_cpu` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_duty` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_duty_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_freq_change` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_nrx2_glitch` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_nrx2_speed_change` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_restart` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_restart_nrx2_glitch` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_stop_div` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_stop_restart` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_volume` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_2/channel_2_volume_div` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_and_glitch` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_first_sample` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_freq_change_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_restart_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_restart_during_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_restart_stop_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_shift_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_shift_skip_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_stop_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_stop_div` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_wave_ram_dac_on_rw` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_wave_ram_locked_write` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_3/channel_3_wave_ram_sync` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_align` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_delay` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_equivalent_frequencies` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_freq_change` | samesuite | apu | cgb | oracle-framebuffer | fail (oracle exception) |
| `samesuite/apu/channel_4/channel_4_frequency_alignment` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_lfsr` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_lfsr15` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_lfsr_15_7` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_lfsr_7_15` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_lfsr_restart` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_lfsr_restart_fast` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/channel_4/channel_4_volume_div` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/div_trigger_volume_10` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/div_write_trigger` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/div_write_trigger_10` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/div_write_trigger_volume` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/apu/div_write_trigger_volume_10` | samesuite | apu | cgb | oracle-framebuffer | pass |
| `samesuite/dma/gbc_dma_cont` | samesuite | cgb | cgb | oracle-framebuffer | pass |
| `samesuite/dma/gdma_addr_mask` | samesuite | cgb | cgb | oracle-framebuffer | pass |
| `samesuite/dma/hdma_lcd_off` | samesuite | cgb | cgb | oracle-framebuffer | pass |
| `samesuite/dma/hdma_mode0` | samesuite | cgb | cgb | oracle-framebuffer | pass |
| `samesuite/interrupt/ei_delay_halt` | samesuite | cgb | cgb | oracle-framebuffer | pass |
| `samesuite/ppu/blocking_bgpi_increase` | samesuite | cgb | cgb | oracle-framebuffer | pass |
