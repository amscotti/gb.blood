/* Thin SDL3 host for the gb.blood desktop front end. The emulation core never calls SDL. */
#include <SDL3/SDL.h>
#include <SDL3/SDL_dialog.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum {
    GB_EV_NONE = 0,
    GB_EV_QUIT = 1,
    GB_EV_RESIZE = 2,
    GB_EV_DROP = 3,
    GB_EV_DIALOG = 4,
    GB_EV_KEY = 5
};

enum {
    GB_SCALE_INTEGER = 0,
    GB_SCALE_ASPECT = 1
};

static SDL_Window *g_window = NULL;
static SDL_Renderer *g_renderer = NULL;
static SDL_Texture *g_texture = NULL;
static SDL_AudioStream *g_audio = NULL;
static SDL_Gamepad *g_gamepad = NULL;
static SDL_Joystick *g_virtual_joy = NULL;
static SDL_JoystickID g_virtual_id = 0;
static int g_scale_mode = GB_SCALE_INTEGER;
static int g_event_kind = GB_EV_NONE;
static int g_event_key = 0;
static int g_event_down = 0;
static char g_event_path[4096];
static char g_drop_hold[4096];
static char g_dialog_path[4096];
static SDL_AtomicInt g_dialog_ready;
static int g_inited = 0;
static Uint8 g_keys[SDL_SCANCODE_COUNT];
static Uint64 g_next_frame_ns = 0;
static const int AUDIO_BOUND = 48000; /* 250 ms of 48 kHz stereo s16 */

static void apply_scale(void) {
    if (!g_renderer) {
        return;
    }
    SDL_RendererLogicalPresentation mode = (g_scale_mode == GB_SCALE_INTEGER)
        ? SDL_LOGICAL_PRESENTATION_INTEGER_SCALE
        : SDL_LOGICAL_PRESENTATION_LETTERBOX;
    SDL_SetRenderLogicalPresentation(g_renderer, 160, 144, mode);
}

static void copy_path(char *dst, size_t dst_n, const char *src) {
    if (!src) {
        dst[0] = 0;
        return;
    }
    snprintf(dst, dst_n, "%s", src);
}

int gb_sdl_init(void) {
    if (g_inited) {
        return 0;
    }
    SDL_SetAppMetadata("gb.blood", "0.0.0", "com.github.amscotti.gb.blood");
    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_GAMEPAD)) {
        return -1;
    }
    memset(g_keys, 0, sizeof(g_keys));
    g_event_kind = GB_EV_NONE;
    g_event_key = 0;
    g_event_down = 0;
    g_event_path[0] = 0;
    g_dialog_path[0] = 0;
    SDL_SetAtomicInt(&g_dialog_ready, 0);
    g_scale_mode = GB_SCALE_INTEGER;
    g_next_frame_ns = 0;
    g_inited = 1;
    return 0;
}

void gb_sdl_quit(void) {
    if (g_audio) {
        SDL_DestroyAudioStream(g_audio);
        g_audio = NULL;
    }
    if (g_gamepad) {
        SDL_CloseGamepad(g_gamepad);
        g_gamepad = NULL;
    }
    if (g_virtual_joy) {
        SDL_CloseJoystick(g_virtual_joy);
        g_virtual_joy = NULL;
    }
    if (g_virtual_id) {
        SDL_DetachVirtualJoystick(g_virtual_id);
        g_virtual_id = 0;
    }
    if (g_texture) {
        SDL_DestroyTexture(g_texture);
        g_texture = NULL;
    }
    if (g_renderer) {
        SDL_DestroyRenderer(g_renderer);
        g_renderer = NULL;
    }
    if (g_window) {
        SDL_DestroyWindow(g_window);
        g_window = NULL;
    }
    memset(g_keys, 0, sizeof(g_keys));
    g_event_kind = GB_EV_NONE;
    g_event_key = 0;
    g_event_down = 0;
    g_event_path[0] = 0;
    g_dialog_path[0] = 0;
    SDL_SetAtomicInt(&g_dialog_ready, 0);
    g_scale_mode = GB_SCALE_INTEGER;
    g_next_frame_ns = 0;
    if (g_inited) {
        SDL_Quit();
        g_inited = 0;
    }
}

int gb_sdl_version(void) {
    return SDL_GetVersion();
}

