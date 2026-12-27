// Speaker and microphone. The mouth follows the sound here, so lip sync doesn't depend on the PC.
#include <driver/i2s_std.h>
#include <driver/i2s_tdm.h>
#include <esp_codec_dev.h>
#include <esp_codec_dev_defaults.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/idf_additions.h>
#include <freertos/stream_buffer.h>
#include <freertos/task.h>
#include <algorithm>
#include <cmath>
#include <vector>
#include "board.h"
#include "body.h"

namespace body {

static const char* TAG    = "sound";
constexpr int kRate       = 24000;
constexpr int kBlock      = 480;  // 20 ms
constexpr size_t kQueueMs = 4000;
constexpr size_t kQueue   = kRate * 2 * kQueueMs / 1000;
constexpr int kInputs     = 4;  // microphone, the speaker's own signal, microphone, nothing

std::atomic<int> g_mouth{-1};
static StreamBufferHandle_t s_queue;
static esp_codec_dev_handle_t s_speaker, s_mics;
static std::atomic<int> s_volume{80};
static std::atomic<bool> s_flush{false}, s_mic_on{false};
static std::atomic<int> s_mic_channels{1}, s_mic_gain{37}, s_own_gain{0};
static std::atomic<int> s_tone_hz{0}, s_tone_left{0}, s_tone_level{0};
static TaskHandle_t s_mic_task;

// Speaker amplifier (AW88298) and microphone chip (ES7210) share one clock, 64 bits a sample: two of 32 out, four of 16 in.
static void chips_start()
{
    i2s_chan_handle_t tx, rx;
    i2s_chan_config_t channel   = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    channel.dma_desc_num        = 6;
    channel.dma_frame_num       = 240;
    channel.auto_clear_after_cb = true;
    ESP_ERROR_CHECK(i2s_new_channel(&channel, &tx, &rx));

    i2s_std_config_t out     = {};
    out.clk_cfg              = I2S_STD_CLK_DEFAULT_CONFIG(kRate);
    out.slot_cfg             = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO);
    out.gpio_cfg.mclk        = GPIO_NUM_0;
    out.gpio_cfg.bclk        = GPIO_NUM_34;
    out.gpio_cfg.ws          = GPIO_NUM_33;
    out.gpio_cfg.dout        = GPIO_NUM_13;
    out.gpio_cfg.din         = GPIO_NUM_NC;
    i2s_tdm_config_t in      = {};
    in.clk_cfg               = I2S_TDM_CLK_DEFAULT_CONFIG(kRate);
    in.slot_cfg              = I2S_TDM_PHILIPS_SLOT_DEFAULT_CONFIG(
        I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO,
        i2s_tdm_slot_mask_t(I2S_TDM_SLOT0 | I2S_TDM_SLOT1 | I2S_TDM_SLOT2 | I2S_TDM_SLOT3));
    in.gpio_cfg.mclk = GPIO_NUM_0;
    in.gpio_cfg.bclk = GPIO_NUM_34;
    in.gpio_cfg.ws   = GPIO_NUM_33;
    in.gpio_cfg.dout = GPIO_NUM_NC;
    in.gpio_cfg.din  = GPIO_NUM_14;
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(tx, &out));
    ESP_ERROR_CHECK(i2s_channel_init_tdm_mode(rx, &in));

    audio_codec_i2s_cfg_t wires = {};
    wires.port                  = I2S_NUM_0;
    wires.rx_handle             = rx;
    wires.tx_handle             = tx;
    const auto* data            = audio_codec_new_i2s_data(&wires);
    audio_codec_i2c_cfg_t bus   = {};
    bus.port                    = I2C_NUM_1;
    bus.bus_handle              = chip_bus();

    bus.addr                    = AW88298_CODEC_DEFAULT_ADDR;
    aw88298_codec_cfg_t amp     = {};
    amp.ctrl_if                 = audio_codec_new_i2c_ctrl(&bus);
    amp.gpio_if                 = audio_codec_new_gpio();
    amp.reset_pin               = -1;
    esp_codec_dev_cfg_t speaker = {};
    speaker.dev_type            = ESP_CODEC_DEV_TYPE_OUT;
    speaker.codec_if            = aw88298_codec_new(&amp);
    speaker.data_if             = data;
    s_speaker                   = speaker.codec_if ? esp_codec_dev_new(&speaker) : nullptr;

    bus.addr                 = ES7210_CODEC_DEFAULT_ADDR;
    es7210_codec_cfg_t chip  = {};
    chip.ctrl_if             = audio_codec_new_i2c_ctrl(&bus);
    chip.mic_selected        = ES7210_SEL_MIC1 | ES7210_SEL_MIC2 | ES7210_SEL_MIC3;
    esp_codec_dev_cfg_t mics = {};
    mics.dev_type            = ESP_CODEC_DEV_TYPE_IN;
    mics.codec_if            = es7210_codec_new(&chip);
    mics.data_if             = data;
    s_mics                   = mics.codec_if ? esp_codec_dev_new(&mics) : nullptr;
    ESP_LOGI(TAG, "speaker %d, microphones %d", s_speaker != nullptr, s_mics != nullptr);
}

static void speaker_on(bool on)
{
    esp_codec_dev_sample_info_t f = {};
    f.bits_per_sample             = 32;
    f.channel                     = 1;
    f.sample_rate                 = kRate;
    if (!on) {
        esp_codec_dev_close(s_speaker);
    } else if (esp_codec_dev_open(s_speaker, &f) == ESP_CODEC_DEV_OK) {
        esp_codec_dev_set_out_vol(s_speaker, 100);  // the amplifier at its full scale; volume is set on the samples
    }
}

