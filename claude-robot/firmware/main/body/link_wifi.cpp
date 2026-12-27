// Commands over Wi-Fi: a WebSocket at ws://<robot>/body.
//
// The robot sends {"ev":"auth","nonce":...}. The PC answers {"auth": hex HMAC-SHA256(token, nonce)}.
// Nothing else is accepted first. The token is made on the robot and can only be read over USB, and the
// server is on from the start. The traffic is not encrypted: use it only on a network you trust.
//
// Without a saved network, or without this one in reach, the robot keeps working over USB and keeps trying.
#include <esp_http_server.h>
#include <esp_log.h>
#include <esp_random.h>
#include <nvs.h>
#include <psa/crypto.h>
#include <esp_event.h>
#include <esp_netif.h>
#include <esp_timer.h>
#include <esp_wifi.h>
#include <algorithm>
#include <cstring>
#include <map>
#include <mutex>
#include <vector>
#include <lwip/sockets.h>
#include <unistd.h>
#include "body.h"

namespace body {

static const char* TAG = "wifi";
static httpd_handle_t s_server;
static std::string s_token;
static bool s_station;

static std::string hex(const uint8_t* d, size_t n)
{
    std::string s;
    char b[3];
    for (size_t i = 0; i < n; i++) s += (snprintf(b, sizeof(b), "%02x", d[i]), b);
    return s;
}

static std::string random_hex()
{
    uint8_t raw[16];
    esp_fill_random(raw, sizeof(raw));
    return hex(raw, sizeof(raw));
}

std::string wifi_token()
{
    return s_token;
}

static void load_token()
{
    nvs_handle_t nvs;
    if (nvs_open("body", NVS_READWRITE, &nvs) != ESP_OK) return;
    char buf[40]  = {};
    size_t length = sizeof(buf);
    if (nvs_get_str(nvs, "token", buf, &length) == ESP_OK && strlen(buf) == 32) {
        s_token = buf;
    } else {
        s_token = random_hex();  // called after Wi-Fi is on, so the random numbers are real
        nvs_set_str(nvs, "token", s_token.c_str());
        nvs_commit(nvs);
    }
    nvs_close(nvs);
}

static std::string expected_answer(const std::string& nonce)
{
    psa_key_attributes_t attr = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&attr, PSA_KEY_TYPE_HMAC);
    psa_set_key_usage_flags(&attr, PSA_KEY_USAGE_SIGN_MESSAGE);
    psa_set_key_algorithm(&attr, PSA_ALG_HMAC(PSA_ALG_SHA_256));
    psa_key_id_t key;
    uint8_t mac[32];
    size_t n = 0;
    if (psa_import_key(&attr, (const uint8_t*)s_token.data(), s_token.size(), &key) != PSA_SUCCESS) return "";
    const auto r = psa_mac_compute(key, PSA_ALG_HMAC(PSA_ALG_SHA_256), (const uint8_t*)nonce.data(), nonce.size(), mac,
                                   sizeof(mac), &n);
    psa_destroy_key(key);
    return r == PSA_SUCCESS ? hex(mac, n) : "";
}

static bool same(const std::string& a, const std::string& b)
{
    if (a.empty() || a.size() != b.size()) return false;
    uint8_t diff = 0;
    for (size_t i = 0; i < a.size(); i++) diff |= a[i] ^ b[i];
    return diff == 0;
}

class WifiLink : public Link {
public:
    explicit WifiLink(int fd) : _fd(fd), nonce(random_hex()) {}
    // Written straight to the socket. The server's own call hands the message to the thread that also receives, so
    // sound going both ways made the two wait for each other and the link stalled for seconds.
    bool send(std::string_view json) override
    {
        std::string f(1, (char)0x81);  // one whole text message
        if (json.size() < 126) {
            f += (char)json.size();
        } else if (json.size() < 65536) {
            f += {(char)126, (char)(json.size() >> 8), (char)json.size()};
        } else {
            return false;
        }
        f.append(json);
        std::lock_guard lock(_sending);
        for (size_t at = 0; at < f.size();) {
            if (closed) return false;
            const int n = ::send(_fd, f.data() + at, f.size() - at, 0);
            if (n <= 0) {  // the PC took nothing for 2 s, or is gone
                closed = true;  // half a message may be out, so nothing sensible can follow
                shutdown(_fd, SHUT_RDWR);
                return false;
            }
            at += n;
        }
        return true;
    }
    // After this returns nobody uses the socket, so its number can be given to another connection.
    void stop()
    {
        closed = true;
        std::lock_guard lock(_sending);
    }
    bool is_usb() const override { return false; }

private:
    const int _fd;
    std::mutex _sending;

public:
    const std::string nonce;
    bool allowed = false;
    std::atomic<bool> closed{false};
};

