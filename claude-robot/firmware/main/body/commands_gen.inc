// Generated from protocol/commands.json by tools/gen.py. Do not edit.
inline constexpr int kProtocol = 1;

const char* cmd_sys_hello(const Args& args, cJSON* out, Link& from);
const char* cmd_sys_status(const Args& args, cJSON* out, Link& from);
const char* cmd_sys_beat(const Args& args, cJSON* out, Link& from);
const char* cmd_sys_token(const Args& args, cJSON* out, Link& from);
const char* cmd_sys_reboot(const Args& args, cJSON* out, Link& from);
const char* cmd_sys_off(const Args& args, cJSON* out, Link& from);
const char* cmd_face_emotion(const Args& args, cJSON* out, Link& from);
const char* cmd_face_look(const Args& args, cJSON* out, Link& from);
const char* cmd_face_mouth(const Args& args, cJSON* out, Link& from);
const char* cmd_face_say(const Args& args, cJSON* out, Link& from);
const char* cmd_face_alive(const Args& args, cJSON* out, Link& from);
const char* cmd_face_brightness(const Args& args, cJSON* out, Link& from);
const char* cmd_face_snapshot(const Args& args, cJSON* out, Link& from);
const char* cmd_screen_draw(const Args& args, cJSON* out, Link& from);
const char* cmd_screen_show(const Args& args, cJSON* out, Link& from);
const char* cmd_head_move(const Args& args, cJSON* out, Link& from);
const char* cmd_head_get(const Args& args, cJSON* out, Link& from);
const char* cmd_head_relax(const Args& args, cJSON* out, Link& from);
const char* cmd_lights_set(const Args& args, cJSON* out, Link& from);
const char* cmd_sound_volume(const Args& args, cJSON* out, Link& from);
const char* cmd_sound_tone(const Args& args, cJSON* out, Link& from);
const char* cmd_sound_write(const Args& args, cJSON* out, Link& from);
const char* cmd_sound_stop(const Args& args, cJSON* out, Link& from);
const char* cmd_mic_start(const Args& args, cJSON* out, Link& from);
const char* cmd_mic_stop(const Args& args, cJSON* out, Link& from);
const char* cmd_camera_photo(const Args& args, cJSON* out, Link& from);
const char* cmd_sensors_read(const Args& args, cJSON* out, Link& from);
const char* cmd_ir_send(const Args& args, cJSON* out, Link& from);
const char* cmd_ir_raw(const Args& args, cJSON* out, Link& from);
const char* cmd_ir_listen(const Args& args, cJSON* out, Link& from);
const char* cmd_nfc_listen(const Args& args, cJSON* out, Link& from);
const char* cmd_bt_pair(const Args& args, cJSON* out, Link& from);
const char* cmd_bt_on(const Args& args, cJSON* out, Link& from);
const char* cmd_bt_press(const Args& args, cJSON* out, Link& from);
const char* cmd_bt_status(const Args& args, cJSON* out, Link& from);
const char* cmd_bt_forget(const Args& args, cJSON* out, Link& from);