static void mics_on(bool on)
{
    esp_codec_dev_sample_info_t f = {};
    f.bits_per_sample             = 16;
    f.channel                     = kInputs;
    f.channel_mask                = 0xF;
    f.sample_rate                 = kRate;
    if (!on) {
        esp_codec_dev_close(s_mics);
    } else if (esp_codec_dev_open(s_mics, &f) == ESP_CODEC_DEV_OK) {
        esp_codec_dev_set_in_channel_gain(s_mics, 0b0011, s_mic_gain);
        esp_codec_dev_set_in_channel_gain(s_mics, 0b0100, s_own_gain);  // far louder at the chip than a voice is
    }
}

static void speaker_task(void*)
{
    std::vector<int16_t> pcm(kBlock);
    std::vector<int32_t> out(kBlock);
    bool playing = false;
    int quiet    = 0;
    float phase  = 0;
    while (true) {
        if (s_flush.exchange(false)) {
            xStreamBufferReset(s_queue);
            s_tone_left = 0;
        }
        int got = xStreamBufferReceive(s_queue, pcm.data(), kBlock * 2, playing ? 0 : pdMS_TO_TICKS(20)) / 2;
        if (!got && s_tone_left > 0) {
            got              = std::min(kBlock, s_tone_left.load());
            const float step = 2 * M_PI * s_tone_hz / kRate, peak = 200.0f * s_tone_level;
            for (int i = 0; i < got; i++, phase += step) pcm[i] = peak * sinf(phase);
            phase = fmodf(phase, 2 * M_PI);
            s_tone_left -= got;
        }
        if (got) {
            quiet = 0;
            if (!playing) speaker_on(playing = true);
        } else if (!playing) {
            continue;
        } else if (++quiet == 15) {  // 300 ms of silence has pushed the last sound out
            speaker_on(playing = false);
            g_mouth = -1;
            emit("sound.done", nullptr);
            continue;
        }
        const float volume = s_volume ? powf(10, (s_volume - 100) / 40.0f) : 0;  // half a decibel a step
        float power      = 0;
        for (int i = 0; i < kBlock; i++) {
            const float v = i < got ? pcm[i] * volume : 0;
            out[i]        = v * 65536;
            power += v * v;
        }
        g_mouth = std::min(100, (int)(sqrtf(power / kBlock) / 40));
        esp_codec_dev_write(s_speaker, out.data(), kBlock * 4);  // waits for the speaker, which sets the pace
    }
}

static void mic_task(void*)
{
    constexpr int channels = kInputs;
    std::vector<int16_t> in(kBlock * channels), out(kBlock * channels * 2);
    int seq = 0, send = 1;
    while (true) {
        if (!s_mic_on) {
            mics_on(false);
            ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
            send = std::min<int>(s_mic_channels, channels);
            mics_on(true);
            seq = 0;
            continue;
        }
        bool ok = true;
        for (int part = 0; part < 2 && ok; part++) {
            ok = esp_codec_dev_read(s_mics, in.data(), in.size() * 2) == ESP_CODEC_DEV_OK;
            for (int i = 0; i < kBlock * send; i++) out[part * kBlock * send + i] = in[i / send * channels + i % send];
        }
        if (!ok) {
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        cJSON* d = cJSON_CreateObject();
        cJSON_AddNumberToObject(d, "seq", seq++);
        cJSON_AddStringToObject(d, "b64", base64_encode((uint8_t*)out.data(), kBlock * 2 * send * 2).c_str());
        emit("mic.audio", d);
    }
}

void sound_start()
{
    chips_start();
    s_queue = xStreamBufferCreateWithCaps(kQueue, 1, MALLOC_CAP_SPIRAM);
    xTaskCreatePinnedToCore(speaker_task, "speaker", 5 * 1024, nullptr, 8, nullptr, 1);
    xTaskCreatePinnedToCore(mic_task, "mic", 5 * 1024, nullptr, 7, &s_mic_task, 0);
}

void sound_stop_all()
{
    s_flush  = true;
    s_mic_on = false;
}

const char* cmd_sound_volume(const Args& args, cJSON* out, Link& from)
{
    s_volume = args.num("level");
    return nullptr;
}

const char* cmd_sound_tone(const Args& args, cJSON* out, Link& from)
{
    s_tone_hz    = args.num("hz");
    s_tone_level = args.num("level");
    s_tone_left  = args.num("ms") * kRate / 1000;
    return nullptr;
}

const char* cmd_sound_write(const Args& args, cJSON* out, Link& from)
{
    std::string pcm;
    if (!base64_decode(args.text("pcm"), pcm) || pcm.size() % 2) return "pcm is not base64 of 16-bit samples";
    if (xStreamBufferSpacesAvailable(s_queue) < pcm.size()) return "full";
    xStreamBufferSend(s_queue, pcm.data(), pcm.size(), 0);
    cJSON_AddNumberToObject(out, "queued_ms", xStreamBufferBytesAvailable(s_queue) * 1000 / (kRate * 2));
    return nullptr;
}

const char* cmd_sound_stop(const Args& args, cJSON* out, Link& from)
{
    s_flush = true;
    return nullptr;
}

const char* cmd_mic_start(const Args& args, cJSON* out, Link& from)
{
    s_mic_channels = args.num("channels");
    s_mic_gain     = args.num("gain");
    s_own_gain     = args.num("own_gain");
    s_mic_on       = true;
    xTaskNotifyGive(s_mic_task);
    cJSON_AddNumberToObject(out, "rate", kRate);
    return nullptr;
}

const char* cmd_mic_stop(const Args& args, cJSON* out, Link& from)
{
    s_mic_on = false;
    return nullptr;
}

}  // namespace body
