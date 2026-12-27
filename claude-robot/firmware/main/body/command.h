// The command table and its argument checks. No robot code here, so tests/ can run it on a PC.
#pragma once
#include <cJSON.h>
#include <string>
#include <string_view>

namespace body {

// Somewhere a command came from and its reply goes to: the USB cable or a Wi-Fi client.
class Link {
public:
    virtual ~Link()                          = default;
    virtual bool send(std::string_view json) = 0;
    virtual bool is_usb() const              = 0;
};

enum class Type { Int, Bool, String, Enum };

struct Arg {
    const char* name;
    Type type;
    int min;
    int max;  // for a string, the longest length in bytes
    const char* options;
    bool required;
    int default_num;
    const char* default_text;
};

// Arguments that have already passed every check in the table.
class Args {
public:
    Args(const cJSON* json, const Arg* spec, int count) : _json(json), _spec(spec), _count(count) {}
    int num(const char* name) const;
    bool on(const char* name) const { return num(name) != 0; }
    const char* text(const char* name) const;

private:
    const Arg* find(const char* name) const;
    const cJSON* _json;
    const Arg* _spec;
    int _count;
};

// A handler fills `out` and returns nullptr, or returns why it could not do it.
using Handler = const char* (*)(const Args& args, cJSON* out, Link& from);

struct Command {
    const char* name;
    Handler run;
    const Arg* args;
    int arg_count;
    bool usb_only;
};

constexpr const char* kSayHello = "say hello first";  // the PC side waits for these exact words

// Checks one request, runs it, and returns the reply as JSON.
std::string run_command(const std::string& request, Link& from, bool greeted = true);
int command_count();
int protocol_version();

}  // namespace body
