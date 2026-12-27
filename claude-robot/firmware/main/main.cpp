#include <nvs_flash.h>
#include "body/body.h"

extern "C" void app_main(void)
{
    // If the settings can't be read they are left alone, not erased: the Wi-Fi password is in there. USB works without.
    ESP_ERROR_CHECK_WITHOUT_ABORT(nvs_flash_init());
    body::run();
}
