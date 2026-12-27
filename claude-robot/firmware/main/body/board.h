// The hardware every other file here stands on: the shared chip bus, power, screen, lights and picture encoder.
#pragma once
#include <driver/i2c_master.h>
#include <esp_lvgl_port.h>
#include <cstddef>
#include <cstdint>

namespace body {

void board_start();  // once, before anything else
uint32_t millis();
i2c_master_bus_handle_t chip_bus();

// One chip on the shared bus. Calls may come from any task.
class Chip {
public:
    bool open(uint8_t address, uint32_t hz = 400000);
    bool read(uint8_t reg, uint8_t* to, size_t n);
    int read8(uint8_t reg);  // -1 if it did not answer
    bool write(uint8_t reg, const uint8_t* data, size_t n);
    bool write8(uint8_t reg, uint8_t v) { return write(reg, &v, 1); }

private:
    i2c_master_dev_handle_t _dev = nullptr;
};

bool battery(int& percent, bool& charging);
void backlight(int percent);
void power_off();  // until its power button is pressed or USB power comes back
void lights(bool left, bool right, int r, int g, int b, int ms);
void lights_update();  // from the main loop

// Hold this for every LVGL call.
struct ScreenLock {
    ScreenLock() { lvgl_port_lock(0); }
    ~ScreenLock() { lvgl_port_unlock(); }
    ScreenLock(const ScreenLock&) = delete;
};

enum class Pixels { Yuyv, Rgb565 };
// Both sides must be multiples of 16. The caller frees *jpeg.
bool make_jpeg(const uint8_t* from, int w, int h, Pixels kind, int quality, uint8_t** jpeg, size_t* size);

}  // namespace body
