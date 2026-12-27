// NFC cards and tags (type A: most cards, stickers and phones), through M5Stack's reader library.
// The radio field is on only for a moment per look, and only while someone is listening.
#include <M5UnitUnified.h>
#include <M5UnitUnifiedNFC.h>
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include "board.h"
#include "body.h"

namespace body {

static const char* TAG = "nfc";
constexpr uint8_t kField = 0x08 | 0x40;  // operation control: transmitter and receiver
constexpr int kLookMs = 60, kPauseMs = 350, kGoneAfter = 3;

static m5::unit::UnitUnified s_units;
static m5::unit::UnitNFC s_unit;
static m5::nfc::NFCLayerA s_cards{s_unit};
static std::atomic<bool> s_listen{false};
static bool s_started;  // only used by the command task

static bool field(bool on)
{
    uint8_t v;
    return s_unit.readOperationControl(v) && s_unit.writeOperationControl(on ? v | kField : v & ~kField);
}

static void look_task(void*)
{
    std::string last;
    int misses = 0;
    while (true) {
        if (!s_listen) {
            last.clear();
            vTaskDelay(pdMS_TO_TICKS(200));
            continue;
        }
        m5::nfc::a::PICC card;
        bool seen = false;
        if (field(true)) {
            vTaskDelay(pdMS_TO_TICKS(10));  // cards need 5 ms of field before they answer
            seen = s_cards.detect(card, kLookMs) && s_cards.identify(card);
            s_cards.deactivate();
        }
        field(false);
        if (seen) {
            misses               = 0;
            const std::string id = card.uidAsString();
            if (id != last) {
                last     = id;
                cJSON* d = cJSON_CreateObject();
                cJSON_AddStringToObject(d, "uid", id.c_str());
                cJSON_AddStringToObject(d, "type", card.typeAsString().c_str());
                emit("nfc.card", d);
            }
        } else if (++misses >= kGoneAfter) {
            last.clear();
        }
        vTaskDelay(pdMS_TO_TICKS(kPauseMs));
    }
}

void nfc_stop()
{
    s_listen = false;
}

const char* cmd_nfc_listen(const Args& args, cJSON* out, Link& from)
{
    if (args.on("on") && !s_started) {
        static bool added = s_units.add(s_unit, chip_bus());
        // begin() checks the chip's identity, starts its oscillator and tunes its supply.
        if (!added || !s_units.begin()) return "the NFC reader did not start";
        field(false);
        if (xTaskCreate(look_task, "nfc", 6 * 1024, nullptr, 3, nullptr) != pdPASS) return "out of memory";
        s_started = true;
        ESP_LOGI(TAG, "reader started");
    }
    s_listen = args.on("on");
    return nullptr;
}

}  // namespace body
