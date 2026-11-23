#!/usr/bin/env python3
"""Self-check: run proxy.py against a real Lean project; hovers and signature help must carry the goal.
Usage: python3 test_proxy.py /path/to/lean/project   (needs Mathlib built there)
"""
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from proxy import make_writer, read_msg  # noqa: E402

project = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
uri = (project / "ProxySelfTest.lean").as_uri()  # not written to disk; content goes via didOpen
src = """import Mathlib

example (a b : ℕ) (ha : Even a) (hb : Even b) : Even (a + b) := by
  obtain ⟨x, hx⟩ := ha
  obtain ⟨y, hy⟩ := hb
  use x + y
  rw [hx, hy]
  ring
"""

proxy = subprocess.Popen([sys.executable, str(pathlib.Path(__file__).with_name("proxy.py"))],
                         cwd=project, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
send = make_writer(proxy.stdin)


def wait_for(pred):
    while (msg := read_msg(proxy.stdout)) is not None:
        if "method" in msg and "id" in msg:  # server->client request: answer so it doesn't block
            send({"jsonrpc": "2.0", "id": msg["id"], "result": None})
        elif pred(msg):
            return msg
    sys.exit("proxy exited early")


def ask(req_id, method, line, char):
    send({"jsonrpc": "2.0", "id": req_id, "method": method,
          "params": {"textDocument": {"uri": uri}, "position": {"line": line, "character": char}}})
    return wait_for(lambda m: m.get("id") == req_id)


send({"jsonrpc": "2.0", "id": 0, "method": "initialize",
      "params": {"processId": None, "rootUri": project.as_uri(), "capabilities": {}}})
init = wait_for(lambda m: m.get("id") == 0)
assert "signatureHelpProvider" in init["result"]["capabilities"], init
send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
send({"jsonrpc": "2.0", "method": "textDocument/didOpen",
      "params": {"textDocument": {"uri": uri, "languageId": "lean4", "version": 1, "text": src}}})
wait_for(lambda m: m.get("method") == "$/lean/fileProgress" and not m["params"]["processing"])

hover = ask(1, "textDocument/hover", 6, 4)["result"]["contents"]["value"]  # on `rw [hx, hy]`
assert "⊢" in hover and "hx : a = x + x" in hover, hover
assert "⊢" not in str(ask(2, "textDocument/hover", 0, 2).get("result"))  # `import`: normal hover

sig = ask(3, "textDocument/signatureHelp", 6, 4)["result"]["signatures"][0]  # cursor on `rw [hx, hy]`
assert sig["label"] == "⊢ a + b = x + y + (x + y)", sig
assert "hx : a = x + x" in sig["documentation"]["value"], sig
assert ask(4, "textDocument/signatureHelp", 0, 2)["result"] is None  # `import`: no popup
term = ask(6, "textDocument/signatureHelp", 2, 15)["result"]  # on `ℕ` in `(a b : ℕ)`: expected type
assert term and term["signatures"][0]["label"].startswith("⊢ Type"), term
done = ask(5, "textDocument/signatureHelp", 7, 6)["result"]  # end of `ring`
assert done["signatures"][0]["label"] == "No goals", done

send({"jsonrpc": "2.0", "id": 9, "method": "shutdown"})
wait_for(lambda m: m.get("id") == 9)
send({"jsonrpc": "2.0", "method": "exit"})
proxy.wait(timeout=30)
print("OK\n--- signature popup ---\n" + sig["label"] + "\n" + sig["documentation"]["value"])