static std::mutex s_mutex;
static std::map<int, std::shared_ptr<WifiLink>> s_links;

static void on_close(httpd_handle_t, int fd)
{
    std::shared_ptr<WifiLink> link;
    {
        std::lock_guard lock(s_mutex);
        if (auto it = s_links.find(fd); it != s_links.end()) {
            link = it->second;
            s_links.erase(it);
        }
    }
    if (link) link->stop();
    close(fd);
}

static esp_err_t on_connect(httpd_req_t* req)
{
    const int fd = httpd_req_to_sockfd(req);
    // Without this a short message can wait about 50 ms for the PC to confirm the one before.
    const int on = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &on, sizeof(on));
    auto link = std::make_shared<WifiLink>(fd);
    {
        std::lock_guard lock(s_mutex);
        s_links[fd] = link;
    }
    return link->send(R"({"ev":"auth","nonce":")" + link->nonce + R"("})") ? ESP_OK : ESP_FAIL;
}

static esp_err_t on_message(httpd_req_t* req)
{
    const int fd       = httpd_req_to_sockfd(req);
    httpd_ws_frame_t f = {};
    if (httpd_ws_recv_frame(req, &f, 0) != ESP_OK || f.len > kMaxFrame) return ESP_FAIL;
    std::string text(f.len, 0);
    f.payload = (uint8_t*)text.data();
    if (f.len && httpd_ws_recv_frame(req, &f, f.len) != ESP_OK) return ESP_FAIL;
    if (f.type != HTTPD_WS_TYPE_TEXT) return ESP_OK;

    std::shared_ptr<WifiLink> link;
    {
        std::lock_guard lock(s_mutex);
        if (auto it = s_links.find(fd); it != s_links.end()) link = it->second;
    }
    if (!link) return ESP_FAIL;
    if (link->allowed) {
        queue_request(std::move(text), link);
        return ESP_OK;
    }
    cJSON* m          = cJSON_ParseWithLength(text.c_str(), text.size());
    const cJSON* a    = cJSON_GetObjectItemCaseSensitive(m, "auth");
    link->allowed     = cJSON_IsString(a) && same(expected_answer(link->nonce), a->valuestring);
    cJSON_Delete(m);
    if (!link->allowed) {
        ESP_LOGW(TAG, "refused a client with the wrong token");
        return ESP_FAIL;  // closes the connection
    }
    return link->send(R"({"ev":"auth.ok"})") ? ESP_OK : ESP_FAIL;
}

void wifi_serve()
{
    if (s_server || !s_station) return;
    httpd_config_t config   = HTTPD_DEFAULT_CONFIG();
    config.stack_size       = 7 * 1024;
    config.max_open_sockets = 3;
    config.lru_purge_enable = true;
    config.close_fn         = on_close;
    config.send_wait_timeout = 2;
    if (httpd_start(&s_server, &config) != ESP_OK) {
        ESP_LOGE(TAG, "server did not start");
        return;
    }
    httpd_uri_t uri  = {};
    uri.uri          = "/body";
    uri.method       = HTTP_GET;
    uri.handler      = on_message;
    uri.is_websocket = true;
    uri.ws_post_handshake_cb = on_connect;  // since ESP-IDF 6 the handler itself is not called for this
    ESP_ERROR_CHECK(httpd_register_uri_handler(s_server, &uri));
}

/* ---- The network: tries the saved ones in turn, for as long as it takes ---- */
struct Network {
    std::string name, password;
};
static std::vector<Network> s_networks;
static size_t s_try;
static int s_failed;
static std::atomic<uint32_t> s_ip{0};
static esp_timer_handle_t s_again;

