// Start-up, the main loop, the command queue, and what happens when the brain goes quiet.
#include "board.h"
#include "body.h"
#include <esp_app_desc.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_ota_ops.h>
#include <esp_system.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include <algorithm>
#include <cstdlib>
#include <mutex>

namespace body {

static const char* TAG = "body";
constexpr uint32_t kQuietMs = 5000;

struct Request {
    std::string json;
    std::shared_ptr<Link> from;
};
static QueueHandle_t s_requests;
static std::mutex s_owner_mutex;
static std::shared_ptr<Link> s_owner;    // the brain: whoever said hello last
static std::shared_ptr<Link> s_running;  // only used by the command task
static std::atomic<uint32_t> s_last_heard{0};
static std::atomic<uint32_t> s_reboot_at{0};
static std::atomic<uint32_t> s_off_at{0};
static std::atomic<int> s_blob_id{0};

static std::shared_ptr<Link> owner()
{
    std::lock_guard lock(s_owner_mutex);
    return s_owner;
}

void queue_request(std::string&& json, std::shared_ptr<Link> from)
{
    auto* r = new Request{std::move(json), std::move(from)};
    if (xQueueSend(s_requests, &r, pdMS_TO_TICKS(500)) != pdTRUE) {
        ESP_LOGW(TAG, "command queue full, dropped one");
        delete r;
    }
}

static void command_task(void*)
{
    Request* r;
    while (true) {
        xQueueReceive(s_requests, &r, portMAX_DELAY);
        if (r->from == owner()) s_last_heard = millis();
        s_running = r->from;
        r->from->send(run_command(r->json, *r->from, owner() != nullptr));
        s_running.reset();
        delete r;
    }
}

void emit(const char* event, cJSON* data)
{
    if (auto to = owner()) {
        cJSON* m = cJSON_CreateObject();
        cJSON_AddStringToObject(m, "ev", event);
        cJSON_AddItemToObject(m, "data", data ? data : cJSON_CreateObject());
        if (char* text = cJSON_PrintUnformatted(m)) {
            to->send(text);
            cJSON_free(text);
        }
        cJSON_Delete(m);
    } else {
        cJSON_Delete(data);
    }
}

int next_blob_id()
{
    return ++s_blob_id;
}

bool send_blob(int id, const uint8_t* data, size_t size, Link& to)
{
    constexpr size_t kPart = 6000;
    for (size_t at = 0, seq = 0; at < size; at += kPart, seq++) {
        const size_t n = std::min(kPart, size - at);
        std::string m  = R"({"ev":"data.chunk","data":{"id":)" + std::to_string(id) + R"(,"seq":)" + std::to_string(seq) +
                        R"(,"last":)" + (at + n == size ? "true" : "false") + R"(,"b64":")" +
                        base64_encode(data + at, n) + R"("}})";
        if (!to.send(m)) return false;
    }
    return true;
}

static bool quiet_too_long()
{
    // Signed: the command task may update s_last_heard after millis() was read here.
    return (int32_t)(millis() - s_last_heard) > (int32_t)kQuietMs;
}

// After this, every command but sys.hello is refused, so nothing runs without the watchdog.
static void brain_lost()
{
    {
        std::lock_guard lock(s_owner_mutex);
        if (!quiet_too_long()) return;
        s_owner.reset();
    }
    ESP_LOGW(TAG, "no brain for %u ms: stopping", (unsigned)kQuietMs);
    sound_stop_all();
    ir_stop();
    nfc_stop();
    neck_relax();
    ScreenLock lock;
    lights(true, true, 0, 0, 0, 300);
    face_connected(false);
}

// Until this, any restart makes the bootloader go back to the firmware before it.
static void keep_image()
{
    static bool done;
    if (done || millis() < 20000) return;
    done = true;
    esp_ota_img_states_t state;
    if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK && state == ESP_OTA_IMG_PENDING_VERIFY) {
        ESP_LOGI(TAG, "20 s without trouble: this firmware stays");
        esp_ota_mark_app_valid_cancel_rollback();
    }
}

