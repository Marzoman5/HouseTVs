// Start-up of the hardware. The body is an M5Stack CoreS3 on a StackChan base; pins are from their schematics.
#include "board.h"
#include <driver/spi_master.h>
#include <esp_heap_caps.h>
#include <esp_jpeg_enc.h>
#include <esp_lcd_ili9341.h>
#include <esp_lcd_panel_io.h>
#include <esp_lcd_panel_ops.h>
#include <esp_log.h>
#include <esp_timer.h>
#include <esp_video_init.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <mutex>

namespace body {

static const char* TAG = "board";
static i2c_master_bus_handle_t s_bus;

uint32_t millis()
{
    return esp_timer_get_time() / 1000;
}

static void pause(int ms)
{
    vTaskDelay(pdMS_TO_TICKS(ms));
}

/* ---- The shared bus ---- */
i2c_master_bus_handle_t chip_bus()
{
    return s_bus;
}

bool Chip::open(uint8_t address, uint32_t hz)
{
    i2c_device_config_t c = {};
    c.dev_addr_length     = I2C_ADDR_BIT_LEN_7;
    c.device_address      = address;
    c.scl_speed_hz        = hz;
    return i2c_master_bus_add_device(s_bus, &c, &_dev) == ESP_OK;
}

bool Chip::read(uint8_t reg, uint8_t* to, size_t n)
{
    return _dev && i2c_master_transmit_receive(_dev, &reg, 1, to, n, 100) == ESP_OK;
}

int Chip::read8(uint8_t reg)
{
    uint8_t v;
    return read(reg, &v, 1) ? v : -1;
}

bool Chip::write(uint8_t reg, const uint8_t* data, size_t n)
{
    i2c_master_transmit_multi_buffer_info_t parts[] = {{&reg, 1}, {(uint8_t*)data, n}};
    return _dev && i2c_master_multi_buffer_transmit(_dev, parts, 2, 100) == ESP_OK;
}

/* ---- AXP2101: supplies, battery charging, screen backlight ---- */
static Chip s_power;

static void power_start()
{
    s_power.open(0x34);
    s_power.write8(0x62, 0x09);  // charge at 300 mA: the battery is 550 mAh
    s_power.write8(0x27, 0x00);  // power button: on after 128 ms, off after 4 s
    s_power.write8(0x30, 0x3F);  // measure battery, supplies and temperature
    s_power.write8(0x69, 0x35);  // the charge light shows charging
    s_power.write8(0x94, 28);    // camera, 3.3 V: 0.5 V + 0.1 V per step
    s_power.write8(0x95, 28);    // memory card, 3.3 V
    s_power.write8(0x97, 28);    // 3.3 V
    s_power.write8(0x90, 0x3F);  // everything on but the backlight, which waits for a picture
}

bool battery(int& percent, bool& charging)
{
    uint8_t state, level;
    if (!s_power.read(0x01, &state, 1) || !s_power.read(0xA4, &level, 1) || level > 100) return false;
    percent  = level;
    charging = (state >> 5 & 3) == 1;
    return true;
}

void backlight(int percent)
{
    s_power.write8(0x99, 20 + std::clamp(percent, 0, 100) * 8 / 100);  // 2.5 to 3.3 V; below that it is dark
    s_power.write8(0x90, percent > 0 ? 0xBF : 0x3F);
}

void power_off()
{
    if (int now = s_power.read8(0x10); now >= 0) s_power.write8(0x10, now | 1);  // bit 0: switch every supply off
}

/* ---- AW9523: reset lines and the 5 V supply of the base ---- */
static void ports_start()
{
    static Chip ports;
    ports.open(0x58);
    ports.write8(0x04, 0x18);  // which pins are inputs
    ports.write8(0x05, 0x0C);
    ports.write8(0x11, 0x10);  // port 0 drives both ways
    ports.write8(0x12, 0xFF);  // plain pins, not lights
    ports.write8(0x13, 0xFF);
    ports.write8(0x02, 0x03);  // sound chip in reset, touch chip out, 5 V to the base
    ports.write8(0x03, 0x81);  // screen in reset, camera out, 5 V converter on
    pause(20);
    ports.write8(0x02, 0x07);
    ports.write8(0x03, 0x83);
    pause(120);  // the screen needs this before it may leave sleep
}

/* ---- PY32: motor power and the 12 lights of the base ---- */
static Chip s_base;
static bool s_base_ok;

static void base_start()
{
    s_base.open(0x6F, 100000);
    const uint32_t began = millis();
    int version;
    while (((version = s_base.read8(0x02)) <= 0 || version == 0xFF) && millis() - began < 2000) pause(20);
    s_base_ok = version > 0 && version != 0xFF;
    if (!s_base_ok) {
        ESP_LOGE(TAG, "the base does not answer: no motors or lights");
        return;
    }
    // Pin 0 is motor power, pin 13 the lights' data line.
    auto set = [](uint8_t reg, uint8_t on, uint8_t off = 0) {
        const int v = s_base.read8(reg);
        if (v >= 0) s_base.write8(reg, (v | on) & ~off);
    };
    set(0x0B, 0, 0x01);
    set(0x09, 0x01);
    set(0x05, 0x01);
    set(0x03, 0x01);
    set(0x0C, 0, 0x20);
    set(0x0A, 0x20);
    set(0x14, 0, 0x20);
    set(0x04, 0x20);
    s_base.write8(0x24, 12);
    ESP_LOGI(TAG, "base version %d after %u ms", version, (unsigned)(millis() - began));
}

struct Fade {
    float from[3] = {}, now[3] = {}, to[3] = {};
    uint32_t began = 0, ms = 0;
    bool running = true;  // at the start: puts them out
};
static Fade s_side[2];
static std::mutex s_lights;

void lights(bool left, bool right, int r, int g, int b, int ms)
{
    std::lock_guard lock(s_lights);
    const float to[] = {float(r), float(g), float(b)};
    for (int i = 0; i < 2; i++) {
        if (!(i ? right : left)) continue;
        Fade& f = s_side[i];
        memcpy(f.from, f.now, sizeof f.now);
        memcpy(f.to, to, sizeof to);
        f.began = millis(), f.ms = ms, f.running = true;
    }
}

void lights_update()
{
    static uint32_t last;
    std::lock_guard lock(s_lights);
    if (!s_base_ok || millis() - last < 20 || (!s_side[0].running && !s_side[1].running)) return;
    last = millis();
    uint8_t data[24];
    for (int i = 0; i < 2; i++) {
        Fade& f       = s_side[i];
        const float k = f.ms ? std::min(1.0f, float(last - f.began) / f.ms) : 1;
        for (int c = 0; c < 3; c++) f.now[c] = f.from[c] + (f.to[c] - f.from[c]) * k;
        f.running          = k < 1;
        const uint16_t rgb = lroundf(f.now[0]) >> 3 << 11 | lroundf(f.now[1]) >> 2 << 5 | lroundf(f.now[2]) >> 3;
        for (int n = 0; n < 6; n++) data[(i * 6 + n) * 2] = rgb, data[(i * 6 + n) * 2 + 1] = rgb >> 8;
    }
    // Sent as one block, so all twelve change together; a lost one is sent again.
    if (!s_base.write(0x30, data, sizeof data) || !s_base.write8(0x24, 12 | 0x40)) s_side[0].running = true;
}

/* ---- Screen and touch ---- */
static Chip s_touch;

// Newer CoreS3 screens (ILI9342E) need these values from the panel's maker; older ones start with the usual set.
struct Init {
    uint8_t command, size, data[15];
};
static const Init kNewPanel[] = {
    {0xDD, 1, {0x01}}, {0x3A, 1, {0x55}}, {0x21, 0, {}}, {0x36, 1, {0x08}}, {0xD5, 1, {0x00}}, {0xB1, 1, {0x22}},
    {0xC8, 1, {0x38}}, {0xCB, 1, {0x1C}}, {0xC9, 1, {0x1A}}, {0xCA, 1, {0x1A}}, {0xB7, 4, {0x5A, 0x41, 0x11, 0x19}},
    {0xE4, 15, {0x04, 0x08, 0x11, 0x06, 0x12, 0x07, 0x3A, 0x76, 0x47, 0x07, 0x0F, 0x0A, 0x11, 0x19, 0x05}},
    {0xE5, 15, {0x02, 0x03, 0x07, 0x06, 0x12, 0x07, 0x36, 0x5F, 0x48, 0x06, 0x10, 0x0C, 0x16, 0x14, 0x09}},
};

static void read_touch(lv_indev_t*, lv_indev_data_t* data)
{
    uint8_t d[5];
    data->state = LV_INDEV_STATE_RELEASED;
    if (!s_touch.read(0x02, d, 5) || (d[0] & 15) == 0 || (d[0] & 15) > 2) return;
    data->point.x = (d[1] & 15) << 8 | d[2];
    data->point.y = (d[3] & 15) << 8 | d[4];
    data->state   = LV_INDEV_STATE_PRESSED;
}

static void screen_start()
{
    constexpr int kW = 320, kH = 240, kRows = 24;
    spi_bus_config_t bus = {};
    bus.mosi_io_num      = GPIO_NUM_37;
    bus.sclk_io_num      = GPIO_NUM_36;
    bus.miso_io_num = bus.quadwp_io_num = bus.quadhd_io_num = GPIO_NUM_NC;
    bus.max_transfer_sz                                     = kW * kRows * 2;
    ESP_ERROR_CHECK(spi_bus_initialize(SPI3_HOST, &bus, SPI_DMA_CH_AUTO));

    esp_lcd_panel_io_spi_config_t io_config = {};
    io_config.cs_gpio_num                   = GPIO_NUM_3;
    io_config.dc_gpio_num                   = GPIO_NUM_35;
    io_config.spi_mode                      = 2;
    io_config.pclk_hz                       = 40000000;
    io_config.trans_queue_depth             = 10;
    io_config.lcd_cmd_bits = io_config.lcd_param_bits = 8;
    esp_lcd_panel_io_handle_t io;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(SPI3_HOST, &io_config, &io));
    esp_lcd_panel_dev_config_t config = {};
    config.reset_gpio_num             = GPIO_NUM_NC;
    config.rgb_ele_order              = LCD_RGB_ELEMENT_ORDER_BGR;
    config.bits_per_pixel             = 16;
    esp_lcd_panel_handle_t panel;
    ESP_ERROR_CHECK(esp_lcd_new_panel_ili9341(io, &config, &panel));
    esp_lcd_panel_init(panel);

