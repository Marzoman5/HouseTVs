// The neck: our own driver for the two Feetech SCS0009 motors, in a task of its own.
//
// The turning motor has no stop, but its position sensor covers only about 315 of the 360 degrees. Inside that the motor
// goes to positions; behind the robot it runs as a plain motor and the gyro in the head measures how far it has turned.
// Yaw goes from -180 to 180 and always passes the front, so a cable is never wound more than half a turn.
#include <driver/uart.h>
#include <esp_log.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <nvs.h>
#include <algorithm>
#include <cmath>
#include <cstring>
#include <mutex>
#include "body.h"

namespace body {

static const char* TAG = "neck";

/* ---- The motors' serial protocol: FF FF id length instruction data checksum, high byte first ---- */
static constexpr uart_port_t kPort = UART_NUM_1;
enum : uint8_t { kMinAngle = 9, kTorque = 40, kGoal = 42, kPwm = 44, kLock = 48, kPresent = 56 };

// The motor's reply, without the frame. Every instruction gets one, and the next may not be sent before it is in.
static bool ask(uint8_t id, uint8_t instruction, const uint8_t* data, size_t n, uint8_t* reply = nullptr, size_t want = 0)
{
    uint8_t out[16] = {0xFF, 0xFF, id, uint8_t(n + 2), instruction}, in[32];
    memcpy(out + 5, data, n);
    auto sum = [](const uint8_t* p, size_t k) {
        uint8_t s = 0;
        while (k--) s += *p++;
        return uint8_t(~s);
    };
    out[5 + n] = sum(out + 2, n + 3);
    uart_flush_input(kPort);
    uart_write_bytes(kPort, out, n + 6);
    if (uart_read_bytes(kPort, in, want + 6, pdMS_TO_TICKS(20)) != int(want + 6)) return false;
    if (in[0] != 0xFF || in[1] != 0xFF || in[2] != id || in[want + 5] != sum(in + 2, want + 3)) return false;
    if (want) memcpy(reply, in + 5, want);
    return true;
}
static bool read(uint8_t id, uint8_t at, uint8_t* to, uint8_t n)
{
    const uint8_t d[] = {at, n};
    return ask(id, 2, d, 2, to, n);
}
static bool write8(uint8_t id, uint8_t at, uint8_t v)
{
    const uint8_t d[] = {at, v};
    return ask(id, 3, d, 2);
}
static bool write16(uint8_t id, uint8_t at, uint16_t v)
{
    const uint8_t d[] = {at, uint8_t(v >> 8), uint8_t(v)};
    return ask(id, 3, d, 3);
}

/* ---- One axis ---- */
static constexpr float kDt = 0.01f;
struct Axis {
    uint8_t id;
    const char* key;   // where the robot keeps its straight-ahead position, set at the factory
    float zero, step;  // degrees per position; the data sheet says 300/1024, the gyro measured 0.308 (12-26)
    bool full_circle;

    float at = 0;                             // where it is, degrees
    float goal = 0, x = 0, v = 0, w = 1;      // where it goes: x moves there as a critically damped spring
    float push = 0;
    float trim = 0;                           // the motor stops up to 3 degrees short; this makes up for it
    int raw = -1;                             // what the position sensor says, 0 to 1023
    bool known = false;                       // the motor has answered, so all of this is true
    bool sensed = true, moving = false, blocked = false, motor = false;
    float still_at = 0, pot0 = 0, turned = 0;  // for noticing that it is stuck, and that the sensor is right again
    int still = 0, settling = 0, matches = 0;
    float turned_by = 0, fastest = 0, from = 0;  // this move by the gyro, for the log

