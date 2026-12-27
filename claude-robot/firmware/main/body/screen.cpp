// A picture over the face. The PC draws everything (text, lists, timers, photos, buttons) and sends rows of pixels,
// so a new kind of screen never needs new firmware.
#include <esp_heap_caps.h>
#include <lvgl.h>
#include <cstring>
#include "board.h"
#include "body.h"

namespace body {

constexpr int kWidth = 320, kHeight = 240;
constexpr size_t kRow = kWidth * 2, kSize = kRow * kHeight;

static uint8_t* s_next;  // filled by screen.draw; kept, so the PC sends only the rows that change
static uint8_t* s_shown;
static lv_image_dsc_t s_image;
static lv_obj_t* s_object;

static void on_tap(lv_event_t*)
{
    emit_tap("touch.picture");
}

void screen_hide()
{
    if (s_object) lv_obj_add_flag(s_object, LV_OBJ_FLAG_HIDDEN);
}

static bool make_room()
{
    if (!s_next) s_next = (uint8_t*)heap_caps_calloc(1, kSize, MALLOC_CAP_SPIRAM);
    if (!s_shown) s_shown = (uint8_t*)heap_caps_calloc(1, kSize, MALLOC_CAP_SPIRAM);
    return s_next && s_shown;
}

const char* cmd_screen_draw(const Args& args, cJSON* out, Link& from)
{
    std::string rows;
    const size_t at = args.num("y") * kRow;
    if (!base64_decode(args.text("rows"), rows) || rows.empty() || rows.size() % kRow) return "rows is not base64 of whole rows";
    if (at + rows.size() > kSize) return "rows go past the bottom";
    if (!make_room()) return "not enough memory";
    memcpy(s_next + at, rows.data(), rows.size());
    return nullptr;
}

const char* cmd_screen_show(const Args& args, cJSON* out, Link& from)
{
    ScreenLock lock;
    if (!args.on("on")) {
        screen_hide();
        return nullptr;
    }
    if (!make_room()) return "not enough memory";
    memcpy(s_shown, s_next, kSize);
    if (!s_object) {
        s_image.header.magic  = LV_IMAGE_HEADER_MAGIC;
        s_image.header.cf     = LV_COLOR_FORMAT_RGB565;
        s_image.header.w      = kWidth;
        s_image.header.h      = kHeight;
        s_image.header.stride = kRow;
        s_image.data          = s_shown;
        s_image.data_size     = kSize;
        s_object              = lv_image_create(lv_screen_active());
        lv_image_set_src(s_object, &s_image);
        lv_obj_center(s_object);
        lv_obj_add_flag(s_object, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_add_event_cb(s_object, on_tap, LV_EVENT_CLICKED, nullptr);
    }
    lv_obj_remove_flag(s_object, LV_OBJ_FLAG_HIDDEN);
    lv_obj_move_foreground(s_object);
    lv_obj_invalidate(s_object);
    return nullptr;
}

}  // namespace body
