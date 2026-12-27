// Light, motion, compass, base battery, head touch and shakes.
// A part is used only if it identifies itself at start-up; otherwise it is reported as null.
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <cmath>
#include "board.h"
#include "body.h"

namespace body {

static const char* TAG = "sensors";

static int16_t le16(const uint8_t* p)
{
    return (int16_t)(p[0] | p[1] << 8);
}

/* ---- LTR553 light and proximity. Registers and lux formula: Lite-On datasheet ---- */
static Chip s_light;
static bool s_light_ok;

static void light_start()
{
    s_light_ok = s_light.open(0x23) && s_light.read8(0x86) == 0x92 && s_light.write8(0x80, 0x01) &&
                 s_light.write8(0x81, 0x03);
}

static bool light_read(float& lux, int& proximity)
{
    uint8_t d[4], p[2];
    if (!s_light_ok || !s_light.read(0x88, d, 4) || !s_light.read(0x8D, p, 2)) return false;
    const float ch1 = d[0] | d[1] << 8, ch0 = d[2] | d[3] << 8, sum = ch0 + ch1;
    const float ratio = sum > 0 ? ch1 / sum : 1;
    lux               = ratio < 0.45f   ? 1.7743f * ch0 + 1.1059f * ch1
                        : ratio < 0.64f ? 4.2785f * ch0 - 1.9548f * ch1
                        : ratio < 0.85f ? 0.5926f * ch0 + 0.1185f * ch1
                                        : 0;
    proximity = p[0] | (p[1] & 7) << 8;
    return true;
}

/* ---- INA226 base battery monitor. 10 milliohm shunt, from M5Stack's Arduino library ---- */
static Chip s_power;
static bool s_power_ok;

static void power_start()
{
    uint8_t id[2];
    s_power_ok = s_power.open(0x41) && s_power.read(0xFE, id, 2) && id[0] == 0x54 && id[1] == 0x49;
}

static bool power_read(int& mv, int& ma)
{
    uint8_t v[2], i[2];
    if (!s_power_ok || !s_power.read(0x02, v, 2) || !s_power.read(0x01, i, 2)) return false;
    mv = (v[0] << 8 | v[1]) * 5 / 4;
    ma = (int16_t)(i[0] << 8 | i[1]) / 4;
    return true;
}

/* ---- BMI270 motion: 2 g and 500 deg/s, the head's fastest being about 285. Start-up order: Bosch data sheet ---- */
static Chip s_imu;
static bool s_imu_ok;

static bool motion_start()
{
    static const uint8_t program[] = {
#include "bmi270_program.inc"
    };
    if (!s_imu.open(0x69)) return false;
    s_imu.write8(0x7E, 0xB6);  // restart
    vTaskDelay(pdMS_TO_TICKS(20));
    if (s_imu.read8(0x00) != 0x24 || !s_imu.write8(0x7C, 0)) return false;
    vTaskDelay(pdMS_TO_TICKS(10));
    s_imu.write8(0x59, 0);
    constexpr size_t kPart = 256;
    for (size_t at = 0; at < sizeof(program); at += kPart) {
        const uint8_t words[] = {uint8_t(at / 2 & 15), uint8_t(at / 2 >> 4)};
        if (!s_imu.write(0x5B, words, 2) || !s_imu.write(0x5E, program + at, kPart)) return false;
    }
    s_imu.write8(0x59, 1);
    for (int i = 0; i < 20 && (s_imu.read8(0x21) & 15) != 1; i++) vTaskDelay(pdMS_TO_TICKS(10));
    if ((s_imu.read8(0x21) & 15) != 1) return false;
    return s_imu.write8(0x40, 0xA8) && s_imu.write8(0x41, 0x00) &&  // acceleration: 100 a second, 2 g
           s_imu.write8(0x42, 0xE9) && s_imu.write8(0x43, 0x02) &&  // turning: 200 a second, 500 deg/s, low noise
           s_imu.write8(0x7D, 0x0E);
}

static bool motion_read(float (&a)[3], float (&g)[3])
{
    uint8_t d[12];
    if (!s_imu_ok || !s_imu.read(0x0C, d, 12)) return false;
    for (int i = 0; i < 3; i++) {
        a[i] = le16(d + i * 2) / 16384.0f;
        g[i] = le16(d + 6 + i * 2) * 500.0f / 32768;
    }
    return true;
}

bool turn_rate(float& dps)
{
    float a[3], g[3];
    if (!motion_read(a, g)) return false;
    const float up = std::sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]);
    if (up < 0.5f) return false;
    dps = -(g[0] * a[0] + g[1] * a[1] + g[2] * a[2]) / up;
    return true;
}