    s_touch.open(0x38);
    s_touch.write8(0x00, 0x00);
    uint8_t id[6]        = {};
    const bool new_panel = s_touch.read(0xA3, id, 6) && id[3] == 0x12 && id[5] == 0x11;
    ESP_LOGI(TAG, "screen %s", new_panel ? "ILI9342E" : "ILI9342C");
    if (new_panel) {
        for (const Init& i : kNewPanel) esp_lcd_panel_io_tx_param(io, i.command, i.size ? i.data : nullptr, i.size);
        esp_lcd_panel_io_tx_param(io, 0x11, nullptr, 0);
        pause(120);
    }
    esp_lcd_panel_invert_color(panel, true);

    lvgl_port_cfg_t port = ESP_LVGL_PORT_INIT_CONFIG();
    port.task_priority   = 3;
    port.task_affinity   = 1;
    ESP_ERROR_CHECK(lvgl_port_init(&port));
    lvgl_port_display_cfg_t d = {};
    d.io_handle               = io;
    d.panel_handle            = panel;
    d.buffer_size             = kW * kRows;
    d.double_buffer           = true;  // draws the next strip while one is on its way
    d.hres                    = kW;
    d.vres                    = kH;
    d.color_format            = LV_COLOR_FORMAT_RGB565;
    d.flags.buff_dma          = true;
    d.flags.swap_bytes        = true;
    lv_display_t* display     = lvgl_port_add_disp(&d);
    {
        ScreenLock lock;
        lv_obj_set_style_bg_color(lv_screen_active(), lv_color_black(), 0);
        lv_obj_remove_flag(lv_screen_active(), LV_OBJ_FLAG_SCROLLABLE);
        lv_indev_t* touch = lv_indev_create();
        lv_indev_set_type(touch, LV_INDEV_TYPE_POINTER);
        lv_indev_set_read_cb(touch, read_touch);
        lv_indev_set_display(touch, display);
        lv_refr_now(display);
    }
    esp_lcd_panel_disp_on_off(panel, true);
}

