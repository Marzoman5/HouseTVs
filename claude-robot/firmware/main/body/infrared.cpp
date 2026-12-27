// Infrared: NEC codes (32 bits, address then command, low bit first), and any other signal as plain on and off times.
#include <cstdlib>
#include <string>
#include <driver/gpio.h>
#include <driver/rmt_rx.h>
#include <driver/rmt_tx.h>
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include "body.h"

namespace body {

static const char* TAG = "infrared";
static rmt_channel_handle_t s_tx, s_rx;
static rmt_encoder_handle_t s_encoder;
static QueueHandle_t s_done;
static std::atomic<bool> s_listen{false};
static rmt_symbol_word_t s_in[256];
constexpr float kDuty = 0.5;  // the strongest 38 kHz light there is for a given current
constexpr int kMaxSymbols = 200, kMaxOnUs = 300000, kMaxTotalUs = 500000;  // the LED is not made to stay on

static bool near(int us, int want)
{
    return us > want * 7 / 10 && us < want * 13 / 10;
}

static bool decode(const rmt_symbol_word_t* s, size_t n, uint32_t& bits)
{
    if (n < 33 || !near(s[0].duration0, 9000) || !near(s[0].duration1, 4500)) return false;
    bits = 0;
    for (int i = 0; i < 32; i++) {
        const auto& b = s[i + 1];
        if (!near(b.duration0, 560)) return false;
        if (near(b.duration1, 1690))
            bits |= 1u << i;
        else if (!near(b.duration1, 560))
            return false;
    }
    return true;
}

static bool IRAM_ATTR on_receive(rmt_channel_handle_t, const rmt_rx_done_event_data_t* e, void*)
{
    BaseType_t woke = pdFALSE;
    size_t n        = e->num_symbols;
    xQueueSendFromISR(s_done, &n, &woke);
    return woke;
}

static void listen_task(void*)
{
    rmt_receive_config_t c = {};
    c.signal_range_min_ns  = 1250;
    c.signal_range_max_ns  = 12000000;  // a longer silence ends the signal
    size_t n;
    bool armed = false;
    while (true) {
        if (!armed) armed = rmt_receive(s_rx, s_in, sizeof(s_in), &c) == ESP_OK;
        if (!armed) vTaskDelay(pdMS_TO_TICKS(100));
        if (!armed || xQueueReceive(s_done, &n, portMAX_DELAY) != pdTRUE) continue;
        armed = false;
        uint32_t bits;
        if (s_listen && decode(s_in, n, bits)) {
            cJSON* d = cJSON_CreateObject();
            cJSON_AddNumberToObject(d, "address", bits & 0xFFFF);
            cJSON_AddNumberToObject(d, "command", bits >> 16);
            emit("ir.received", d);
        }
        if (s_listen && n >= 6 && n <= kMaxSymbols) {
            std::string pulses;
            for (size_t i = 0; i < n; i++) {
                pulses += (i ? "," : "") + std::to_string((int)s_in[i].duration0);
                if (i + 1 < n) pulses += "," + std::to_string((int)s_in[i].duration1);
            }
            cJSON* d = cJSON_CreateObject();
            cJSON_AddStringToObject(d, "pulses", pulses.c_str());
            emit("ir.signal", d);
        }
    }
}

void ir_start()
{
    rmt_tx_channel_config_t tx = {};
    tx.gpio_num                = GPIO_NUM_5;
    tx.clk_src                 = RMT_CLK_SRC_DEFAULT;
    tx.resolution_hz           = 1000000;
    tx.mem_block_symbols       = 48;
    tx.trans_queue_depth       = 2;
    rmt_rx_channel_config_t rx = {};
    rx.gpio_num                = GPIO_NUM_10;
    rx.clk_src                 = RMT_CLK_SRC_DEFAULT;
    rx.resolution_hz           = 1000000;
    rx.mem_block_symbols       = 48;
    rx.flags.invert_in         = true;  // the receiver idles high
    rmt_carrier_config_t carrier = {};
    carrier.frequency_hz         = 38000;
    carrier.duty_cycle           = kDuty;
    rmt_copy_encoder_config_t copy = {};
    rmt_rx_event_callbacks_t cb    = {.on_recv_done = on_receive};
    s_done                         = xQueueCreate(4, sizeof(size_t));
    if (rmt_new_tx_channel(&tx, &s_tx) || rmt_apply_carrier(s_tx, &carrier) || rmt_new_copy_encoder(&copy, &s_encoder) ||
        rmt_enable(s_tx) || rmt_new_rx_channel(&rx, &s_rx) || rmt_rx_register_event_callbacks(s_rx, &cb, nullptr) ||
        rmt_enable(s_rx)) {
        ESP_LOGE(TAG, "did not start");
        s_tx = nullptr;
        return;
    }
    gpio_set_drive_capability(GPIO_NUM_5, GPIO_DRIVE_CAP_3);  // full strength
    xTaskCreate(listen_task, "infrared", 4 * 1024, nullptr, 4, nullptr);
}

void ir_stop()
{
    s_listen = false;
}

const char* cmd_ir_send(const Args& args, cJSON* out, Link& from)
{
    if (!s_tx) return "infrared did not start";
    const uint32_t bits = args.num("address") | (uint32_t)args.num("command") << 16;
    static rmt_symbol_word_t s[34];
    auto pulse = [](int on, int off) {
        rmt_symbol_word_t w = {};
        w.level0            = 1;
        w.duration0         = on;
        w.duration1         = off;
        return w;
    };
    s[0] = pulse(9000, 4500);
    for (int i = 0; i < 32; i++) s[i + 1] = pulse(560, bits >> i & 1 ? 1690 : 560);
    s[33]                      = pulse(560, 560);
    rmt_transmit_config_t send = {};
    if (rmt_transmit(s_tx, s_encoder, s, sizeof(s), &send) || rmt_tx_wait_all_done(s_tx, 200)) return "sending failed";
    return nullptr;
}

const char* cmd_ir_raw(const Args& args, cJSON* out, Link& from)
{
    if (!s_tx) return "infrared did not start";
    static rmt_symbol_word_t s[kMaxSymbols];
    int count = 0, on = 0, total = 0;
    const char* p = args.text("pulses");
    while (true) {
        char* end;
        const long us = strtol(p, &end, 10);
        if (end == p || us < 50 || us > 32000) return "each time must be 50 to 32000 microseconds";
        if (count / 2 >= kMaxSymbols) return "too many pulses";
        auto& w = s[count / 2];
        if (count % 2 == 0) {
            w           = {};
            w.level0    = 1;
            w.duration0 = us;
            w.duration1 = 560;
            on += us;
        } else {
            w.duration1 = us;
        }
        total += us;
        count++;
        if (!*end) break;
        if (*end != ',') return "times are separated by commas";
        p = end + 1;
    }
    if (count < 3 || on > kMaxOnUs || total > kMaxTotalUs) return "too short or too long";
    rmt_carrier_config_t carrier = {};
    carrier.frequency_hz         = args.num("hz");
    carrier.duty_cycle           = kDuty;
    if (rmt_apply_carrier(s_tx, &carrier)) return "that frequency does not work";
    rmt_transmit_config_t send = {};
    const bool failed = rmt_transmit(s_tx, s_encoder, s, (count + 1) / 2 * sizeof(s[0]), &send) || rmt_tx_wait_all_done(s_tx, 800);
    carrier.frequency_hz = 38000;
    rmt_apply_carrier(s_tx, &carrier);
    return failed ? "sending failed" : nullptr;
}

const char* cmd_ir_listen(const Args& args, cJSON* out, Link& from)
{
    if (!s_tx) return "infrared did not start";
    s_listen = args.on("on");
    return nullptr;
}

}  // namespace body