int gb_sdl_open_window(int width, int height, int fullscreen) {
    SDL_WindowFlags flags = SDL_WINDOW_RESIZABLE;
    if (fullscreen) {
        flags |= SDL_WINDOW_FULLSCREEN;
    }
    g_window = SDL_CreateWindow("gb.blood", width, height, flags);
    if (!g_window) {
        return -1;
    }
    g_renderer = SDL_CreateRenderer(g_window, NULL);
    if (!g_renderer) {
        return -1;
    }
    SDL_SetRenderVSync(g_renderer, 0);
    g_texture = SDL_CreateTexture(
        g_renderer,
        SDL_PIXELFORMAT_RGB24,
        SDL_TEXTUREACCESS_STREAMING,
        160,
        144
    );
    if (!g_texture) {
        return -1;
    }
    SDL_SetTextureScaleMode(g_texture, SDL_SCALEMODE_NEAREST);
    apply_scale();
    SDL_StartTextInput(g_window);
    return 0;
}

int gb_sdl_set_fullscreen(int on) {
    if (!g_window) {
        return -1;
    }
    if (!SDL_SetWindowFullscreen(g_window, on != 0)) {
        return -1;
    }
    SDL_SyncWindow(g_window);
    apply_scale();
    return 0;
}

int gb_sdl_is_fullscreen(void) {
    if (!g_window) {
        return 0;
    }
    return (SDL_GetWindowFlags(g_window) & SDL_WINDOW_FULLSCREEN) ? 1 : 0;
}

int gb_sdl_set_size(int width, int height) {
    if (!g_window) {
        return -1;
    }
    if (!SDL_SetWindowSize(g_window, width, height)) {
        return -1;
    }
    SDL_SyncWindow(g_window);
    apply_scale();
    return 0;
}

int gb_sdl_window_w(void) {
    int w = 0;
    int h = 0;
    if (g_window) {
        SDL_GetWindowSize(g_window, &w, &h);
    }
    return w;
}

int gb_sdl_window_h(void) {
    int w = 0;
    int h = 0;
    if (g_window) {
        SDL_GetWindowSize(g_window, &w, &h);
    }
    return h;
}

int gb_sdl_set_scale_mode(int mode) {
    g_scale_mode = mode == GB_SCALE_ASPECT ? GB_SCALE_ASPECT : GB_SCALE_INTEGER;
    apply_scale();
    return g_scale_mode;
}

int gb_sdl_scale_mode(void) {
    return g_scale_mode;
}

static int draw_frame(const uint8_t *rgb, size_t n) {
    if (!g_renderer || !g_texture || !rgb || n < 160u * 144u * 3u) {
        return -1;
    }
    apply_scale();
    if (!SDL_UpdateTexture(g_texture, NULL, rgb, 160 * 3)) {
        return -1;
    }
    SDL_SetRenderDrawColor(g_renderer, 0, 0, 0, 255);
    SDL_RenderClear(g_renderer);
    if (!SDL_RenderTexture(g_renderer, g_texture, NULL, NULL)) {
        return -1;
    }
    return 0;
}

int gb_sdl_present_rgb(const uint8_t *rgb, size_t n) {
    if (draw_frame(rgb, n) != 0) {
        return -1;
    }
    SDL_RenderPresent(g_renderer);
    return 0;
}

int gb_sdl_dest_x(void) {
    SDL_FRect rect;
    if (!g_renderer || !SDL_GetRenderLogicalPresentationRect(g_renderer, &rect)) {
        return 0;
    }
    return (int)rect.x;
}

int gb_sdl_dest_y(void) {
    SDL_FRect rect;
    if (!g_renderer || !SDL_GetRenderLogicalPresentationRect(g_renderer, &rect)) {
        return 0;
    }
    return (int)rect.y;
}

int gb_sdl_dest_w(void) {
    SDL_FRect rect;
    if (!g_renderer || !SDL_GetRenderLogicalPresentationRect(g_renderer, &rect)) {
        return 0;
    }
    return (int)rect.w;
}

int gb_sdl_dest_h(void) {
    SDL_FRect rect;
    if (!g_renderer || !SDL_GetRenderLogicalPresentationRect(g_renderer, &rect)) {
        return 0;
    }
    return (int)rect.h;
}

int gb_sdl_present_w(void) {
    int w = 0;
    int h = 0;
    if (g_renderer) {
        SDL_GetCurrentRenderOutputSize(g_renderer, &w, &h);
    }
    return w;
}

