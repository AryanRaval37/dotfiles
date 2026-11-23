#!/usr/bin/env python3
"""LSP proxy between an editor and `lake serve` that shows the Lean goal state in popups.

- Signature help: we advertise signatureHelpProvider and answer every textDocument/signatureHelp
  with the goal at that position. With Zed's `auto_signature_help`, that popup follows the cursor.
- Hover: the goal is put at the top of hover popups.
Goals come from Lean's built-in `$/lean/plainGoal`. Everything else passes through unchanged.
Usage (Zed): lsp.lean4-lsp.binary = { path: python3, arguments: [this file] }
"""
import json
import os
import shutil
import subprocess
import sys
import threading

HOVER_PREFIX = "goal-hover-"
SIG_PREFIX = "goal-sig-"
TERM_PREFIX = "goal-term-"  # fallback outside tactic proofs: expected type of the term under the cursor


def read_msg(stream):
    """Read one Content-Length framed LSP message; None on EOF."""
    length = None
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            break
        name, _, value = line.decode("ascii").partition(":")
        if name.lower() == "content-length":
            length = int(value)
    return json.loads(stream.read(length))


def make_writer(stream):
    lock = threading.Lock()  # two threads may write to the server

    def write(msg):
        body = json.dumps(msg).encode("utf-8")
        with lock:
            stream.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
            stream.flush()

    return write


def find_lake():
    # Zed starts us with a minimal env, so PATH may lack elan
    lake = shutil.which("lake") or os.path.expanduser("~/.elan/bin/lake")
    if not os.path.exists(lake):
        sys.exit("lean-goal-proxy: could not find `lake` on PATH or in ~/.elan/bin")
    return lake


def merge_hover(hover_msg, goal_msg):
    goal = goal_msg.get("result")
    rendered = goal.get("rendered") if isinstance(goal, dict) else None
    if not rendered:
        return hover_msg
    result = hover_msg.get("result")
    contents = result.get("contents") if isinstance(result, dict) else None
    old = contents.get("value", "") if isinstance(contents, dict) else ""
    value = rendered + ("\n\n---\n\n" + old if old else "")
    new_result = dict(result) if isinstance(result, dict) else {}
    new_result["contents"] = {"kind": "markdown", "value": value}
    return {"jsonrpc": "2.0", "id": hover_msg["id"], "result": new_result}


def goal_signature(goal_result):
    """plainGoal / plainTermGoal result -> SignatureHelp. Label = first goal's target line, docs = all goals."""
    if not isinstance(goal_result, dict):
        return None  # no goal here: no popup
    if "goal" in goal_result:  # plainTermGoal has a single `goal`
        goal_result = {"goals": [goal_result["goal"]]}
    goals = goal_result.get("goals") or []
    if not goals:
        return {"signatures": [{"label": "No goals"}], "activeSignature": 0}
    target = next((l for l in reversed(goals[0].splitlines()) if l.startswith("⊢")), goals[0])
    if len(goals) > 1:
        target += f"   (+{len(goals) - 1} more)"
    docs = "\n\n".join(f"```lean\n{g}\n```" for g in goals)
    return {"signatures": [{"label": target, "documentation": {"kind": "markdown", "value": docs}}],
            "activeSignature": 0}


def main():
    server = subprocess.Popen(
        [find_lake(), "serve", "--"] + sys.argv[1:],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    to_server = make_writer(server.stdin)
    to_client = make_writer(sys.stdout.buffer)
    pending = {}  # hover goal id -> {"hover": msg|None, "goal": msg|None}
    pending_lock = threading.Lock()
    init_id = []  # id of the client's `initialize`, so we can add signatureHelpProvider to the reply
    sig_params = {}  # signatureHelp id (json) -> position params, kept for the term-goal fallback

    def settle(key, slot, msg):
        with pending_lock:
            entry = pending[key]
            entry[slot] = msg
            if entry["hover"] is None or entry["goal"] is None:
                return
            del pending[key]
        to_client(merge_hover(entry["hover"], entry["goal"]))

    def server_to_client():
        while (msg := read_msg(server.stdout)) is not None:
            if "method" not in msg and "id" in msg:
                mid = msg["id"]
                if isinstance(mid, str) and mid.startswith(SIG_PREFIX):
                    raw_id = mid[len(SIG_PREFIX):]
                    if msg.get("result") is None:  # not in a tactic proof: try the term's expected type
                        to_server({"jsonrpc": "2.0", "id": TERM_PREFIX + raw_id,
                                   "method": "$/lean/plainTermGoal", "params": sig_params[raw_id]})
                        continue
                    sig_params.pop(raw_id, None)
                    to_client({"jsonrpc": "2.0", "id": json.loads(raw_id), "result": goal_signature(msg["result"])})
                    continue
                if isinstance(mid, str) and mid.startswith(TERM_PREFIX):
                    raw_id = mid[len(TERM_PREFIX):]
                    sig_params.pop(raw_id, None)
                    to_client({"jsonrpc": "2.0", "id": json.loads(raw_id), "result": goal_signature(msg.get("result"))})
                    continue
                if isinstance(mid, str) and mid.startswith(HOVER_PREFIX):
                    settle(mid, "goal", msg)
                    continue
                key = HOVER_PREFIX + json.dumps(mid)
                if key in pending:
                    settle(key, "hover", msg)
                    continue
                if init_id and mid == init_id[0] and isinstance(msg.get("result"), dict):
                    caps = msg["result"].setdefault("capabilities", {})
                    caps["signatureHelpProvider"] = {"triggerCharacters": [" "], "retriggerCharacters": [" "]}
            to_client(msg)
        os._exit(server.wait() or 0)

    threading.Thread(target=server_to_client, daemon=True).start()

    while (msg := read_msg(sys.stdin.buffer)) is not None:
        method = msg.get("method")
        if method == "initialize":
            init_id.append(msg["id"])
            to_server(msg)
        elif method in ("textDocument/hover", "textDocument/signatureHelp") and "id" in msg:
            p = msg["params"]
            if method == "textDocument/hover":
                key = HOVER_PREFIX + json.dumps(msg["id"])
                with pending_lock:
                    pending[key] = {"hover": None, "goal": None}
                to_server(msg)
            else:  # answered entirely by us from the goal
                key = SIG_PREFIX + json.dumps(msg["id"])
            params = {"textDocument": p["textDocument"], "position": p["position"]}
            if method == "textDocument/signatureHelp":
                sig_params[json.dumps(msg["id"])] = params
            to_server({"jsonrpc": "2.0", "id": key, "method": "$/lean/plainGoal", "params": params})
        else:
            to_server(msg)
    server.stdin.close()
    sys.exit(server.wait())


if __name__ == "__main__":
    main()
