#include "command.h"
#include <cmath>
#include <cstring>

namespace body {

#include "commands_gen.inc"

const Arg* Args::find(const char* name) const
{
    for (int i = 0; i < _count; i++)
        if (!strcmp(_spec[i].name, name)) return &_spec[i];
    return nullptr;
}

int Args::num(const char* name) const
{
    const cJSON* v = cJSON_GetObjectItemCaseSensitive(_json, name);
    if (cJSON_IsBool(v)) return cJSON_IsTrue(v);
    if (cJSON_IsNumber(v)) return v->valueint;
    const Arg* a = find(name);
    return a ? a->default_num : 0;
}

const char* Args::text(const char* name) const
{
    const cJSON* v = cJSON_GetObjectItemCaseSensitive(_json, name);
    if (cJSON_IsString(v)) return v->valuestring;
    const Arg* a = find(name);
    return a && a->default_text ? a->default_text : "";
}

static bool in_options(const char* options, const char* value)
{
    const size_t n = strlen(value);
    if (n == 0 || strchr(value, '|')) return false;
    for (const char* p = options; p; p = strchr(p, '|') ? strchr(p, '|') + 1 : nullptr)
        if (!strncmp(p, value, n) && (p[n] == '|' || p[n] == 0)) return true;
    return false;
}

static std::string check_value(const Arg& a, const cJSON* v)
{
    const std::string name = a.name;
    switch (a.type) {
        case Type::Bool:
            return cJSON_IsBool(v) ? "" : name + " must be true or false";
        case Type::Int:
            if (!cJSON_IsNumber(v) || std::floor(v->valuedouble) != v->valuedouble) return name + " must be a whole number";
            if (v->valuedouble < a.min || v->valuedouble > a.max)
                return name + " must be " + std::to_string(a.min) + " to " + std::to_string(a.max);
            return "";
        case Type::String:
            if (!cJSON_IsString(v)) return name + " must be text";
            return strlen(v->valuestring) <= (size_t)a.max ? "" : name + " is longer than " + std::to_string(a.max);
        case Type::Enum:
            return cJSON_IsString(v) && in_options(a.options, v->valuestring) ? "" : name + " must be one of " + a.options;
    }
    return "bad table";
}

static std::string check_args(const Command& c, const cJSON* args)
{
    if (args && !cJSON_IsObject(args)) return "args must be an object";
    for (const cJSON* v = args ? args->child : nullptr; v; v = v->next) {
        bool known = false;
        for (int i = 0; i < c.arg_count; i++) known |= !strcmp(c.args[i].name, v->string);
        if (!known) return std::string("unknown argument ") + v->string;
    }
    for (int i = 0; i < c.arg_count; i++) {
        const cJSON* v = cJSON_GetObjectItemCaseSensitive(args, c.args[i].name);
        if (!v) {
            if (c.args[i].required) return std::string("missing argument ") + c.args[i].name;
            continue;
        }
        if (auto why = check_value(c.args[i], v); !why.empty()) return why;
    }
    return "";
}

std::string run_command(const std::string& request, Link& from, bool greeted)
{
    cJSON* req   = cJSON_ParseWithLength(request.c_str(), request.size());
    cJSON* reply = cJSON_CreateObject();
    cJSON* out   = cJSON_CreateObject();
    std::string error;

    const cJSON* id   = cJSON_GetObjectItemCaseSensitive(req, "id");
    const cJSON* name = cJSON_GetObjectItemCaseSensitive(req, "cmd");
    if (cJSON_IsNumber(id)) cJSON_AddNumberToObject(reply, "id", id->valuedouble);

    if (!cJSON_IsString(name)) {
        error = "not a command";
    } else {
        const Command* c = nullptr;
        for (const auto& k : kCommands)
            if (!strcmp(k.name, name->valuestring)) c = &k;
        const cJSON* args = cJSON_GetObjectItemCaseSensitive(req, "args");
        if (!greeted && strcmp(name->valuestring, "sys.hello")) {
            error = kSayHello;
        } else if (!c) {
            error = std::string("unknown command ") + name->valuestring;
        } else if (c->usb_only && !from.is_usb()) {
            error = "only over USB";
        } else if (error = check_args(*c, args); error.empty()) {
            if (const char* why = c->run(Args(args, c->args, c->arg_count), out, from)) error = why;
        }
    }

    cJSON_AddBoolToObject(reply, "ok", error.empty());
    if (error.empty()) {
        cJSON_AddItemToObject(reply, "result", out);
    } else {
        cJSON_AddStringToObject(reply, "error", error.c_str());
        cJSON_Delete(out);
    }
    char* text = cJSON_PrintUnformatted(reply);
    std::string result = text ? text : R"({"ok":false,"error":"out of memory"})";
    cJSON_free(text);
    cJSON_Delete(reply);
    cJSON_Delete(req);
    return result;
}

int protocol_version()
{
    return kProtocol;
}

int command_count()
{
    return sizeof(kCommands) / sizeof(kCommands[0]);
}

}  // namespace body