int gb_sdl_present_h(void) {
    int w = 0;
    int h = 0;
    if (g_renderer) {
        SDL_GetCurrentRenderOutputSize(g_renderer, &w, &h);
    }
    return h;
}

int gb_sdl_read_present(uint8_t *out, size_t n, int *out_w, int *out_h);

int gb_sdl_read_present_bytes(uint8_t *out, size_t n) {
    return gb_sdl_read_present(out, n, NULL, NULL);
}

int gb_sdl_read_present(uint8_t *out, size_t n, int *out_w, int *out_h) {
    SDL_Surface *surf;
    int w = 0;
    int h = 0;
    if (!g_renderer || !out) {
        return -1;
    }
    SDL_GetCurrentRenderOutputSize(g_renderer, &w, &h);
    if (out_w) {
        *out_w = w;
    }
    if (out_h) {
        *out_h = h;
    }
    if (n < (size_t)w * (size_t)h * 3u) {
        return -1;
    }
    surf = SDL_RenderReadPixels(g_renderer, NULL);
    if (!surf) {
        return -1;
    }
    SDL_Surface *rgb = SDL_ConvertSurface(surf, SDL_PIXELFORMAT_RGB24);
    SDL_DestroySurface(surf);
    if (!rgb) {
        return -1;
    }
    for (int y = 0; y < h; y++) {
        memcpy(out + (size_t)y * (size_t)w * 3u, (uint8_t *)rgb->pixels + y * rgb->pitch, (size_t)w * 3u);
    }
    SDL_DestroySurface(rgb);
    return 0;
}

int gb_sdl_present_read(const uint8_t *rgb, size_t n, uint8_t *out, size_t out_n) {
    SDL_Surface *surf;
    SDL_Surface *converted;
    int w = 0;
    int h = 0;
    if (!g_renderer || !out) {
        return -1;
    }
    if (draw_frame(rgb, n) != 0) {
        return -1;
    }
    SDL_GetCurrentRenderOutputSize(g_renderer, &w, &h);
    if (w <= 0 || h <= 0 || out_n < (size_t)w * (size_t)h * 3u) {
        return -1;
    }
    surf = SDL_RenderReadPixels(g_renderer, NULL);
    if (!surf) {
        return -1;
    }
    converted = SDL_ConvertSurface(surf, SDL_PIXELFORMAT_RGB24);
    SDL_DestroySurface(surf);
    if (!converted) {
        return -1;
    }
    for (int y = 0; y < h; y++) {
        memcpy(out + (size_t)y * (size_t)w * 3u,
               (uint8_t *)converted->pixels + y * converted->pitch,
               (size_t)w * 3u);
    }
    SDL_DestroySurface(converted);
    SDL_RenderPresent(g_renderer);
    return 0;
}

static void open_first_gamepad(void) {
    int count = 0;
    SDL_JoystickID *ids;
    if (g_gamepad) {
        return;
    }
    ids = SDL_GetGamepads(&count);
    if (!ids || count <= 0) {
        SDL_free(ids);
        return;
    }
    g_gamepad = SDL_OpenGamepad(ids[0]);
    SDL_free(ids);
}

int gb_sdl_poll(void) {
    SDL_Event ev;
    g_event_kind = GB_EV_NONE;
    g_event_path[0] = 0;
    while (SDL_PollEvent(&ev)) {
        if (ev.type == SDL_EVENT_QUIT || ev.type == SDL_EVENT_WINDOW_CLOSE_REQUESTED) {
            g_event_kind = GB_EV_QUIT;
            return g_event_kind;
        }
        if (ev.type == SDL_EVENT_WINDOW_RESIZED || ev.type == SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED) {
            apply_scale();
            g_event_kind = GB_EV_RESIZE;
            return g_event_kind;
        }
        if (ev.type == SDL_EVENT_DROP_FILE && ev.drop.data) {
            copy_path(g_event_path, sizeof(g_event_path), ev.drop.data);
            g_event_kind = GB_EV_DROP;
            return g_event_kind;
        }
        if (ev.type == SDL_EVENT_WINDOW_FOCUS_LOST) {
            memset(g_keys, 0, sizeof(g_keys));
            continue;
        }
        if (ev.type == SDL_EVENT_KEY_DOWN || ev.type == SDL_EVENT_KEY_UP) {
            int code = (int)ev.key.scancode;
            if (code >= 0 && code < SDL_SCANCODE_COUNT) {
                g_keys[code] = ev.type == SDL_EVENT_KEY_DOWN ? 1 : 0;
            }
            if (ev.type == SDL_EVENT_KEY_DOWN && ev.key.repeat) {
                continue;
            }
            g_event_kind = GB_EV_KEY;
            g_event_key = code;
            g_event_down = ev.type == SDL_EVENT_KEY_DOWN ? 1 : 0;
            return g_event_kind;
        }
        if (ev.type == SDL_EVENT_GAMEPAD_ADDED) {
            open_first_gamepad();
        }
        if (ev.type == SDL_EVENT_GAMEPAD_REMOVED && g_gamepad) {
            SDL_CloseGamepad(g_gamepad);
            g_gamepad = NULL;
            open_first_gamepad();
        }
    }
    if (SDL_GetAtomicInt(&g_dialog_ready) != 0) {
        SDL_SetAtomicInt(&g_dialog_ready, 0);
        if (g_dialog_path[0]) {
            copy_path(g_event_path, sizeof(g_event_path), g_dialog_path);
            g_event_kind = GB_EV_DIALOG;
            return g_event_kind;
        }
    }
    open_first_gamepad();
    return GB_EV_NONE;
}

