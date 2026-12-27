// The screen: expression, eyes, mouth, text, taps, and pictures of what is drawn.
#include <cstring>
#include "board.h"
#include "body.h"
#include "claude_face.h"

namespace body {

static ClaudeFace* s_face;
static int s_mouth = 0;

void emit_tap(const char* event)
{
    lv_point_t p;
    lv_indev_get_point(lv_indev_active(), &p);
    cJSON* d = cJSON_CreateObject();
    cJSON_AddNumberToObject(d, "x", p.x);
    cJSON_AddNumberToObject(d, "y", p.y);
    emit(event, d);
}

static void on_tap(lv_event_t*)
{
    emit_tap("touch.screen");
}

void face_start()
{
    s_face = new ClaudeFace(lv_screen_active());
    lv_obj_add_flag(s_face->canvas(), LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(s_face->canvas(), on_tap, LV_EVENT_CLICKED, nullptr);
    face_connected(false);
}

void face_connected(bool yes)
{
    screen_hide();
    s_face->emotion(yes ? ClaudeFace::Neutral : ClaudeFace::Sleepy);
    s_face->say(yes ? "" : "Can't reach the laptop");  // off, asleep, or on another network
    s_face->mouth(s_mouth = 0);
}

void face_update()
{
    const int m = g_mouth;
    if (m >= 0 && m != s_mouth) s_face->mouth(s_mouth = m);
    s_face->update();
}

const char* cmd_face_emotion(const Args& args, cJSON* out, Link& from)
{
    static const char* names[] = {"neutral", "happy", "angry", "sad", "doubt", "sleepy"};
    ScreenLock lock;
    for (int i = 0; i < 6; i++)
        if (!strcmp(names[i], args.text("name"))) s_face->emotion((ClaudeFace::Emotion)i);
    return nullptr;
}

const char* cmd_face_look(const Args& args, cJSON* out, Link& from)
{
    ScreenLock lock;
    s_face->look(args.num("x"), args.num("y"));
    return nullptr;
}

const char* cmd_face_mouth(const Args& args, cJSON* out, Link& from)
{
    ScreenLock lock;
    s_face->mouth(s_mouth = args.num("open"));
    return nullptr;
}

const char* cmd_face_say(const Args& args, cJSON* out, Link& from)
{
    ScreenLock lock;
    s_face->say(args.text("text"));
    return nullptr;
}

const char* cmd_face_alive(const Args& args, cJSON* out, Link& from)
{
    ScreenLock lock;
    s_face->blink(args.on("on"));
    return nullptr;
}

const char* cmd_face_brightness(const Args& args, cJSON* out, Link& from)
{
    backlight(args.num("level"));
    return nullptr;
}

const char* cmd_face_snapshot(const Args& args, cJSON* out, Link& from)
{
    lv_draw_buf_t* shot;
    {
        ScreenLock lock;
        shot = lv_snapshot_take(lv_screen_active(), LV_COLOR_FORMAT_RGB565);
    }
    if (!shot) return "not enough memory";
    uint8_t* jpeg = nullptr;
    size_t size   = 0;
    const int w = shot->header.w, h = shot->header.h;
    const bool ok = make_jpeg(shot->data, w, h, Pixels::Rgb565, 85, &jpeg, &size);
    {
        ScreenLock lock;
        lv_draw_buf_destroy(shot);
    }
    if (!ok) return "could not make the picture";
    const int id    = next_blob_id();
    const bool sent = send_blob(id, jpeg, size, from);
    free(jpeg);
    cJSON_AddNumberToObject(out, "id", id);
    cJSON_AddNumberToObject(out, "size", size);
    return sent ? nullptr : "sending stopped part way";
}

}  // namespace body