[[noreturn]] void run()
{
    board_start();
    {
        ScreenLock lock;
        face_start();
    }
    backlight(75);
    s_requests = xQueueCreate(16, sizeof(Request*));
    sound_start();
    sensors_start();
    neck_start();  // after the sensors: it uses the gyro
    ir_start();
    xTaskCreatePinnedToCore(command_task, "command", 10 * 1024, nullptr, 5, nullptr, 0);
    usb_start();
    wifi_start();
    ESP_LOGI(TAG, "ready, %d commands", command_count());

    while (true) {
        vTaskDelay(pdMS_TO_TICKS(10));
        keep_image();
        if (owner() && quiet_too_long()) brain_lost();
        if (s_reboot_at && millis() > s_reboot_at) {
            neck_relax();
            esp_restart();
        }
        if (s_off_at && millis() > s_off_at) {
            s_off_at = 0;
            neck_relax();
            lights(true, true, 0, 0, 0, 0);
            lights_update();
            power_off();
        }
        sensors_update();
        lights_update();
        ScreenLock lock;
        face_update();
    }
}

const char* cmd_sys_hello(const Args& args, cJSON* out, Link& from)
{
    const auto* app = esp_app_get_description();
    cJSON_AddStringToObject(out, "name", app->project_name);
    cJSON_AddStringToObject(out, "version", app->version);
    cJSON_AddNumberToObject(out, "protocol", protocol_version());
    cJSON_AddNumberToObject(out, "commands", command_count());
    s_last_heard = millis();
    {
        std::lock_guard lock(s_owner_mutex);
        s_owner = s_running;
    }
    ScreenLock lock;
    face_connected(true);
    return nullptr;
}

const char* cmd_sys_status(const Args& args, cJSON* out, Link& from)
{
    const auto* slot = esp_ota_get_running_partition();
    esp_ota_img_states_t state = ESP_OTA_IMG_UNDEFINED;
    esp_ota_get_state_partition(slot, &state);
    cJSON_AddNumberToObject(out, "uptime_ms", millis());
    cJSON_AddNumberToObject(out, "reset_reason", esp_reset_reason());
    cJSON_AddStringToObject(out, "slot", slot->label);
    cJSON_AddBoolToObject(out, "confirmed", state == ESP_OTA_IMG_VALID);
    cJSON_AddNumberToObject(out, "free_ram", heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
    cJSON_AddNumberToObject(out, "lowest_ram", heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL));
    cJSON_AddNumberToObject(out, "free_psram", heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    int percent     = 0;
    bool filling    = false;
    const bool read = battery(percent, filling);
    cJSON_AddItemToObject(out, "battery", read ? cJSON_CreateNumber(percent) : cJSON_CreateNull());
    cJSON_AddBoolToObject(out, "charging", filling);
    std::string ip;
    int rssi      = 0;
    const bool up = wifi_state(ip, rssi);
    cJSON_AddBoolToObject(out, "wifi", up);
    if (up) {
        cJSON_AddStringToObject(out, "ip", ip.c_str());
        cJSON_AddNumberToObject(out, "rssi", rssi);
    }
    return nullptr;
}

const char* cmd_sys_beat(const Args& args, cJSON* out, Link& from)
{
    return nullptr;
}

const char* cmd_sys_token(const Args& args, cJSON* out, Link& from)
{
    wifi_serve();
    cJSON_AddStringToObject(out, "token", wifi_token().c_str());
    return nullptr;
}

const char* cmd_sys_reboot(const Args& args, cJSON* out, Link& from)
{
    s_reboot_at = millis() + 300;  // time for the reply to leave
    return nullptr;
}

const char* cmd_sys_off(const Args& args, cJSON* out, Link& from)
{
    s_off_at = millis() + 300;  // time for the reply to leave
    return nullptr;
}

const char* cmd_lights_set(const Args& args, cJSON* out, Link& from)
{
    const std::string_view side = args.text("side");
    lights(side != "right", side != "left", args.num("r"), args.num("g"), args.num("b"), args.num("ms"));
    return nullptr;
}

}  // namespace body
