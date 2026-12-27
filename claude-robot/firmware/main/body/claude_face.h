// The face: one drawing, eased between expressions.
#pragma once
#include <lvgl.h>
#include <cstdint>

namespace body {

class ClaudeFace {
public:
    enum Emotion { Neutral, Happy, Angry, Sad, Doubt, Sleepy };
    explicit ClaudeFace(lv_obj_t* parent);
    void update();  // often, with the screen locked
    void emotion(Emotion e) { _target = look_for(e); }
    void look(int x, int y) { _look_x = x * 0.22f, _look_y = y * 0.18f; }  // -100 to 100
    void mouth(int open) { _mouth = open / 100.0f; }                      // 0 to 100
    void blink(bool on) { _blinks = on; }
    void say(const char* text);  // empty hides the box
    lv_obj_t* canvas() const { return _canvas; }

private:
    // One expression. Everything eases from its current value to its target.
    struct Look {
        float height = 1;     // eyes, 1 = normal
        float lid    = 0;     // upper lid, share of the eye covered
        float slope  = 0;     // tilt of that lid in pixels; positive is lower on the nose side
        float cheek  = 0;     // smiling cheek pushing up from below, share of the eye covered
        float smile  = 0.35;  // mouth curve, -1 to 1
        float width  = 30;    // half the mouth's width, pixels
    };
    struct State {
        Look look;
        float open = 1, eye_x = 0, eye_y = 0, mouth = 0;
    };
    static Look look_for(Emotion e);
    void draw(lv_layer_t* layer) const;
    void draw_eye(lv_layer_t* layer, int side, int ox, int oy) const;
    void draw_mouth(lv_layer_t* layer, int ox, int oy) const;

    lv_obj_t *_canvas, *_box, *_text;
    Look _target;
    State _now;
    float _look_x = 0, _look_y = 0, _mouth = 0;
    bool _blinks    = true;
    uint32_t _tick = 0, _next_blink = 4000;
};

}  // namespace body