int gb_sdl_event_kind(void) {
    return g_event_kind;
}

int gb_sdl_event_key(void) {
    return g_event_key;
}

int gb_sdl_event_down(void) {
    return g_event_down;
}

int gb_sdl_copy_event_path(uint8_t *buf, size_t n) {
    size_t len = strlen(g_event_path);
    if (!buf || n == 0) {
        return 0;
    }
    if (len >= n) {
        return -1;
    }
    memcpy(buf, g_event_path, len);
    buf[len] = 0;
    return (int)len;
}

int gb_sdl_key_down(int scancode) {
    const bool *keys;
    if (scancode < 0 || scancode >= SDL_SCANCODE_COUNT) {
        return 0;
    }
    if (g_keys[scancode]) {
        return 1;
    }
    keys = SDL_GetKeyboardState(NULL);
    if (!keys) {
        return 0;
    }
    return keys[scancode] ? 1 : 0;
}

int gb_sdl_gamepad_button(int button) {
    if (!g_gamepad) {
        open_first_gamepad();
    }
    if (!g_gamepad) {
        return 0;
    }
    return SDL_GetGamepadButton(g_gamepad, (SDL_GamepadButton)button) ? 1 : 0;
}

int gb_sdl_gamepad_axis(int axis) {
    if (!g_gamepad) {
        open_first_gamepad();
    }
    if (!g_gamepad) {
        return 0;
    }
    return (int)SDL_GetGamepadAxis(g_gamepad, (SDL_GamepadAxis)axis);
}

int gb_sdl_audio_start(void) {
    SDL_AudioSpec spec;
    spec.format = SDL_AUDIO_S16LE;
    spec.channels = 2;
    spec.freq = 48000;
    g_audio = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, NULL, NULL);
    if (!g_audio) {
        return -1;
    }
    SDL_ResumeAudioStreamDevice(g_audio);
    return 0;
}

int gb_sdl_audio_queue(const uint8_t *data, size_t n) {
    int queued;
    size_t room;
    if (!g_audio || !data || n == 0) {
        return 0;
    }
    queued = SDL_GetAudioStreamQueued(g_audio);
    if (queued < 0) {
        queued = 0;
    }
    if (queued >= AUDIO_BOUND) {
        return 0;
    }
    room = (size_t)(AUDIO_BOUND - queued) & ~(size_t)3;
    n &= ~(size_t)3;
    if (n > room) {
        n = room;
    }
    if (n == 0) {
        return 0;
    }
    if (!SDL_PutAudioStreamData(g_audio, data, (int)n)) {
        return -1;
    }
    return (int)n;
}

int gb_sdl_audio_queued(void) {
    if (!g_audio) {
        return 0;
    }
    return SDL_GetAudioStreamQueued(g_audio);
}

int gb_sdl_audio_bound(void) {
    return AUDIO_BOUND;
}

int gb_sdl_audio_pause(int pause) {
    if (!g_audio) {
        return -1;
    }
    if (pause) {
        SDL_PauseAudioStreamDevice(g_audio);
    } else {
        SDL_ResumeAudioStreamDevice(g_audio);
    }
    return 0;
}

