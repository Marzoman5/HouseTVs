#include "frame.h"
#include <cstdio>
#include <cstdlib>

namespace body {

uint32_t crc32(std::string_view data)
{
    uint32_t crc = 0xFFFFFFFF;
    for (unsigned char c : data) {
        crc ^= c;
        for (int i = 0; i < 8; i++) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1)));
    }
    return ~crc;
}

std::string encode_frame(std::string_view json)
{
    char tail[12];
    snprintf(tail, sizeof(tail), "*%08x\n", (unsigned)crc32(json));
    std::string out;
    out.reserve(json.size() + 12);
    out += '\x1e';
    out += json;
    out += tail;
    return out;
}

void FrameReader::feed(const char* data, size_t size, const std::function<void(std::string&&)>& on_json)
{
    for (size_t i = 0; i < size; i++) {
        const char c = data[i];
        if (c == '\x1e') {
            if (_in_frame) _damaged++;
            _in_frame = true;
            _buf.clear();
        } else if (!_in_frame) {
            continue;
        } else if (c == '\n') {
            _in_frame        = false;
            const size_t len = _buf.size();
            if (len < 9 || _buf[len - 9] != '*' ||
                strtoul(_buf.c_str() + len - 8, nullptr, 16) != crc32(std::string_view(_buf).substr(0, len - 9))) {
                _damaged++;
                continue;
            }
            _buf.resize(len - 9);
            on_json(std::move(_buf));
            _buf = {};
        } else if (_buf.size() >= kMaxFrame) {
            _in_frame = false;
            _damaged++;
        } else {
            _buf += c;
        }
    }
}

static const char kB64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

std::string base64_encode(const uint8_t* d, size_t n)
{
    std::string out;
    out.reserve((n + 2) / 3 * 4);
    for (size_t i = 0; i < n; i += 3) {
        const uint32_t v = d[i] << 16 | (i + 1 < n ? d[i + 1] << 8 : 0) | (i + 2 < n ? d[i + 2] : 0);
        out += kB64[v >> 18];
        out += kB64[v >> 12 & 63];
        out += i + 1 < n ? kB64[v >> 6 & 63] : '=';
        out += i + 2 < n ? kB64[v & 63] : '=';
    }
    return out;
}

static int b64_value(char c)
{
    if (c >= 'A' && c <= 'Z') return c - 'A';
    if (c >= 'a' && c <= 'z') return c - 'a' + 26;
    if (c >= '0' && c <= '9') return c - '0' + 52;
    if (c == '+') return 62;
    if (c == '/') return 63;
    return -1;
}

bool base64_decode(std::string_view t, std::string& out)
{
    out.clear();
    if (t.size() % 4) return false;
    out.reserve(t.size() / 4 * 3);
    for (size_t i = 0; i < t.size(); i += 4) {
        const bool last = i + 4 == t.size();
        const int pad   = last ? (t[i + 3] == '=') + (t[i + 3] == '=' && t[i + 2] == '=') : 0;
        uint32_t v      = 0;
        for (int k = 0; k < 4; k++) {
            const int x = k >= 4 - pad ? 0 : b64_value(t[i + k]);
            if (x < 0) return false;
            v = v << 6 | x;
        }
        out += (char)(v >> 16);
        if (pad < 2) out += (char)(v >> 8);
        if (pad < 1) out += (char)v;
    }
    return true;
}

}  // namespace body
