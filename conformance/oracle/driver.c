/* Headless SameBoy 1.0.5 oracle driver.
 * Color correction is disabled. DMG uses the grey palette
 * (0x00, 0x55, 0xAA, 0xFF). Output is raw 160x144 RGB.
 */
#include <Core/gb.h>
#include <Core/random.h>

#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { SCREEN_W = 160, SCREEN_H = 144, SCREEN_PIXELS = SCREEN_W * SCREEN_H };

static uint32_t pixels[SCREEN_PIXELS];
static char boot_dir[4096];
static uint8_t serial_shift;
static unsigned serial_bits;
static uint8_t serial_bytes[4096];
static unsigned serial_len;

static uint32_t rgb_encode(GB_gameboy_t *gb, uint8_t r, uint8_t g, uint8_t b)
{
    (void)gb;
    return ((uint32_t)r << 16) | ((uint32_t)g << 8) | (uint32_t)b;
}

static void sample_callback(GB_gameboy_t *gb, GB_sample_t *sample)
{
    (void)gb;
    (void)sample;
}

static void log_callback(GB_gameboy_t *gb, const char *string, GB_log_attributes_t attributes)
{
    (void)gb;
    (void)attributes;
    /* Keep oracle runs quiet; the runner records structured results. */
    (void)string;
}

static void serial_start(GB_gameboy_t *gb, bool bit)
{
    (void)gb;
    serial_shift = (uint8_t)((serial_shift << 1) | (bit ? 1 : 0));
    serial_bits++;
    if (serial_bits == 8) {
        if (serial_len < sizeof(serial_bytes)) {
            serial_bytes[serial_len++] = serial_shift;
        }
        serial_bits = 0;
        serial_shift = 0;
    }
}

static bool serial_end(GB_gameboy_t *gb)
{
    (void)gb;
    return true;
}

static void load_boot_rom(GB_gameboy_t *gb, GB_boot_rom_t type)
{
    static const char *const names[] = {
        [GB_BOOT_ROM_DMG_0] = "dmg_boot.bin",
        [GB_BOOT_ROM_DMG] = "dmg_boot.bin",
        [GB_BOOT_ROM_MGB] = "mgb_boot.bin",
        [GB_BOOT_ROM_SGB] = "sgb_boot.bin",
        [GB_BOOT_ROM_SGB2] = "sgb2_boot.bin",
        [GB_BOOT_ROM_CGB_0] = "cgb0_boot.bin",
        [GB_BOOT_ROM_CGB] = "cgb_boot.bin",
        [GB_BOOT_ROM_CGB_E] = "cgb_boot.bin",
        [GB_BOOT_ROM_AGB_0] = "agb_boot.bin",
        [GB_BOOT_ROM_AGB] = "agb_boot.bin",
    };
    char path[4200];
    snprintf(path, sizeof(path), "%s/%s", boot_dir, names[type]);
    if (GB_load_boot_rom(gb, path)) {
        fprintf(stderr, "failed to load boot ROM from '%s'\n", path);
        exit(1);
    }
}

static void usage(const char *argv0)
{
    fprintf(stderr,
            "usage: %s --model dmg|cgb --rom PATH --frames N --boot-roms DIR --out-rgb PATH\n"
            "          [--out-json PATH] [--out-audio PATH]\n",
            argv0);
}