/* ---- Camera wiring. The pictures are taken in camera.cpp ---- */
static void camera_start()
{
    static esp_cam_ctlr_dvp_pin_config_t pins = {};
    const gpio_num_t data[] = {GPIO_NUM_39, GPIO_NUM_40, GPIO_NUM_41, GPIO_NUM_42, GPIO_NUM_15, GPIO_NUM_16, GPIO_NUM_48, GPIO_NUM_47};
    pins.data_width         = CAM_CTLR_DATA_WIDTH_8;
    for (int i = 0; i < 8; i++) pins.data_io[i] = data[i];
    pins.vsync_io = GPIO_NUM_46;
    pins.de_io    = GPIO_NUM_38;
    pins.pclk_io  = GPIO_NUM_45;
    pins.xclk_io  = GPIO_NUM_NC;  // it has a 20 MHz crystal of its own

    esp_video_init_dvp_config_t dvp = {};
    dvp.sccb_config.init_sccb       = false;
    dvp.sccb_config.i2c_handle      = s_bus;
    dvp.sccb_config.freq            = 100000;
    dvp.reset_pin = dvp.pwdn_pin = GPIO_NUM_NC;
    dvp.dvp_pin                  = pins;
    dvp.xclk_freq                = 20000000;
    esp_video_init_config_t video = {};
    video.dvp                     = &dvp;
    if (esp_video_init(&video) != ESP_OK) ESP_LOGE(TAG, "the camera does not answer");
}