/* ---- BMM150 compass, wired to the BMI270's second bus. Formulas: Bosch BMM150 API ---- */
static bool s_compass_ok;
static struct {
    int8_t x1, y1, x2, y2, xy2;
    uint8_t xy1;
    int16_t z2, z3, z4;
    uint16_t z1, xyz1;
} s_trim;

static bool aux_wait()
{
    for (int i = 0; i < 20; i++) {
        const int s = s_imu.read8(0x03);
        if (s >= 0 && !(s & 0x04)) return true;
        vTaskDelay(pdMS_TO_TICKS(2));
    }
    return false;
}

static bool aux_write(uint8_t reg, uint8_t v)
{
    return s_imu.write8(0x4F, v) && s_imu.write8(0x4E, reg) && aux_wait();
}

static bool aux_read8(uint8_t reg, uint8_t* to)
{
    if (!s_imu.write8(0x4D, reg)) return false;
    vTaskDelay(pdMS_TO_TICKS(2));
    return aux_wait() && s_imu.read(0x04, to, 8);
}

static void compass_start()
{
    if (!s_imu_ok) return;
    uint8_t d[8];
    const int power = s_imu.read8(0x7D);
    // Out of power save first: the chip ignores writes for 450 us after that.
    if (power < 0 || !s_imu.write8(0x7C, 0)) return;
    vTaskDelay(pdMS_TO_TICKS(10));
    // Second bus on, compass address 0x10, one read = 8 bytes by request.
    if (!s_imu.write8(0x6B, 0x20) || !s_imu.write8(0x7D, power | 1) ||
        !s_imu.write8(0x4B, 0x10 << 1) || !s_imu.write8(0x4C, 0x80 | 0x0F))
        return;
    aux_write(0x4B, 0x01);
    vTaskDelay(pdMS_TO_TICKS(5));
    if (!aux_read8(0x40, d) || d[0] != 0x32) {
        ESP_LOGW(TAG, "compass did not identify itself (0x%02x; motion chip 0x7C=%02x 0x7D=%02x 0x6B=%02x 0x4C=%02x)", d[0],
                 s_imu.read8(0x7C), s_imu.read8(0x7D), s_imu.read8(0x6B), s_imu.read8(0x4C));
        return;
    }
    uint8_t t[24];
    if (!aux_read8(0x5D, t) || !aux_read8(0x62, t + 8) || !aux_read8(0x6A, t + 16)) return;
    uint8_t z2[8];
    if (!aux_read8(0x68, z2)) return;
    s_trim.x1   = t[0];
    s_trim.y1   = t[1];
    s_trim.z4   = le16(t + 8);
    s_trim.x2   = t[10];
    s_trim.y2   = t[11];
    s_trim.z2   = le16(z2);
    s_trim.z1   = le16(t + 16);
    s_trim.xyz1 = le16(t + 18) & 0x7FFF;
    s_trim.z3   = le16(t + 20);
    s_trim.xy2  = t[22];
    s_trim.xy1  = t[23];
    // Regular preset: 9 XY and 15 Z repetitions, measuring all the time.
    s_compass_ok = aux_write(0x51, 4) && aux_write(0x52, 14) && aux_write(0x4C, 0x00);
}

static bool compass_read(float (&ut)[3])
{
    uint8_t d[8];
    if (!s_compass_ok || !aux_read8(0x42, d)) return false;
    const int x = le16(d) >> 3, y = le16(d + 2) >> 3, z = le16(d + 4) >> 1;
    const float r = (uint16_t)le16(d + 6) >> 2;
    if (x == -4096 || y == -4096 || z == -16384 || r == 0 || s_trim.xyz1 == 0) return false;
    const float k  = s_trim.xyz1 * 16384.0f / r - 16384.0f;
    const float c  = s_trim.xy2 * (k * k / 268435456.0f) + k * s_trim.xy1 / 16384.0f + 256.0f;
    ut[0]          = (x * c * (s_trim.x2 + 160.0f) / 8192.0f + s_trim.x1 * 8.0f) / 16;
    ut[1]          = (y * c * (s_trim.y2 + 160.0f) / 8192.0f + s_trim.y1 * 8.0f) / 16;
    const float z5 = (z - s_trim.z4) * 131072.0f - s_trim.z3 * (r - s_trim.xyz1);
    ut[2]          = z5 / ((s_trim.z2 + s_trim.z1 * r / 32768.0f) * 4) / 16;
    return true;
}