int main(int argc, char **argv)
{
    const char *model_s = NULL;
    const char *rom = NULL;
    const char *out_rgb = NULL;
    const char *out_json = NULL;
    const char *out_audio = NULL;
    unsigned frames = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--model") == 0 && i + 1 < argc) {
            model_s = argv[++i];
        } else if (strcmp(argv[i], "--rom") == 0 && i + 1 < argc) {
            rom = argv[++i];
        } else if (strcmp(argv[i], "--frames") == 0 && i + 1 < argc) {
            frames = (unsigned)strtoul(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--boot-roms") == 0 && i + 1 < argc) {
            strncpy(boot_dir, argv[++i], sizeof(boot_dir) - 1);
        } else if (strcmp(argv[i], "--out-rgb") == 0 && i + 1 < argc) {
            out_rgb = argv[++i];
        } else if (strcmp(argv[i], "--out-json") == 0 && i + 1 < argc) {
            out_json = argv[++i];
        } else if (strcmp(argv[i], "--out-audio") == 0 && i + 1 < argc) {
            out_audio = argv[++i];
        } else {
            usage(argv[0]);
            return 1;
        }
    }

    if (!model_s || !rom || !out_rgb || !boot_dir[0] || frames == 0) {
        usage(argv[0]);
        return 1;
    }

    GB_model_t model;
    if (strcmp(model_s, "dmg") == 0) {
        model = GB_MODEL_DMG_B;
    } else if (strcmp(model_s, "cgb") == 0) {
        model = GB_MODEL_CGB_E;
    } else {
        fprintf(stderr, "model must be dmg or cgb\n");
        return 1;
    }

    GB_random_set_enabled(false);

    GB_gameboy_t gb;
    GB_init(&gb, model);
    GB_set_boot_rom_load_callback(&gb, load_boot_rom);
    GB_set_pixels_output(&gb, pixels);
    GB_set_rgb_encode_callback(&gb, rgb_encode);
    GB_set_log_callback(&gb, log_callback);
    GB_set_color_correction_mode(&gb, GB_COLOR_CORRECTION_DISABLED);
    GB_set_palette(&gb, &GB_PALETTE_GREY);
    GB_set_rtc_mode(&gb, GB_RTC_MODE_ACCURATE);
    GB_set_serial_transfer_bit_start_callback(&gb, serial_start);
    GB_set_serial_transfer_bit_end_callback(&gb, serial_end);
    GB_set_sample_rate(&gb, 48000);
    GB_apu_set_sample_callback(&gb, sample_callback);
    GB_set_highpass_filter_mode(&gb, GB_HIGHPASS_OFF);

    if (out_audio) {
        if (GB_start_audio_recording(&gb, out_audio, GB_AUDIO_FORMAT_RAW)) {
            fprintf(stderr, "failed to start audio capture '%s'\n", out_audio);
            GB_free(&gb);
            return 1;
        }
    }

    if (GB_load_rom(&gb, rom)) {
        fprintf(stderr, "failed to load ROM '%s': %s\n", rom, strerror(errno));
        GB_free(&gb);
        return 1;
    }

    for (unsigned i = 0; i < frames; i++) {
        GB_run_frame(&gb);
    }

    if (out_audio) {
        GB_stop_audio_recording(&gb);
    }

    FILE *rgb = fopen(out_rgb, "wb");
    if (!rgb) {
        fprintf(stderr, "failed to write '%s': %s\n", out_rgb, strerror(errno));
        GB_free(&gb);
        return 1;
    }
    for (unsigned i = 0; i < SCREEN_PIXELS; i++) {
        uint32_t p = pixels[i];
        unsigned char triple[3] = {
            (unsigned char)((p >> 16) & 0xff),
            (unsigned char)((p >> 8) & 0xff),
            (unsigned char)(p & 0xff),
        };
        if (fwrite(triple, 1, 3, rgb) != 3) {
            fprintf(stderr, "short write to '%s'\n", out_rgb);
            fclose(rgb);
            GB_free(&gb);
            return 1;
        }
    }
    fclose(rgb);

    if (out_json) {
        GB_registers_t *r = GB_get_registers(&gb);
        FILE *js = fopen(out_json, "w");
        if (!js) {
            fprintf(stderr, "failed to write '%s': %s\n", out_json, strerror(errno));
            GB_free(&gb);
            return 1;
        }
        fprintf(js,
                "{\"a\":%u,\"f\":%u,\"b\":%u,\"c\":%u,\"d\":%u,\"e\":%u,\"h\":%u,\"l\":%u,"
                "\"sp\":%u,\"pc\":%u,\"serial\":[",
                r->a, r->f, r->b, r->c, r->d, r->e, r->h, r->l, r->sp, r->pc);
        for (unsigned i = 0; i < serial_len; i++) {
            fprintf(js, "%s%u", i ? "," : "", serial_bytes[i]);
        }
        fprintf(js, "]}\n");
        fclose(js);
    }

    GB_free(&gb);
    return 0;
}
