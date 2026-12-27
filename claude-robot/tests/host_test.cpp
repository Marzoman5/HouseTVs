// Runs the robot's framing and command checks on the PC. Built and run by tests/test_protocol.py.
#include <cstdio>
#include <cstdlib>
#include "body/command.h"
#include "body/frame.h"

using namespace body;
static int failed = 0;
#define CHECK(x) \
    if (!(x)) failed++, printf("FAILED line %d: %s\n", __LINE__, #x)

struct FakeLink : Link {
    bool usb = true;
    bool send(std::string_view) override { return true; }
    bool is_usb() const override { return usb; }
};

namespace body {
static int ran = 0;
#include "host_stubs.inc"
}  // namespace body

static bool ok(const char* json, bool usb = true)
{
    FakeLink link;
    link.usb = usb;
    return run_command(json, link).find("\"ok\":true") != std::string::npos;
}

int main()
{
    CHECK(crc32("123456789") == 0xCBF43926);

    FrameReader r;
    std::string got;
    int n      = 0;
    auto take  = [&](std::string&& s) { got = s, n++; };
    auto frame = encode_frame(R"({"a":1})");
    std::string mixed = "I (12) boot: ha" + frame + "lf a log line\n" + frame;
    for (char c : mixed) r.feed(&c, 1, take);
    CHECK(n == 2 && got == R"({"a":1})" && r.damaged() == 0);

    auto bad = frame;
    bad[3] ^= 1;
    r.feed(bad.data(), bad.size(), take);
    CHECK(n == 2 && r.damaged() == 1);
    std::string cut = frame.substr(0, 5) + frame;
    r.feed(cut.data(), cut.size(), take);
    CHECK(n == 3 && r.damaged() == 2);
    std::string huge = "\x1e" + std::string(kMaxFrame + 50, 'x') + "\n" + frame;
    r.feed(huge.data(), huge.size(), take);
    CHECK(n == 4);

    for (int len = 0; len < 9; len++) {
        std::string raw("\x00\xff\x10hello!", 9), back;
        raw.resize(len);
        CHECK(base64_decode(base64_encode((const uint8_t*)raw.data(), len), back) && back == raw);
    }
    FakeLink stranger;
    CHECK(run_command(R"({"cmd":"sys.beat"})", stranger, false).find(kSayHello) != std::string::npos);
    CHECK(run_command(R"({"cmd":"sys.hello"})", stranger, false).find(kSayHello) == std::string::npos);
    std::string out;
    CHECK(!base64_decode("abc", out) && !base64_decode("ab=c", out) && !base64_decode("a?cd", out));

    CHECK(ok(R"({"id":1,"cmd":"head.move","args":{"yaw":10,"pitch":45}})"));
    ran = 0;
    CHECK(!ok(R"({"cmd":"head.move","args":{"yaw":181,"pitch":45}})"));
    CHECK(!ok(R"({"cmd":"head.move","args":{"yaw":0,"pitch":4}})"));
    CHECK(!ok(R"({"cmd":"head.move","args":{"yaw":0,"pitch":86}})"));
    CHECK(!ok(R"({"cmd":"head.move","args":{"yaw":1e99,"pitch":45}})"));
    CHECK(!ok(R"({"cmd":"head.move","args":{"yaw":1.5,"pitch":45}})"));
    CHECK(!ok(R"({"cmd":"head.move","args":{"yaw":"10","pitch":45}})"));
    CHECK(!ok(R"({"cmd":"head.move","args":{"yaw":10}})"));
    CHECK(!ok(R"({"cmd":"head.move","args":{"yaw":10,"pitch":45,"force":1}})"));
    CHECK(!ok(R"({"cmd":"head.move","args":[1,2]})"));
    CHECK(!ok(R"({"cmd":"lights.set","args":{"r":169,"g":0,"b":0}})"));
    CHECK(!ok(R"({"cmd":"face.emotion","args":{"name":"hap"}})"));
    CHECK(!ok(R"({"cmd":"face.emotion","args":{"name":"happy|sad"}})"));
    CHECK(!ok(R"({"cmd":"nope"})") && !ok("not json") && !ok("[]") && !ok(""));
    CHECK(!ok(R"({"cmd":"sys.token"})", false));
    CHECK(ran == 0);  // nothing refused ever reached a handler
    CHECK(ok(R"({"cmd":"face.emotion","args":{"name":"sleepy"}})") && ok(R"({"cmd":"sys.token"})"));

    printf(failed ? "%d failed\n" : "all passed\n", failed);
    return failed != 0;
}