static void load_networks()
{
    nvs_handle_t nvs;
    if (nvs_open("wifi", NVS_READONLY, &nvs) != ESP_OK) return;
    for (int i = 0; i < 10; i++) {
        const std::string n = i ? std::to_string(i) : "";
        char name[33], password[65];
        size_t a = sizeof(name), b = sizeof(password);
        if (nvs_get_str(nvs, ("ssid" + n).c_str(), name, &a) == ESP_OK &&
            nvs_get_str(nvs, ("password" + n).c_str(), password, &b) == ESP_OK)
            s_networks.push_back({name, password});
    }
    nvs_close(nvs);
}

static void join(void* = nullptr)
{
    const Network& n = s_networks[s_try];
    wifi_config_t c  = {};
    memcpy(c.sta.ssid, n.name.data(), std::min(n.name.size(), sizeof(c.sta.ssid)));
    memcpy(c.sta.password, n.password.data(), std::min(n.password.size(), sizeof(c.sta.password)));
    // Every channel, then the strongest: a house may have several boxes with one name.
    c.sta.scan_method        = WIFI_ALL_CHANNEL_SCAN;
    c.sta.sort_method        = WIFI_CONNECT_AP_BY_SIGNAL;
    c.sta.sae_pwe_h2e        = WPA3_SAE_PWE_BOTH;
    if (esp_wifi_set_config(WIFI_IF_STA, &c) != ESP_OK || esp_wifi_connect() != ESP_OK) esp_timer_start_once(s_again, 1000000);
}

static void on_wifi(void*, esp_event_base_t base, int32_t id, void* data)
{
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        s_ip     = static_cast<ip_event_got_ip_t*>(data)->ip_info.ip.addr;
        s_failed = 0;
        ESP_LOGI(TAG, "connected");
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        join();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        ESP_LOGW(TAG, "%s, reason %d", s_ip ? "lost the network" : "could not join",
                 static_cast<wifi_event_sta_disconnected_t*>(data)->reason);
        s_ip = 0;
        // The same one again first; the next one after two failures. At once, then no slower than every 3 s.
        if (++s_failed % 2 == 0) s_try = (s_try + 1) % s_networks.size();
        esp_timer_stop(s_again);
        esp_timer_start_once(s_again, s_failed < 3 ? 100000 : 3000000);
    }
}

bool wifi_state(std::string& ip, int& rssi)
{
    const uint32_t a = s_ip;
    if (!a) return false;
    char text[16];
    snprintf(text, sizeof(text), "%u.%u.%u.%u", unsigned(a & 255), unsigned(a >> 8 & 255), unsigned(a >> 16 & 255), unsigned(a >> 24));
    ip = text;
    esp_wifi_sta_get_rssi(&rssi);
    return true;
}

void wifi_start()
{
    load_networks();
    const esp_timer_create_args_t again = {.callback = join, .arg = nullptr, .dispatch_method = ESP_TIMER_TASK, .name = "wifi", .skip_unhandled_events = false};
    const wifi_init_config_t init       = WIFI_INIT_CONFIG_DEFAULT();
    if (esp_netif_init() != ESP_OK || esp_event_loop_create_default() != ESP_OK || esp_timer_create(&again, &s_again) != ESP_OK ||
        esp_wifi_init(&init) != ESP_OK) {
        ESP_LOGE(TAG, "Wi-Fi did not start; USB still works");
        return;
    }
    esp_netif_set_hostname(esp_netif_create_default_wifi_sta(), "claude-robot");
    esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_wifi, nullptr);
    esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_wifi, nullptr);
    esp_wifi_set_storage(WIFI_STORAGE_RAM);
    esp_wifi_set_mode(WIFI_MODE_STA);
    if (s_networks.empty()) {
        ESP_LOGW(TAG, "no saved network; USB only");
        load_token();
        return;
    }
    esp_wifi_start();
    // Saving power adds 100 to 300 ms to every reply, too slow for speech.
    esp_wifi_set_ps(WIFI_PS_NONE);
    load_token();
    s_station = true;
    wifi_serve();  // at every start, so that a robot without a cable comes back by itself; the key is still needed
}

}  // namespace body