static void SDLCALL dialog_cb(void *userdata, const char *const *filelist, int filter) {
    (void)userdata;
    (void)filter;
    SDL_SetAtomicInt(&g_dialog_ready, 0);
    g_dialog_path[0] = 0;
    if (filelist && filelist[0]) {
        copy_path(g_dialog_path, sizeof(g_dialog_path), filelist[0]);
    }
    SDL_SetAtomicInt(&g_dialog_ready, 1);
}

void gb_sdl_show_open_dialog(void) {
    static const SDL_DialogFileFilter filters[] = {
        {"Game Boy ROMs", "gb;gbc;zip"},
        {"All files", "*"}
    };
    SDL_SetAtomicInt(&g_dialog_ready, 0);
    SDL_ShowOpenFileDialog(dialog_cb, NULL, g_window, filters, 2, NULL, false);
}

void gb_sdl_complete_dialog(const uint8_t *path, size_t n) {
    char tmp[4096];
    const char *list[2];
    size_t len = n;
    if (len >= sizeof(tmp)) {
        len = sizeof(tmp) - 1;
    }
    memcpy(tmp, path, len);
    tmp[len] = 0;
    list[0] = tmp;
    list[1] = NULL;
    dialog_cb(NULL, list, 0);
}

void gb_sdl_inject_drop(const uint8_t *path, size_t n) {
    SDL_Event ev;
    size_t len = n;
    if (len >= sizeof(g_drop_hold)) {
        len = sizeof(g_drop_hold) - 1;
    }
    memcpy(g_drop_hold, path, len);
    g_drop_hold[len] = 0;
    SDL_zero(ev);
    ev.type = SDL_EVENT_DROP_FILE;
    ev.drop.data = g_drop_hold;
    SDL_PushEvent(&ev);
}

void gb_sdl_inject_key(int scancode, int down) {
    SDL_Event ev;
    if (scancode < 0 || scancode >= SDL_SCANCODE_COUNT) {
        return;
    }
    SDL_zero(ev);
    ev.type = down ? SDL_EVENT_KEY_DOWN : SDL_EVENT_KEY_UP;
    ev.key.scancode = (SDL_Scancode)scancode;
    ev.key.down = down != 0;
    if (scancode >= 0 && scancode < SDL_SCANCODE_COUNT) {
        g_keys[scancode] = down ? 1 : 0;
    }
    SDL_PushEvent(&ev);
}

int gb_sdl_attach_virtual_gamepad(void) {
    SDL_VirtualJoystickDesc desc;
    if (g_virtual_id) {
        return 0;
    }
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
    desc.button_mask = 0xFFFFFFFFu;
    desc.axis_mask = 0x3Fu;
    desc.name = "gb.blood virtual pad";
    g_virtual_id = SDL_AttachVirtualJoystick(&desc);
    if (!g_virtual_id) {
        return -1;
    }
    g_virtual_joy = SDL_OpenJoystick(g_virtual_id);
    if (!g_virtual_joy) {
        SDL_DetachVirtualJoystick(g_virtual_id);
        g_virtual_id = 0;
        return -1;
    }
    open_first_gamepad();
    return 0;
}

int gb_sdl_virtual_button(int button, int down) {
    if (!g_virtual_joy || button < 0 || button >= SDL_GAMEPAD_BUTTON_COUNT) {
        return -1;
    }
    if (!SDL_SetJoystickVirtualButton(g_virtual_joy, button, down != 0)) {
        return -1;
    }
    SDL_UpdateJoysticks();
    SDL_UpdateGamepads();
    return 0;
}

/* Pace real-time play to the Game Boy frame rate (4194304 Hz / 70224 T-cycles). */
int gb_sdl_error_msg(uint8_t *buf, size_t n) {
    const char *msg = SDL_GetError();
    size_t len;
    if (!buf || n == 0) {
        return 0;
    }
    if (!msg) {
        msg = "";
    }
    len = strlen(msg);
    if (len >= n) {
        len = n - 1;
    }
    memcpy(buf, msg, len);
    buf[len] = 0;
    return (int)len;
}

void gb_sdl_pace(void) {
    const Uint64 frame_ns = 16742764ull;
    Uint64 now = SDL_GetTicksNS();
    if (g_next_frame_ns == 0 || now > g_next_frame_ns + frame_ns * 4) {
        g_next_frame_ns = now;
    }
    g_next_frame_ns += frame_ns;
    if (g_next_frame_ns > now) {
        SDL_DelayNS(g_next_frame_ns - now);
    }
}