static constexpr Arg cmd_face_emotion_args[] = {
    {"name", Type::Enum, 0, 0, "neutral|happy|angry|sad|doubt|sleepy", true, 0, nullptr},
};
static constexpr Arg cmd_face_look_args[] = {
    {"x", Type::Int, -100, 100, nullptr, true, 0, nullptr},
    {"y", Type::Int, -100, 100, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_face_mouth_args[] = {
    {"open", Type::Int, 0, 100, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_face_say_args[] = {
    {"text", Type::String, 0, 240, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_face_alive_args[] = {
    {"on", Type::Bool, 0, 0, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_face_brightness_args[] = {
    {"level", Type::Int, 5, 100, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_screen_draw_args[] = {
    {"y", Type::Int, 0, 239, nullptr, true, 0, nullptr},
    {"rows", Type::String, 0, 8000, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_screen_show_args[] = {
    {"on", Type::Bool, 0, 0, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_head_move_args[] = {
    {"yaw", Type::Int, -180, 180, nullptr, true, 0, nullptr},
    {"pitch", Type::Int, 5, 85, nullptr, true, 0, nullptr},
    {"speed", Type::Int, 5, 200, nullptr, false, 80, nullptr},
};
static constexpr Arg cmd_lights_set_args[] = {
    {"side", Type::Enum, 0, 0, "both|left|right", false, 0, "both"},
    {"r", Type::Int, 0, 168, nullptr, true, 0, nullptr},
    {"g", Type::Int, 0, 168, nullptr, true, 0, nullptr},
    {"b", Type::Int, 0, 168, nullptr, true, 0, nullptr},
    {"ms", Type::Int, 0, 5000, nullptr, false, 300, nullptr},
};
static constexpr Arg cmd_sound_volume_args[] = {
    {"level", Type::Int, 0, 100, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_sound_tone_args[] = {
    {"hz", Type::Int, 100, 8000, nullptr, true, 0, nullptr},
    {"ms", Type::Int, 20, 3000, nullptr, true, 0, nullptr},
    {"level", Type::Int, 1, 100, nullptr, false, 40, nullptr},
};
static constexpr Arg cmd_sound_write_args[] = {
    {"pcm", Type::String, 0, 8000, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_mic_start_args[] = {
    {"channels", Type::Int, 1, 4, nullptr, false, 1, nullptr},
    {"gain", Type::Int, 0, 37, nullptr, false, 12, nullptr},
    {"own_gain", Type::Int, 0, 37, nullptr, false, 12, nullptr},
};
static constexpr Arg cmd_camera_photo_args[] = {
    {"quality", Type::Int, 10, 95, nullptr, false, 80, nullptr},
};
static constexpr Arg cmd_ir_send_args[] = {
    {"address", Type::Int, 0, 65535, nullptr, true, 0, nullptr},
    {"command", Type::Int, 0, 65535, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_ir_raw_args[] = {
    {"pulses", Type::String, 0, 2000, nullptr, true, 0, nullptr},
    {"hz", Type::Int, 30000, 60000, nullptr, false, 38000, nullptr},
};
static constexpr Arg cmd_ir_listen_args[] = {
    {"on", Type::Bool, 0, 0, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_nfc_listen_args[] = {
    {"on", Type::Bool, 0, 0, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_bt_pair_args[] = {
    {"name", Type::String, 0, 18, nullptr, false, 0, "Claude remote"},
    {"seconds", Type::Int, 5, 300, nullptr, false, 60, nullptr},
};
static constexpr Arg cmd_bt_on_args[] = {
    {"on", Type::Bool, 0, 0, nullptr, true, 0, nullptr},
};
static constexpr Arg cmd_bt_press_args[] = {
    {"kind", Type::Enum, 0, 0, "media|key", true, 0, nullptr},
    {"code", Type::Int, 1, 1023, nullptr, true, 0, nullptr},
    {"ms", Type::Int, 20, 1000, nullptr, false, 60, nullptr},
};

static constexpr Command kCommands[] = {
    {"sys.hello", cmd_sys_hello, nullptr, 0, false},
    {"sys.status", cmd_sys_status, nullptr, 0, false},
    {"sys.beat", cmd_sys_beat, nullptr, 0, false},
    {"sys.token", cmd_sys_token, nullptr, 0, true},
    {"sys.reboot", cmd_sys_reboot, nullptr, 0, false},
    {"sys.off", cmd_sys_off, nullptr, 0, false},
    {"face.emotion", cmd_face_emotion, cmd_face_emotion_args, 1, false},
    {"face.look", cmd_face_look, cmd_face_look_args, 2, false},
    {"face.mouth", cmd_face_mouth, cmd_face_mouth_args, 1, false},
    {"face.say", cmd_face_say, cmd_face_say_args, 1, false},
    {"face.alive", cmd_face_alive, cmd_face_alive_args, 1, false},
    {"face.brightness", cmd_face_brightness, cmd_face_brightness_args, 1, false},
    {"face.snapshot", cmd_face_snapshot, nullptr, 0, false},
    {"screen.draw", cmd_screen_draw, cmd_screen_draw_args, 2, false},
    {"screen.show", cmd_screen_show, cmd_screen_show_args, 1, false},
    {"head.move", cmd_head_move, cmd_head_move_args, 3, false},
    {"head.get", cmd_head_get, nullptr, 0, false},
    {"head.relax", cmd_head_relax, nullptr, 0, false},
    {"lights.set", cmd_lights_set, cmd_lights_set_args, 5, false},
    {"sound.volume", cmd_sound_volume, cmd_sound_volume_args, 1, false},
    {"sound.tone", cmd_sound_tone, cmd_sound_tone_args, 3, false},
    {"sound.write", cmd_sound_write, cmd_sound_write_args, 1, false},
    {"sound.stop", cmd_sound_stop, nullptr, 0, false},
    {"mic.start", cmd_mic_start, cmd_mic_start_args, 3, false},
    {"mic.stop", cmd_mic_stop, nullptr, 0, false},
    {"camera.photo", cmd_camera_photo, cmd_camera_photo_args, 1, false},
    {"sensors.read", cmd_sensors_read, nullptr, 0, false},
    {"ir.send", cmd_ir_send, cmd_ir_send_args, 2, false},
    {"ir.raw", cmd_ir_raw, cmd_ir_raw_args, 2, false},
    {"ir.listen", cmd_ir_listen, cmd_ir_listen_args, 1, false},
    {"nfc.listen", cmd_nfc_listen, cmd_nfc_listen_args, 1, false},
    {"bt.pair", cmd_bt_pair, cmd_bt_pair_args, 2, false},
    {"bt.on", cmd_bt_on, cmd_bt_on_args, 1, false},
    {"bt.press", cmd_bt_press, cmd_bt_press_args, 3, false},
    {"bt.status", cmd_bt_status, nullptr, 0, false},
    {"bt.forget", cmd_bt_forget, nullptr, 0, false},
};