    float angle() const { return (raw - zero) * step; }
};
static Axis s_yaw{1, "zero_pos_1", 460, 0.308f, true}, s_pitch{2, "zero_pos_2", 620, 0.3125f, false};
static std::mutex s_mutex;
static float s_bias;  // what the gyro says when nothing turns

static void motor_mode(Axis& a, bool on)
{
    if (a.motor == on) return;
    write16(a.id, kPwm, 0);
    // Both limits 0 makes it a plain motor. The lock is on, so this never reaches the motor's permanent memory.
    const uint8_t limits[] = {kMinAngle, 0, 0, uint8_t(on ? 0 : 3), uint8_t(on ? 0 : 0xFF)};
    if (ask(a.id, 3, limits, 5)) a.motor = on;
}

// Ask the motor how it stands. It may not be awake yet when the robot starts, and it forgets its mode when its power dips.
static bool find(Axis& a)
{
    uint8_t d[4], p[2];
    if (!read(a.id, kMinAngle, d, 4) || !read(a.id, kPresent, p, 2)) return false;
    a.motor = !(d[0] | d[1] | d[2] | d[3]);
    motor_mode(a, false);
    a.raw            = p[0] << 8 | p[1];
    const bool clear = !a.full_circle || (a.raw > 100 && a.raw < 980);  // nearer the ends it may be in the gap
    if (clear || !a.known) a.at = a.x = a.goal = a.pot0 = a.angle(), a.sensed = clear, a.turned = 0, a.matches = 0;
    a.known = true;
    ESP_LOGI(TAG, "motor %d answers: at %d, so %.0f; straight ahead is %.0f, limits %d to %d", a.id, a.raw, a.at, a.zero, d[0] << 8 | d[1],
             d[2] << 8 | d[3]);
    return true;
}

static void stop(Axis& a)
{
    if (a.moving && a.full_circle)
        ESP_LOGI(TAG, "yaw %.1f to %.1f: %.1f by the sensor, %.1f by the gyro, fastest %.0f, sensor %d", a.from, a.at, a.at - a.from, a.turned_by,
                 a.fastest, a.raw);
    if (a.motor) write16(a.id, kPwm, 0);
    write8(a.id, kTorque, 0);
    if (a.sensed) motor_mode(a, false);
    a.moving = false;
    a.v      = 0;
}

static void sense(Axis& a, float rate)
{
    uint8_t d[2];
    const bool ok = read(a.id, kPresent, d, 2);
    if (ok) a.raw = d[0] << 8 | d[1];
    if (!a.full_circle) {
        if (ok) a.at = a.angle();
        return;
    }
    a.at += rate * kDt;
    a.turned_by += rate * kDt;
    a.fastest = std::max(a.fastest, std::abs(rate));
    if (!ok) return;
    // In the gap behind the robot the sensor does not stay still: it drifts from 0 up to 80 and more. So it counts only where
    // the gyro says it can see, and only while the two agree.
    const bool reads = a.raw > 20 && a.raw < 1000;
    const bool sees  = reads && a.at > (20 - a.zero) * a.step - 5 && a.at < (1000 - a.zero) * a.step + 5;
    a.sensed         = sees && a.sensed && std::abs(a.angle() - a.at) < 12;
    // It counts again once it has turned along with the gyro for 8 degrees; for 24, wherever the head was thought to be:
    // then it was started in the gap, where nothing tells how it stands.
    a.turned += rate * kDt;
    if (std::abs(a.turned) > 8) {
        a.matches = reads && std::abs(a.angle() - a.pot0 - a.turned) < 2 ? a.matches + 1 : 0;
        const float wrong = a.angle() - a.at;
        if (!a.sensed && ((a.matches && sees && std::abs(wrong) < 15) || a.matches >= 3)) {
            ESP_LOGI(TAG, "yaw %.1f, the sensor counts again: %.1f", a.at, a.angle());
            a.sensed = true;
            a.x += wrong;
        }
        a.turned = 0;
    }
    if (a.turned == 0) a.pot0 = a.angle();
    if (a.sensed) a.at = a.angle();
}

static void drive(Axis& a)
{
    if (!a.moving) return;
    a.v += (a.w * a.w * (a.goal - a.x) - 2 * a.w * a.v) * kDt;
    a.x += a.v * kDt;
    const bool arrived = std::abs(a.goal - a.x) < 0.3f && std::abs(a.v) < 2;
    if (arrived) a.x = a.goal, a.v = 0;
    const float off = a.x - a.at;

    // Stuck: it should be on its way and is not. Never push on.
    if (std::abs(a.at - a.still_at) > 1.5f || std::abs(off) < 8) a.still_at = a.at, a.still = 0;
    // Off its path as a plain motor: something is wrong with its direction or the gyro. That once spun it round six times.
    if (++a.still > 70 || (a.motor && std::abs(off) > 25)) {
        ESP_LOGW(TAG, "motor %d stopped at %.0f on the way to %.0f, %.0f off its path", a.id, a.at, a.goal, off);
        stop(a);
        a.blocked = true;
        find(a);  // so that the next try starts from the truth
        return;
    }

    const float raw = a.zero + (a.x + a.trim) / a.step;
    if (a.full_circle && (raw < 20 || raw > 1000 || !a.sensed)) {
        motor_mode(a, true);
        // 100 turns a minute at full power (data sheet), plus what friction takes, plus what is still missing.
        a.push = arrived ? std::clamp(a.push + off * 1.5f, -250.0f, 250.0f) : 0;  // leans harder until friction gives way
        float power = a.v * 1.7f + off * 14 + a.push;
        if (std::abs(off) > 0.8f || a.v != 0) power += std::copysign(90.0f, power);
        const int p = std::clamp(int(power), -600, 600);
        write16(a.id, kPwm, p > 0 ? p | 1 << 10 : -p);  // the direction bit is what turns it to the right (measured)
    } else {
        motor_mode(a, false);
        const int g = std::clamp(int(std::lround(raw)), 0, 1023);
        const uint8_t d[] = {kGoal, uint8_t(g >> 8), uint8_t(g), 0, 20, 0, 0};
        ask(a.id, 3, d, 7);
        if (arrived) a.trim = std::clamp(a.trim + (a.goal - a.at) * 0.04f, -6.0f, 6.0f);
    }
    if (!arrived) a.settling = 0;
    else if (++a.settling > 120 || (a.settling > 15 && std::abs(a.goal - a.at) < 0.6f)) stop(a);
}

static void task(void*)
{
    int quiet = 0, tick = 0;
    for (TickType_t t = xTaskGetTickCount();; xTaskDelayUntil(&t, 1)) {
        if (!s_yaw.known || !s_pitch.known) {
            {
                std::lock_guard lock(s_mutex);
                for (Axis* a : {&s_yaw, &s_pitch}) {
                    if (a->known) continue;
                    write8(a->id, kTorque, 0);
                    write16(a->id, kPwm, 0);  // it may still be running from before a restart
                    write8(a->id, kLock, 1);
                    if (!find(*a) && tick++ % 20 == 0) ESP_LOGW(TAG, "motor %d does not answer yet", a->id);
                }
            }
            vTaskDelay(pdMS_TO_TICKS(100));
            t = xTaskGetTickCount();
            continue;
        }
        float rate = 0;
        const bool gyro = turn_rate(rate);
        std::lock_guard lock(s_mutex);
        quiet = s_yaw.moving || s_pitch.moving || std::abs(rate - s_bias) > 1.5f ? 0 : quiet + 1;
        if (gyro && quiet > 50) s_bias += (rate - s_bias) * 0.02f;
        sense(s_yaw, gyro && !quiet ? rate - s_bias : 0);
        sense(s_pitch, 0);
        drive(s_yaw);
        drive(s_pitch);
        if (s_yaw.motor && s_yaw.moving && ++tick % 10 == 0)
            ESP_LOGI(TAG, "yaw %.1f, sensor %d%s, gyro %.0f", s_yaw.at, s_yaw.raw, s_yaw.sensed ? "" : " (not used)", rate);
    }
}

void neck_start()
{
    uart_config_t c = {};
    c.baud_rate     = 1000000;
    c.data_bits     = UART_DATA_8_BITS;
    c.stop_bits     = UART_STOP_BITS_1;
    c.source_clk    = UART_SCLK_DEFAULT;
    ESP_ERROR_CHECK(uart_driver_install(kPort, 256, 0, 0, nullptr, 0));
    ESP_ERROR_CHECK(uart_param_config(kPort, &c));
    ESP_ERROR_CHECK(uart_set_pin(kPort, 6, 7, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
    uart_set_rx_timeout(kPort, 3);
    nvs_handle_t nvs;
    const bool saved = nvs_open("servo", NVS_READONLY, &nvs) == ESP_OK;
    for (Axis* a : {&s_yaw, &s_pitch}) {
        int32_t zero;
        if (saved && nvs_get_i32(nvs, a->key, &zero) == ESP_OK && zero > 0 && zero < 1000) a->zero = zero;
    }
    if (saved) nvs_close(nvs);
    xTaskCreatePinnedToCore(task, "neck", 4096, nullptr, 6, nullptr, 1);
}

void neck_relax()
{
    std::lock_guard lock(s_mutex);
    stop(s_yaw);
    stop(s_pitch);
}

const char* cmd_head_move(const Args& args, cJSON* out, Link& from)
{
    const float to[] = {float(args.num("yaw")), float(args.num("pitch"))};
    std::lock_guard lock(s_mutex);
    if (!s_yaw.known || !s_pitch.known) return "the neck motors do not answer";
    Axis* axes[] = {&s_yaw, &s_pitch};
    float far    = 1;
    for (int i = 0; i < 2; i++) {
        if (!axes[i]->moving) axes[i]->x = axes[i]->at, axes[i]->v = 0;  // it may have been turned by hand
        far = std::max(far, std::abs(to[i] - axes[i]->x));
    }
    for (int i = 0; i < 2; i++) {
        Axis& a = *axes[i];
        // A critically damped spring peaks at distance * w / e. Both axes share w, so they arrive together.
        a.w = std::min(13.0f, 2.718f * args.num("speed") / far);
        a.goal = to[i], a.trim = 0, a.still = a.settling = 0, a.still_at = a.at;
        a.blocked = false, a.moving = true, a.turned_by = a.fastest = 0, a.from = a.at;
        write8(a.id, kTorque, 1);
    }
    return nullptr;
}

const char* cmd_head_get(const Args& args, cJSON* out, Link& from)
{
    std::lock_guard lock(s_mutex);
    cJSON_AddNumberToObject(out, "yaw", std::round(s_yaw.at * 10.0) / 10);
    cJSON_AddNumberToObject(out, "pitch", std::round(s_pitch.at * 10.0) / 10);
    cJSON_AddBoolToObject(out, "moving", s_yaw.moving || s_pitch.moving);
    cJSON_AddBoolToObject(out, "blocked", s_yaw.blocked || s_pitch.blocked);
    return nullptr;
}

const char* cmd_head_relax(const Args& args, cJSON* out, Link& from)
{
    neck_relax();
    return nullptr;
}

}  // namespace body