/* ---- Picture encoder ---- */
bool make_jpeg(const uint8_t* from, int w, int h, Pixels kind, int quality, uint8_t** jpeg, size_t* size)
{
    const bool yuyv   = kind == Pixels::Yuyv;
    const int in_size = w * h * (yuyv ? 2 : 3), out_size = w * h / 2 + 4096;
    uint8_t* in = (uint8_t*)from;
    if (!yuyv || (uintptr_t)from % 16) {  // the encoder wants 16-byte steps, and takes no 16-bit colour
        in = (uint8_t*)heap_caps_aligned_alloc(16, in_size, MALLOC_CAP_SPIRAM);
        if (!in) return false;
        if (yuyv) {
            memcpy(in, from, in_size);
        } else {
            const uint16_t* p = (const uint16_t*)from;
            for (int i = 0; i < w * h; i++) {
                const int r = p[i] >> 11, g = p[i] >> 5 & 63, b = p[i] & 31;
                in[i * 3]     = r << 3 | r >> 2;
                in[i * 3 + 1] = g << 2 | g >> 4;
                in[i * 3 + 2] = b << 3 | b >> 2;
            }
        }
    }
    jpeg_enc_config_t c = DEFAULT_JPEG_ENC_CONFIG();
    c.width             = w;
    c.height            = h;
    c.src_type          = yuyv ? JPEG_PIXEL_FORMAT_YCbYCr : JPEG_PIXEL_FORMAT_RGB888;
    c.quality           = quality;
    uint8_t* out        = (uint8_t*)heap_caps_malloc(out_size, MALLOC_CAP_SPIRAM);
    jpeg_enc_handle_t encoder = nullptr;
    int n                     = 0;
    const bool ok = out && jpeg_enc_open(&c, &encoder) == JPEG_ERR_OK &&
                    jpeg_enc_process(encoder, in, in_size, out, out_size, &n) == JPEG_ERR_OK;
    if (encoder) jpeg_enc_close(encoder);
    if (in != from) heap_caps_free(in);
    if (!ok) {
        free(out);
        return false;
    }
    *jpeg = out, *size = n;
    return true;
}

void board_start()
{
    i2c_master_bus_config_t c      = {};
    c.i2c_port                     = I2C_NUM_1;
    c.sda_io_num                   = GPIO_NUM_12;
    c.scl_io_num                   = GPIO_NUM_11;
    c.clk_source                   = I2C_CLK_SRC_DEFAULT;
    c.glitch_ignore_cnt            = 7;
    c.flags.enable_internal_pullup = true;
    ESP_ERROR_CHECK(i2c_new_master_bus(&c, &s_bus));
    power_start();
    ports_start();
    base_start();
    screen_start();
    camera_start();
}

}  // namespace body
