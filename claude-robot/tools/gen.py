#!/usr/bin/env python3
"""Turns protocol/commands.json into the robot's command table and docs/COMMANDS.md.

  python tools/gen.py           write the files
  python tools/gen.py --check   fail if they are out of date
"""
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SOURCE = os.path.join(ROOT, "protocol", "commands.json")
TABLE = os.path.join(ROOT, "firmware", "main", "body", "commands_gen.inc")
DOCS = os.path.join(ROOT, "docs", "COMMANDS.md")
TYPES = {"int": "Int", "bool": "Bool", "string": "String", "enum": "Enum"}


def load():
    with open(SOURCE, encoding="utf-8") as f:
        spec = json.load(f)
    names = [c["name"] for c in spec["commands"]]
    if len(set(names)) != len(names):
        raise SystemExit("A command name is used twice.")
    for c in spec["commands"]:
        if not c.get("doc"):
            raise SystemExit(f"{c['name']}: no doc")
        for a in c["args"]:
            where = f"{c['name']}.{a['name']}"
            if a["type"] not in TYPES:
                raise SystemExit(f"{where}: unknown type {a['type']}")
            if a["type"] == "int" and not ("min" in a and "max" in a and a["min"] < a["max"]):
                raise SystemExit(f"{where}: a number needs min and max")
            if a["type"] == "string" and "max" not in a:
                raise SystemExit(f"{where}: a string needs a max length")
            if a["type"] == "enum" and not a.get("options"):
                raise SystemExit(f"{where}: an enum needs options")
    return spec


def handler(name):
    return "cmd_" + name.replace(".", "_")


def table(spec):
    q = json.dumps
    out = ["// Generated from protocol/commands.json by tools/gen.py. Do not edit.",
           f"inline constexpr int kProtocol = {spec['protocol']};", ""]
    for c in spec["commands"]:
        out.append(f"const char* {handler(c['name'])}(const Args& args, cJSON* out, Link& from);")
    out.append("")
    for c in spec["commands"]:
        if not c["args"]:
            continue
        out.append(f"static constexpr Arg {handler(c['name'])}_args[] = {{")
        for a in c["args"]:
            lo, hi = a.get("min", 0), a.get("max", 0)
            opts = q("|".join(a["options"])) if a["type"] == "enum" else "nullptr"
            d = a.get("default")
            text = q(d) if isinstance(d, str) else "nullptr"
            num = int(d) if isinstance(d, (int, bool)) else 0
            out.append(f"    {{{q(a['name'])}, Type::{TYPES[a['type']]}, {lo}, {hi}, {opts}, "
                       f"{'true' if d is None else 'false'}, {num}, {text}}},")
        out.append("};")
    out += ["", "static constexpr Command kCommands[] = {"]
    for c in spec["commands"]:
        h = handler(c["name"])
        args = f"{h}_args, {len(c['args'])}" if c["args"] else "nullptr, 0"
        out.append(f"    {{{q(c['name'])}, {h}, {args}, {'true' if c.get('usb_only') else 'false'}}},")
    out += ["};", ""]
    return "\n".join(out)


def docs(spec):
    out = ["# Commands", "", "Generated from `protocol/commands.json` by `tools/gen.py`. Do not edit.", "",
           "The robot refuses unknown commands, unknown or missing arguments, and values outside the limits.", "",
           "| Command | Arguments | What it does |", "|---|---|---|"]
    for c in spec["commands"]:
        args = []
        for a in c["args"]:
            if a["type"] == "int":
                t = f"{a['min']} to {a['max']}"
            elif a["type"] == "enum":
                t = ", ".join(a["options"])
            elif a["type"] == "string":
                t = f"text, up to {a['max']} bytes"
            else:
                t = "true or false"
            d = f"; default {a['default']}" if "default" in a else ""
            args.append(f"`{a['name']}` ({t}{d})")
        note = " USB only." if c.get("usb_only") else ""
        out.append(f"| `{c['name']}` | {'<br>'.join(args) or 'none'} | {c['doc']}{note} |")
    out += ["", "## Events", "", "| Event | What it means |", "|---|---|"]
    out += [f"| `{e['name']}` | {e['doc']} |" for e in spec["events"]]
    return "\n".join(out) + "\n"


def main():
    spec = load()
    stale = []
    for path, text in ((TABLE, table(spec)), (DOCS, docs(spec))):
        old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
        if old == text:
            continue
        stale.append(os.path.relpath(path, ROOT))
        if "--check" not in sys.argv:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
    if stale and "--check" in sys.argv:
        raise SystemExit(f"Out of date: {', '.join(stale)}. Run python tools/gen.py")
    print("Wrote " + ", ".join(stale) if stale else "Up to date.")


if __name__ == "__main__":
    main()
