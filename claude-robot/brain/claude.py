"""A long-running Claude Code session with only the robot's tools and web search.

It uses the Claude Code sign-in already on this PC. No key is stored here.
"""
import json
import os
import queue
import shutil
import subprocess
import threading
import time


class ExtraTools(Exception):
    """The session has tools it should not have. Never carry on from this."""


class Claude:
    def __init__(self, home, prompt, tools_url, tool_names, model="claude-opus-5-6", effort="low"):
        work = os.path.join(home, "work")  # empty, so no project files or rules are picked up
        os.makedirs(work, exist_ok=True)
        prompt_file, mcp_file = os.path.join(home, "prompt.txt"), os.path.join(home, "mcp.json")
        with open(prompt_file, "w", encoding="utf-8") as f:
            f.write(prompt)
        with open(mcp_file, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"robot": {"type": "http", "url": tools_url}}}, f)
        self._expected = {"WebSearch"} | {f"mcp__robot__{n}" for n in tool_names}
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        env["ENABLE_TOOL_SEARCH"] = "false"
        self._p = subprocess.Popen(
            [shutil.which("claude"), "-p", "--verbose", "--input-format", "stream-json", "--output-format",
             "stream-json", "--model", model, "--effort", effort, "--system-prompt-file", prompt_file,
             "--tools", "WebSearch", "--mcp-config", mcp_file, "--strict-mcp-config", "--setting-sources", "",
             "--disable-slash-commands", "--no-session-persistence", "--permission-mode", "dontAsk",
             "--allowedTools", "WebSearch,mcp__robot"],
            cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._lines, self._errors = queue.Queue(), []
        self.tools, self.on_tool = None, lambda name, given: None
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=lambda: self._errors.extend(self._p.stderr), daemon=True).start()

    def _read(self):
        for line in self._p.stdout:
            try:
                self._lines.put(json.loads(line))
            except ValueError:
                pass
        self._lines.put(None)

    def ask(self, text, timeout=120):
        """Send one message. Yields each piece of spoken text as soon as it is complete."""
        began = time.time()
        self._p.stdin.write(json.dumps(
            {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}) + "\n")
        self._p.stdin.flush()
        while True:
            try:
                m = self._lines.get(timeout=timeout)
            except queue.Empty:
                raise RuntimeError(f"Claude did not answer in {timeout} s") from None
            if m is None:
                raise RuntimeError("Claude stopped: " + "".join(self._errors)[-500:])
            if m.get("type") == "system" and m.get("subtype") == "init":
                self.tools = set(m["tools"])
                if self.tools - self._expected:
                    self.close()
                    raise ExtraTools(f"refusing to run with extra tools: {sorted(self.tools - self._expected)}")
            elif m.get("type") == "assistant":
                for block in m["message"]["content"]:
                    if block["type"] == "text" and block["text"].strip():
                        yield block["text"].strip()
                    elif block["type"] == "tool_use":
                        self.on_tool(block["name"].split("__")[-1], block["input"])
                        print(f"  [{time.time() - began:.1f} s] {block['name'].split('__')[-1]} {json.dumps(block['input'])[:120]}", flush=True)
            elif m.get("type") == "result":
                if m.get("is_error"):
                    raise RuntimeError(f"Claude: {m.get('result') or m.get('subtype')}")
                return

    def close(self):
        try:
            self._p.stdin.close()
        except OSError:
            pass
        try:
            self._p.wait(5)
        except subprocess.TimeoutExpired:
            self._p.kill()
