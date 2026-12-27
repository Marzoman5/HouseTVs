#include "claude_face.h"
#include <esp_random.h>
#include <algorithm>
#include <cmath>
#include <cstring>
#include "board.h"

namespace body {

// Warm in the screen's 16-bit colour too; 1F1E1D turns green there.
static const lv_color_t kBackground = LV_COLOR_MAKE(0x21, 0x1C, 0x18);
static const lv_color_t kTerracotta = LV_COLOR_MAKE(0xD9, 0x77, 0x57);
static const lv_color_t kInside     = LV_COLOR_MAKE(0x7A, 0x34, 0x22);
static const lv_color_t kCream      = LV_COLOR_MAKE(0xFA, 0xF9, 0xF5);

constexpr int kEyeX = 62, kEyeY = 92, kEyeW = 40, kEyeH = 62;  // eye centres are 160 +- kEyeX
constexpr int kMouthY = 152;

ClaudeFace::ClaudeFace(lv_obj_t* parent)
{
    _canvas = lv_obj_create(parent);
    lv_obj_remove_style_all(_canvas);
    lv_obj_set_size(_canvas, 320, 240);
    lv_obj_set_style_bg_color(_canvas, kBackground, 0);
    lv_obj_set_style_bg_opa(_canvas, LV_OPA_COVER, 0);
    lv_obj_remove_flag(_canvas, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_event_cb(
        _canvas,
        [](lv_event_t* e) { static_cast<ClaudeFace*>(lv_event_get_user_data(e))->draw(lv_event_get_layer(e)); },
        LV_EVENT_DRAW_MAIN_END, this);

    // What it says: a box along the bottom that grows with the text, up to five lines.
    _box = lv_obj_create(_canvas);
    lv_obj_remove_style_all(_box);
    lv_obj_remove_flag(_box, (lv_obj_flag_t)(LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE));
    lv_obj_set_style_bg_color(_box, kCream, 0);
    lv_obj_set_style_bg_opa(_box, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(_box, 14, 0);
    lv_obj_set_style_pad_hor(_box, 14, 0);
    lv_obj_set_style_pad_ver(_box, 9, 0);
    lv_obj_set_size(_box, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    lv_obj_align(_box, LV_ALIGN_BOTTOM_MID, 0, -6);
    _text = lv_label_create(_box);
    lv_obj_set_style_text_color(_text, kBackground, 0);
    lv_obj_set_style_text_align(_text, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_max_width(_text, 284, 0);
    lv_obj_set_style_max_height(_text, 92, 0);
    lv_label_set_long_mode(_text, LV_LABEL_LONG_MODE_DOTS);
    say("");
}

void ClaudeFace::say(const char* text)
{
    if (*text) {
        lv_obj_set_style_text_font(_text, strlen(text) < 60 ? &lv_font_montserrat_20 : &lv_font_montserrat_16, 0);
        lv_label_set_text(_text, text);
        lv_obj_remove_flag(_box, LV_OBJ_FLAG_HIDDEN);
    } else {
        lv_obj_add_flag(_box, LV_OBJ_FLAG_HIDDEN);
    }
}

ClaudeFace::Look ClaudeFace::look_for(Emotion e)
{
    switch (e) {
        case Happy:
            return {.height = 0.95, .cheek = 0.5, .smile = 1, .width = 38};
        case Angry:
            return {.height = 0.9, .lid = 0.28, .slope = 24, .smile = -0.55, .width = 26};
        case Sad:
            return {.height = 0.85, .lid = 0.26, .slope = -24, .smile = -0.7, .width = 24};
        case Doubt:
            return {.height = 0.9, .lid = 0.38, .smile = -0.1, .width = 20};
        case Sleepy:
            return {.height = 0.75, .lid = 0.66, .slope = -6, .smile = 0.2, .width = 18};
        default:
            return {};
    }
}

void ClaudeFace::update()
{
    const uint32_t now = millis();
    const float dt     = std::min<uint32_t>(now - _tick, 100);
    if (dt < 15) return;
    _tick = now;
    if ((int32_t)(now - _next_blink) > 200) _next_blink = now + 5000 + esp_random() % 1500;
    const bool shut = _blinks && (int32_t)(now - _next_blink) >= 0;

    bool changed = false;
    auto ease    = [&](float& value, float target, float ms, float close_enough) {
        if (value == target) return;
        value += (target - value) * (1 - expf(-dt / ms));
        if (fabsf(target - value) < close_enough) value = target;
        changed = true;
    };
    // Only the part that changed is drawn again: a whole screen takes 31 ms to send.
    auto redraw = [&](lv_area_t a) {
        if (changed) lv_obj_invalidate_area(_canvas, &a);
        changed = false;
    };
    Look& l = _now.look;
    ease(l.height, _target.height, 90, 0.01);
    ease(l.lid, _target.lid, 90, 0.01);
    ease(l.slope, _target.slope, 90, 0.3);
    ease(l.cheek, _target.cheek, 90, 0.01);
    ease(_now.open, shut ? 0 : 1, 35, 0.02);
    ease(_now.eye_x, _look_x, 60, 0.3);
    ease(_now.eye_y, _look_y, 60, 0.3);
    redraw({30, 38, 290, 150});
    ease(l.smile, _target.smile, 110, 0.01);
    ease(l.width, _target.width, 110, 0.3);
    ease(_now.mouth, _mouth, 35, 0.02);
    redraw({100, 120, 220, 184});
}

static void box(lv_layer_t* layer, float x1, float y1, float x2, float y2, int radius, lv_color_t color,
                lv_opa_t opa = LV_OPA_COVER)
{
    lv_draw_rect_dsc_t d;
    lv_draw_rect_dsc_init(&d);
    d.bg_color  = color;
    d.bg_opa    = opa;
    d.radius    = radius;
    lv_area_t a = {(int32_t)lroundf(x1), (int32_t)lroundf(y1), (int32_t)lroundf(x2), (int32_t)lroundf(y2)};
    lv_draw_rect(layer, &d, &a);
}

void ClaudeFace::draw_eye(lv_layer_t* layer, int side, int ox, int oy) const
{
    const Look& l    = _now.look;
    const float sign = side == 0 ? -1 : 1;
    const float cx = ox + 160 + sign * kEyeX + _now.eye_x, cy = oy + kEyeY + _now.eye_y;
    const float w = kEyeW + (1 - _now.open) * 8;  // a closing eye squashes
    const float h = std::max(6.0f, kEyeH * l.height * _now.open);
    const float x1 = cx - w / 2, x2 = cx + w / 2, y1 = cy - h / 2, y2 = cy + h / 2;

    box(layer, x1, y1, x2, y2, LV_RADIUS_CIRCLE, kTerracotta);
    if (h < 14) return;  // closed: a line, no lids

    if (l.lid > 0.01f || fabsf(l.slope) > 0.5f) {
        const float base = y1 + h * l.lid, tilt = l.slope / 2 * _now.open;
        const float inner = base + tilt, outer = base - tilt;
        const float left = side == 0 ? outer : inner, right = side == 0 ? inner : outer;
        const float flat = std::min(left, right);
        if (flat > y1 - 2) box(layer, x1 - 2, y1 - 3, x2 + 2, flat, 0, kBackground);
        lv_draw_triangle_dsc_t t;
        lv_draw_triangle_dsc_init(&t);
        t.color = kBackground;
        t.opa   = LV_OPA_COVER;
        t.p[0]  = {(lv_value_precise_t)(x1 - 3), (lv_value_precise_t)(flat - 1)};
        t.p[1]  = {(lv_value_precise_t)(x2 + 3), (lv_value_precise_t)(flat - 1)};
        t.p[2]  = {(lv_value_precise_t)(left > right ? x1 - 3 : x2 + 3), (lv_value_precise_t)std::max(left, right)};
        lv_draw_triangle(layer, &t);
    }
    if (l.cheek > 0.01f) {
        const float r = w * 0.72f, top = y2 - h * l.cheek;
        box(layer, cx - r, top, cx + r, top + 2 * r, LV_RADIUS_CIRCLE, kBackground);
    }
    if (l.lid < 0.2f && h > 34) box(layer, cx + 3, y1 + 11, cx + 11, y1 + 19, LV_RADIUS_CIRCLE, kCream, 225);
}

void ClaudeFace::draw_mouth(lv_layer_t* layer, int ox, int oy) const
{
    const Look& l  = _now.look;
    const float cx = ox + 160, cy = oy + kMouthY;
    if (_now.mouth > 0.06f) {
        const float hw = l.width * (1 - 0.35f * _now.mouth), hh = 5 + 19 * _now.mouth;
        box(layer, cx - hw, cy - hh, cx + hw, cy + hh, LV_RADIUS_CIRCLE, kTerracotta);
        if (hh > 9) box(layer, cx - hw + 5, cy - hh + 5, cx + hw - 5, cy + hh - 5, LV_RADIUS_CIRCLE, kInside);
        return;
    }
    const float bend = 15 * fabsf(l.smile);
    if (bend < 1.5f) {
        box(layer, cx - l.width, cy - 3, cx + l.width, cy + 3, LV_RADIUS_CIRCLE, kTerracotta);
        return;
    }
    // Part of the circle that is 2 * width wide and `bend` deep.
    const float r = (l.width * l.width + bend * bend) / (2 * bend), half = asinf(l.width / r) * 57.2958f;
    const bool up = l.smile > 0;
    lv_draw_arc_dsc_t d;
    lv_draw_arc_dsc_init(&d);
    d.color       = kTerracotta;
    d.width       = 7;
    d.rounded     = 1;
    d.radius      = lroundf(r + 3);
    d.center      = {(int32_t)lroundf(cx), (int32_t)lroundf(up ? cy + bend / 2 - r : cy - bend / 2 + r)};
    d.start_angle = lroundf((up ? 90 : 270) - half);
    d.end_angle   = lroundf((up ? 90 : 270) + half);
    lv_draw_arc(layer, &d);
}

void ClaudeFace::draw(lv_layer_t* layer) const
{
    lv_area_t a;
    lv_obj_get_coords(_canvas, &a);
    draw_eye(layer, 0, a.x1, a.y1);
    draw_eye(layer, 1, a.x1, a.y1);
    draw_mouth(layer, a.x1, a.y1);
}

}  // namespace body
