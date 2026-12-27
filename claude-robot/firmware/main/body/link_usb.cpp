// Commands over the USB cable. Logs use the same cable; see frame.h for how the two stay apart.
#include <driver/usb_serial_jtag.h>
#include <driver/usb_serial_jtag_vfs.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include "body.h"

namespace body {

class UsbLink : public Link {
public:
    bool send(std::string_view json) override
    {
        if (!usb_serial_jtag_is_connected()) return false;
        // One write, so the driver queues the frame whole or not at all.
        const std::string f = encode_frame(json);
        return usb_serial_jtag_write_bytes(f.data(), f.size(), pdMS_TO_TICKS(500)) == (int)f.size();
    }
    bool is_usb() const override { return true; }
};

static void usb_task(void*)
{
    auto link = std::make_shared<UsbLink>();
    FrameReader reader;
    static char buf[1024];
    while (true) {
        const int n = usb_serial_jtag_read_bytes(buf, sizeof(buf), portMAX_DELAY);
        if (n > 0) reader.feed(buf, n, [&](std::string&& json) { queue_request(std::move(json), link); });
    }
}

void usb_start()
{
    // The driver drops input when its buffer is full, so it holds more than one whole frame.
    usb_serial_jtag_driver_config_t config = {.tx_buffer_size = 32 * 1024, .rx_buffer_size = 32 * 1024};
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&config));
    usb_serial_jtag_vfs_use_driver();
    xTaskCreatePinnedToCore(usb_task, "usb", 5 * 1024, nullptr, 6, nullptr, 0);
}

}  // namespace body
