// Message framing. No robot code here, so tests/ can run it on a PC.
//
// A frame is: 0x1E, JSON, '*', 8 hex digits of CRC-32 of the JSON, '\n'.
// Log text shares the USB cable and may land next to a frame. 0x1E never appears in logs or in
// JSON, and the CRC rejects a frame that got mixed with something else.
#pragma once
#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include <string_view>

namespace body {

constexpr size_t kMaxFrame = 12 * 1024;

uint32_t crc32(std::string_view data);
std::string encode_frame(std::string_view json);

class FrameReader {
public:
    // Calls on_json once for each complete, undamaged frame.
    void feed(const char* data, size_t size, const std::function<void(std::string&&)>& on_json);
    uint32_t damaged() const { return _damaged; }

private:
    std::string _buf;
    bool _in_frame    = false;
    uint32_t _damaged = 0;
};

std::string base64_encode(const uint8_t* data, size_t size);
bool base64_decode(std::string_view text, std::string& out);

}  // namespace body
