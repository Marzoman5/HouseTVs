// The robot as a Bluetooth remote: a keyboard and media remote (HID over GATT) that a TV box or computer can pair with.
// Off until asked. New devices can pair only while a pairing window is open; at any other time a stranger is dropped.
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <host/ble_hs.h>
#include <host/util/util.h>
#include <nimble/nimble_port.h>
#include <nimble/nimble_port_freertos.h>
#include <services/gap/ble_svc_gap.h>
#include <services/gatt/ble_svc_gatt.h>
#include <cstring>
#include "body.h"

extern "C" void ble_store_config_init(void);

namespace body {

static const char* TAG = "bluetooth";
constexpr uint16_t kNone = BLE_HS_CONN_HANDLE_NONE;
constexpr uint8_t kKeys = 1, kMedia = 2;  // report numbers in kReportMap

static bool s_started;  // only used by the command task
static std::atomic<bool> s_synced{false}, s_on{false}, s_secure{false};
static std::atomic<uint16_t> s_conn{kNone};
static std::atomic<int64_t> s_pair_until{0};  // esp_timer time in microseconds
static uint8_t s_own_addr_type;
static uint16_t s_keys_handle, s_media_handle, s_battery_handle;

// Report 1: a plain keyboard. Report 2: one 16-bit media key ("consumer control"), as TV remotes send.
static const uint8_t kReportMap[] = {
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, kKeys, 0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08,
    0x81, 0x02, 0x95, 0x01, 0x75, 0x08, 0x81, 0x01, 0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x26, 0xFF, 0x00, 0x19, 0x00, 0x2A, 0xFF, 0x00,
    0x81, 0x00, 0xC0,
    0x05, 0x0C, 0x09, 0x01, 0xA1, 0x01, 0x85, kMedia, 0x15, 0x00, 0x26, 0xFF, 0x03, 0x19, 0x00, 0x2A, 0xFF, 0x03, 0x75, 0x10, 0x95, 0x01,
    0x81, 0x00, 0xC0};
static const uint8_t kHidInfo[]  = {0x11, 0x01, 0x00, 0x03};  // HID 1.11, no country, may wake the host, normally connectable
static const uint8_t kPnp[]      = {0x02, 0x3A, 0x30, 0x01, 0x00, 0x00, 0x01};  // USB maker 303A (Espressif), product 1
static const uint8_t kProtocol[] = {0x01};
static const uint8_t kKeysRef[]  = {kKeys, 0x01}, kMediaRef[] = {kMedia, 0x01};  // report number, input
static const uint8_t kNothing[8] = {};
static const uint8_t kFull[]     = {100};
static const char kMaker[]       = "Claude robot";
static const char kModel[] = "CoreS3", kVersion[] = "1.0.0", kBoard[] = "1", kSerial[] = "1";  // some TV boxes ask for all of these

struct Value {
    const void* data;
    uint16_t size;
};
static Value s_map{kReportMap, sizeof(kReportMap)}, s_info{kHidInfo, sizeof(kHidInfo)}, s_pnp{kPnp, sizeof(kPnp)},
    s_protocol{kProtocol, sizeof(kProtocol)}, s_keys_ref{kKeysRef, 2}, s_media_ref{kMediaRef, 2}, s_keys_idle{kNothing, 8},
    s_media_idle{kNothing, 2}, s_battery{kFull, 1}, s_maker{kMaker, sizeof(kMaker) - 1},
    s_model{kModel, sizeof(kModel) - 1}, s_version{kVersion, sizeof(kVersion) - 1}, s_board{kBoard, sizeof(kBoard) - 1},
    s_serial{kSerial, sizeof(kSerial) - 1};

static int access(uint16_t, uint16_t handle, struct ble_gatt_access_ctxt* ctxt, void* arg)
{
    ESP_LOGI(TAG, "%s of %d", ctxt->op == BLE_GATT_ACCESS_OP_READ_CHR || ctxt->op == BLE_GATT_ACCESS_OP_READ_DSC ? "read" : "write", handle);
    // Writes (sleep, protocol mode) are accepted and ignored: this remote has one mode.
    if (ctxt->op == BLE_GATT_ACCESS_OP_WRITE_CHR) return 0;
    if ((ctxt->op != BLE_GATT_ACCESS_OP_READ_CHR && ctxt->op != BLE_GATT_ACCESS_OP_READ_DSC) || !arg) return BLE_ATT_ERR_UNLIKELY;
    auto* v = static_cast<Value*>(arg);
    return os_mbuf_append(ctxt->om, v->data, v->size) ? BLE_ATT_ERR_INSUFFICIENT_RES : 0;
}

static const ble_uuid16_t kHidService = BLE_UUID16_INIT(0x1812), kInfoService = BLE_UUID16_INIT(0x180A), kBatteryService = BLE_UUID16_INIT(0x180F),
                          kMapUuid = BLE_UUID16_INIT(0x2A4B), kHidInfoUuid = BLE_UUID16_INIT(0x2A4A), kControlUuid = BLE_UUID16_INIT(0x2A4C),
                          kReportUuid = BLE_UUID16_INIT(0x2A4D), kProtocolUuid = BLE_UUID16_INIT(0x2A4E), kRefUuid = BLE_UUID16_INIT(0x2908),
                          kPnpUuid = BLE_UUID16_INIT(0x2A50), kMakerUuid = BLE_UUID16_INIT(0x2A29), kLevelUuid = BLE_UUID16_INIT(0x2A19),
                          kModelUuid = BLE_UUID16_INIT(0x2A24), kSerialUuid = BLE_UUID16_INIT(0x2A25), kFirmwareUuid = BLE_UUID16_INIT(0x2A26),
                          kHardwareUuid = BLE_UUID16_INIT(0x2A27), kSoftwareUuid = BLE_UUID16_INIT(0x2A28);

static ble_gatt_dsc_def ref(Value* v)
{
    ble_gatt_dsc_def d = {};
    d.uuid = &kRefUuid.u, d.att_flags = BLE_ATT_F_READ | BLE_ATT_F_READ_ENC, d.access_cb = access, d.arg = v;
    return d;
}

static ble_gatt_chr_def part(const ble_uuid16_t& uuid, Value* v, int flags, uint16_t* handle = nullptr, ble_gatt_dsc_def* refs = nullptr)
{
    ble_gatt_chr_def c = {};
    c.uuid = &uuid.u, c.access_cb = access, c.arg = v, c.flags = (ble_gatt_chr_flags)flags, c.val_handle = handle, c.descriptors = refs;
    return c;
}

static const ble_gatt_svc_def* services()
{
    constexpr int kRead = BLE_GATT_CHR_F_READ, kSafe = BLE_GATT_CHR_F_READ | BLE_GATT_CHR_F_READ_ENC;
    static ble_gatt_dsc_def keys_ref[] = {ref(&s_keys_ref), {}}, media_ref[] = {ref(&s_media_ref), {}};
    static ble_gatt_chr_def hid[]      = {
        part(kHidInfoUuid, &s_info, kSafe),
        part(kMapUuid, &s_map, kSafe),
        part(kControlUuid, nullptr, BLE_GATT_CHR_F_WRITE_NO_RSP),
        part(kProtocolUuid, &s_protocol, kRead | BLE_GATT_CHR_F_WRITE_NO_RSP),
        part(kReportUuid, &s_keys_idle, kSafe | BLE_GATT_CHR_F_NOTIFY, &s_keys_handle, keys_ref),
        part(kReportUuid, &s_media_idle, kSafe | BLE_GATT_CHR_F_NOTIFY, &s_media_handle, media_ref),
        {}};
    static ble_gatt_chr_def info[]    = {
        part(kMakerUuid, &s_maker, kRead), part(kPnpUuid, &s_pnp, kRead), part(kModelUuid, &s_model, kRead),
        part(kSerialUuid, &s_serial, kRead), part(kFirmwareUuid, &s_version, kRead), part(kHardwareUuid, &s_board, kRead),
        part(kSoftwareUuid, &s_version, kRead), {}};
    static ble_gatt_chr_def battery[] = {part(kLevelUuid, &s_battery, kRead | BLE_GATT_CHR_F_NOTIFY, &s_battery_handle), {}};
    static ble_gatt_svc_def all[4]    = {};
    int i                             = 0;
    for (auto [uuid, parts] : {std::pair{&kHidService, hid}, std::pair{&kInfoService, info}, std::pair{&kBatteryService, battery}}) {
        all[i].type = BLE_GATT_SVC_TYPE_PRIMARY, all[i].uuid = &uuid->u, all[i].characteristics = parts;
        i++;
    }
    return all;
}

static bool pairing_open()
{
    return esp_timer_get_time() < s_pair_until;
}

static int bonds()
{
    ble_addr_t peers[CONFIG_BT_NIMBLE_MAX_BONDS];
    int n = 0;
    return ble_store_util_bonded_peers(peers, &n, CONFIG_BT_NIMBLE_MAX_BONDS) ? 0 : n;
}

static bool known(uint16_t conn)
{
    ble_gap_conn_desc who;
    if (ble_gap_conn_find(conn, &who)) return false;
    ble_store_key_sec key = {};
    ble_store_value_sec value;
    key.peer_addr = who.peer_id_addr;
    return ble_store_read_peer_sec(&key, &value) == 0;
}

static void tell()
{
    cJSON* d = cJSON_CreateObject();
    cJSON_AddBoolToObject(d, "connected", s_conn != kNone);
    cJSON_AddBoolToObject(d, "ready", s_secure);
    emit("bt.state", d);
}

static const char* advertise();

static int on_gap(ble_gap_event* e, void*)
{
    switch (e->type) {
        case BLE_GAP_EVENT_CONNECT:
            if (e->connect.status) {
                advertise();
                break;
            }
            if (!known(e->connect.conn_handle) && !pairing_open()) {
                ESP_LOGW(TAG, "a stranger connected outside the pairing window: dropped");
                ble_gap_terminate(e->connect.conn_handle, BLE_ERR_REM_USER_CONN_TERM);
                break;
            }
            s_secure = false;
            s_conn   = e->connect.conn_handle;
            ble_gap_security_initiate(e->connect.conn_handle);
            tell();
            break;
        case BLE_GAP_EVENT_DISCONNECT:
            ESP_LOGI(TAG, "disconnected, reason %d", e->disconnect.reason);
            if (s_conn == e->disconnect.conn.conn_handle) {
                s_conn   = kNone;
                s_secure = false;
                tell();
            }
            advertise();
            break;
        case BLE_GAP_EVENT_ENC_CHANGE:
            ESP_LOGI(TAG, "pairing or encryption: status %d", e->enc_change.status);
            if (e->enc_change.status == 0) {
                s_secure     = true;
                s_pair_until = 0;  // one device per window
                static bool told;  // our list of services may differ from what a paired device remembers
                if (!told) ble_svc_gatt_changed(1, 0xFFFF);
                told = true;
                tell();
            }
            break;
        case BLE_GAP_EVENT_REPEAT_PAIRING: {
            // A device that forgot us wants to pair again: only while a person has opened the window.
            if (!pairing_open()) return BLE_GAP_REPEAT_PAIRING_IGNORE;
            ble_gap_conn_desc who;
            if (ble_gap_conn_find(e->repeat_pairing.conn_handle, &who) == 0) ble_store_util_delete_peer(&who.peer_id_addr);
            return BLE_GAP_REPEAT_PAIRING_RETRY;
        }
        case BLE_GAP_EVENT_SUBSCRIBE:
            ESP_LOGI(TAG, "listens to %d: %d", e->subscribe.attr_handle, e->subscribe.cur_notify);
            break;
        case BLE_GAP_EVENT_ADV_COMPLETE:
            advertise();
            break;
        default:
            break;
    }
    return 0;
}

// Be findable while the window is open, and reachable for paired devices after it.
static const char* advertise()
{
    if (ble_gap_adv_active()) ble_gap_adv_stop();
    const int64_t left = s_pair_until - esp_timer_get_time();
    if (!s_on || !s_synced || s_conn != kNone || (left <= 0 && !bonds())) return nullptr;
    const char* name      = ble_svc_gap_device_name();
    ble_hs_adv_fields f   = {};
    f.flags               = BLE_HS_ADV_F_BREDR_UNSUP | (left > 0 ? BLE_HS_ADV_F_DISC_GEN : 0);
    f.appearance          = 0x0180;  // remote control
    f.appearance_is_present = 1;
    f.uuids16             = &kHidService;
    f.num_uuids16         = 1;
    f.uuids16_is_complete = 1;
    f.name                = (const uint8_t*)name;
    f.name_len            = strlen(name);
    f.name_is_complete    = 1;
    if (int rc = ble_gap_adv_set_fields(&f)) {
        ESP_LOGW(TAG, "advertising data: %d", rc);
        return "the name does not fit";
    }
    ble_gap_adv_params p = {};
    p.conn_mode          = BLE_GAP_CONN_MODE_UND;
    p.disc_mode          = left > 0 ? BLE_GAP_DISC_MODE_GEN : BLE_GAP_DISC_MODE_NON;
    p.itvl_min           = left > 0 ? 48 : 160;  // 30 ms while pairing, else 100 ms
    p.itvl_max           = left > 0 ? 80 : 240;
    if (int rc = ble_gap_adv_start(s_own_addr_type, nullptr, left > 0 ? (int32_t)(left / 1000) + 1 : BLE_HS_FOREVER, &p, on_gap, nullptr)) {
        ESP_LOGW(TAG, "advertising: %d", rc);
        return "advertising did not start";
    }
    return nullptr;
}

static void host_task(void*)
{
    nimble_port_run();
    nimble_port_freertos_deinit();
}

static const char* start()
{
    if (s_started) return s_synced ? nullptr : "Bluetooth did not start; restart the robot";
    if (nimble_port_init() != ESP_OK) return "not enough memory for Bluetooth";
    s_started                     = true;
    ble_hs_cfg.sync_cb            = [] {
        s_synced = ble_hs_util_ensure_addr(0) == 0 && ble_hs_id_infer_auto(0, &s_own_addr_type) == 0;
        advertise();  // carries on after a reset
    };
    ble_hs_cfg.reset_cb           = [](int reason) {
        ESP_LOGW(TAG, "reset, reason %d", reason);
        s_synced = s_secure = false;
        s_conn   = kNone;
    };
    ble_hs_cfg.store_status_cb    = ble_store_util_status_rr;
    ble_hs_cfg.sm_io_cap          = BLE_HS_IO_NO_INPUT_OUTPUT;  // no code to type, as with any TV remote
    ble_hs_cfg.sm_bonding         = 1;
    ble_hs_cfg.sm_mitm            = 0;
    ble_hs_cfg.sm_sc              = 1;
    ble_hs_cfg.sm_our_key_dist    = BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID;
    ble_hs_cfg.sm_their_key_dist  = BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID;
    ble_svc_gap_init();
    ble_svc_gatt_init();
    if (ble_gatts_count_cfg(services()) || ble_gatts_add_svcs(services())) return "the remote's services were refused";
    ble_svc_gap_device_appearance_set(0x0180);
    ble_store_config_init();
    nimble_port_freertos_init(host_task);
    for (int i = 0; i < 100 && !s_synced; i++) vTaskDelay(pdMS_TO_TICKS(20));
    return s_synced ? nullptr : "Bluetooth did not start; restart the robot";
}

const char* cmd_bt_on(const Args& args, cJSON* out, Link& from)
{
    if (!args.on("on")) {
        s_on         = false;
        s_pair_until = 0;
        if (s_synced) {
            advertise();
            if (uint16_t c = s_conn; c != kNone) ble_gap_terminate(c, BLE_ERR_REM_USER_CONN_TERM);
        }
        return nullptr;
    }
    if (auto why = start()) return why;
    s_on = true;
    return advertise();
}

const char* cmd_bt_pair(const Args& args, cJSON* out, Link& from)
{
    if (auto why = start()) return why;
    if (s_conn != kNone) return "a device is connected; turn Bluetooth off first";
    if (ble_svc_gap_device_name_set(args.text("name"))) return "that name does not work";
    s_pair_until = esp_timer_get_time() + args.num("seconds") * 1000000LL;
    s_on         = true;
    return advertise();
}

const char* cmd_bt_press(const Args& args, cJSON* out, Link& from)
{
    const uint16_t conn = s_conn;
    if (conn == kNone || !s_secure) return "no paired device is connected";
    const bool media = std::string_view(args.text("kind")) == "media";
    const int code   = args.num("code");
    if (!media && code > 255) return "a key code is 1 to 255";
    uint8_t down[8] = {}, up[8] = {};
    if (media)
        down[0] = code & 0xFF, down[1] = code >> 8;
    else
        down[2] = code;
    auto send = [&](const uint8_t* report) {
        os_mbuf* m = ble_hs_mbuf_from_flat(report, media ? 2 : 8);
        return m && ble_gatts_notify_custom(conn, media ? s_media_handle : s_keys_handle, m) == 0;
    };
    const bool pressed = send(down);
    vTaskDelay(pdMS_TO_TICKS(args.num("ms")));
    bool released = false;  // a key left down repeats forever on the other side
    for (int i = 0; i < 5 && !released; i++) {
        released = send(up);
        if (!released) vTaskDelay(pdMS_TO_TICKS(20));
    }
    if (!released) ble_gap_terminate(conn, BLE_ERR_REM_USER_CONN_TERM);
    return pressed && released ? nullptr : "sending failed";
}

const char* cmd_bt_status(const Args& args, cJSON* out, Link& from)
{
    cJSON_AddBoolToObject(out, "on", s_on);
    cJSON_AddBoolToObject(out, "pairing", pairing_open());
    cJSON_AddBoolToObject(out, "connected", s_conn != kNone);
    cJSON_AddBoolToObject(out, "ready", s_secure);
    cJSON_AddNumberToObject(out, "paired", s_synced ? bonds() : 0);
    return nullptr;
}

const char* cmd_bt_forget(const Args& args, cJSON* out, Link& from)
{
    if (auto why = start()) return why;
    s_pair_until = 0;
    if (uint16_t c = s_conn; c != kNone) ble_gap_terminate(c, BLE_ERR_REM_USER_CONN_TERM);
    return ble_store_clear() ? "could not forget them" : advertise();
}

}  // namespace body