/* -------------------------------------------------------------------------- */

/* ---- Head touch: a Si12T with three pads in a row ----
   With the head resting high it reports false touches of 50 to 120 ms, so only a longer one counts. */
constexpr uint32_t kRealTouchMs = 300;
static Chip s_pads;
static bool s_pads_ok;

static void pads_start()
{
    s_pads_ok = s_pads.open(0x68, 100000);
    for (uint8_t reg = 0x0A; reg <= 0x0F; reg++) s_pads_ok = s_pads_ok && s_pads.write8(reg, 0);  // all pads on
    s_pads_ok = s_pads_ok && s_pads.write8(0x09, 0x0F) && s_pads.write8(0x09, 0x07) && s_pads.write8(0x08, 0x22);
    for (uint8_t reg = 0x02; reg <= 0x06; reg++) s_pads_ok = s_pads_ok && s_pads.write8(reg, 0x33);  // sensitivity
}

static void tell_touch(const char* gesture)
{
    cJSON* d = cJSON_CreateObject();
    cJSON_AddStringToObject(d, "gesture", gesture);
    emit("touch.head", d);
}

static void pads_update()
{
    static uint32_t began;
    static bool told, swiped;
    static int first;
    const int v = s_pads.read8(0x10);
    if (v < 0) return;
    const int a = v & 3, b = v >> 2 & 3, c = v >> 4 & 3, sum = a + b + c;
    if (!sum) {
        if (told) tell_touch("release");
        began = 0, told = swiped = false;
        return;
    }
    const int place = (c - a) * 100 / sum;  // -100 to 100 along the row
    if (!began) began = millis() | 1, first = place;
    if (millis() - began < kRealTouchMs) return;
    if (!told) tell_touch("press");
    told = true;
    if (!swiped && std::abs(place - first) > 40) {
        swiped = true;
        tell_touch(place > first ? "forward" : "backward");
    }
}

/* ---- Shaken: three jolts, each within a second of the one before ---- */
static void shake_update()
{
    static float before[3];
    static uint32_t last;
    static int jolts;
    float a[3], g[3], change = 0;
    if (!motion_read(a, g)) return;
    for (int i = 0; i < 3; i++) change += std::abs(a[i] - before[i]), before[i] = a[i];
    if (change < 1.6f) return;
    jolts = millis() - last < 1000 ? jolts + 1 : 1;
    last  = millis();
    if (jolts < 3) return;
    jolts = 0;
    emit("motion.shake", nullptr);
}

void sensors_update()
{
    static uint32_t pads_at, shake_at;
    const uint32_t now = millis();
    if (s_pads_ok && now - pads_at >= 50) pads_at = now, pads_update();
    if (now - shake_at >= 100) shake_at = now, shake_update();
}

void sensors_start()
{
    light_start();
    power_start();
    pads_start();
    s_imu_ok = motion_start();
    compass_start();
    ESP_LOGI(TAG, "light %d, base battery %d, motion %d, compass %d, head touch %d", s_light_ok, s_power_ok, s_imu_ok,
             s_compass_ok, s_pads_ok);
}

static cJSON* numbers(const float (&v)[3])
{
    cJSON* a = cJSON_CreateArray();
    for (float x : v) cJSON_AddItemToArray(a, cJSON_CreateNumber(std::round(x * 100.0) / 100));
    return a;
}

const char* cmd_sensors_read(const Args& args, cJSON* out, Link& from)
{
    float lux, a[3], g[3], m[3];
    int proximity, mv, ma;
    const bool light = light_read(lux, proximity), motion = motion_read(a, g);
    cJSON_AddItemToObject(out, "lux", light ? cJSON_CreateNumber(std::round(lux * 10.0) / 10) : cJSON_CreateNull());
    cJSON_AddItemToObject(out, "proximity", light ? cJSON_CreateNumber(proximity) : cJSON_CreateNull());
    cJSON_AddItemToObject(out, "accel_g", motion ? numbers(a) : cJSON_CreateNull());
    cJSON_AddItemToObject(out, "gyro_dps", motion ? numbers(g) : cJSON_CreateNull());
    cJSON_AddItemToObject(out, "compass_ut", compass_read(m) ? numbers(m) : cJSON_CreateNull());
    const bool power = power_read(mv, ma);
    cJSON_AddItemToObject(out, "base_mv", power ? cJSON_CreateNumber(mv) : cJSON_CreateNull());
    cJSON_AddItemToObject(out, "base_ma", power ? cJSON_CreateNumber(ma) : cJSON_CreateNull());
    return nullptr;
}

}  // namespace body
