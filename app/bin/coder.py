"""The coding part: it starts the person's own Claude Code, as Anthropic has published it, in a folder and speaks with
it in lines of JSON (`claude -p --input-format stream-json --output-format stream-json`). It asks the person before
every step that needs a yes. Signing in happens in Claude Code itself, never here."""
import base64, difflib, json, mimetypes, os, re, shutil, signal, subprocess, threading, time, uuid

import marks

tell = keep = None; BASE = ""; runs = {}; lock = threading.RLock(); talks = {}
KEEP_AWAKE = 1200                                    # so long a program that has nothing to do stays in memory


def begin(t, k, home):
    global tell, keep, BASE
    tell, keep, BASE = t, k, os.path.join(home, "code"); os.makedirs(BASE, exist_ok=True); threading.Thread(target=doze, daemon=True).start()


def program():
    for p in (os.environ.get("CLAUDE_TRY") or "", shutil.which("claude") or "", *map(os.path.expanduser, ("~/.local/bin/claude", "~/.claude/local/claude", "/usr/local/bin/claude"))):
        if p and os.access(p, os.X_OK): return p
    return ""


def env():
    e = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CHAT_LIBS")}; e["PATH"] = os.path.expanduser("~/.local/bin") + ":" + e.get("PATH", "/usr/bin:/bin"); return e


def prog(q):
    p = program()
    if not p: return {"path": ""}
    o = {"path": p, "in": False, "how": "", "version": ""}
    try: o["version"] = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=20, env=env()).stdout.split(" ")[0].strip()
    except (OSError, subprocess.SubprocessError): pass
    try: d = json.loads(subprocess.run([p, "auth", "status"], capture_output=True, text=True, timeout=20, env=env()).stdout); o["in"] = bool(d.get("loggedIn")); o["how"] = d.get("authMethod") or ""
    except (OSError, ValueError, subprocess.SubprocessError): o["in"] = True          # an older one, which cannot tell
    return o


# ---- talks
def path(i):
    if not re.fullmatch(r"[0-9a-f-]{8,40}", i): raise ValueError("There is no such chat")
    return os.path.join(BASE, i + ".json")


def get(i):
    with lock:
        if i not in talks: talks[i] = json.load(open(path(i)))
        return talks[i]


def head(c): return {k: c.get(k) for k in ("id", "title", "folder", "model", "mode", "effort", "at")}
def store(c):
    with lock: keep(path(c["id"]), c)


def works(q):
    o = []
    for f in os.listdir(BASE):
        if not f.endswith(".json"): continue
        try: o.append({**head(talks.get(f[:-5]) or json.load(open(os.path.join(BASE, f)))), "busy": bool(runs.get(f[:-5]) and runs[f[:-5]].busy)})
        except (OSError, ValueError): pass
    return sorted(o, key=lambda c: -c["at"])


def shape(x): return {**x, "blocks": marks.blocks(x["text"])} if x["k"] in ("said", "plan") else x


def branch(d):
    try: return subprocess.run(["git", "-C", d, "branch", "--show-current"], capture_output=True, text=True, timeout=4).stdout.strip()
    except (OSError, subprocess.SubprocessError): return ""


def diff(a, b, most=400):
    """Two texts as lines: + put in, - taken out, a blank for what stays, @ for a jump."""
    l = [{"s": x[0], "t": x[1:].rstrip("\n")} for x in difflib.unified_diff(a.splitlines(), b.splitlines(), n=3, lineterm="") if not x.startswith(("---", "+++"))]
    return [x for x in l if x["s"] != "@"][:most] if len([x for x in l if x["s"] == "@"]) < 2 else l[1:most]


SYMS = {"Bash": "terminal-window", "Read": "file-text", "Edit": "pencil-simple", "MultiEdit": "pencil-simple", "Write": "file-plus", "NotebookEdit": "pencil-simple", "Grep": "magnifying-glass", "Glob": "folder-open", "WebFetch": "globe", "WebSearch": "globe", "Task": "robot", "Agent": "robot", "Skill": "sparkle", "KillShell": "x-circle", "BashOutput": "terminal-window"}
DOES = {"Bash": "Run", "Read": "Read", "Edit": "Change", "MultiEdit": "Change", "Write": "Write", "NotebookEdit": "Change", "Grep": "Search", "Glob": "Look for files", "WebFetch": "Read a page", "WebSearch": "Search the web", "Task": "Helper", "Agent": "Helper", "Skill": "Skill"}


def tool(name, i, folder):
    """What a step is, in a few words and with what it changes."""
    p = str(i.get("file_path") or i.get("path") or i.get("notebook_path") or ""); near = os.path.relpath(p, folder) if p.startswith(folder.rstrip("/") + "/") else p.replace(os.path.expanduser("~"), "~", 1)
    m = re.match(r"mcp__(.+?)__(.+)$", name); d = []
    if name == "Edit": d = diff(str(i.get("old_string") or ""), str(i.get("new_string") or ""))
    elif name == "MultiEdit": d = [x for e in i.get("edits") or [] for x in diff(str(e.get("old_string") or ""), str(e.get("new_string") or ""))][:400]
    elif name == "Write":
        try: was = open(p).read()
        except (OSError, UnicodeDecodeError): was = ""
        d = diff(was, str(i.get("content") or ""))
    t = {"Bash": str(i.get("command") or ""), "Grep": str(i.get("pattern") or ""), "Glob": str(i.get("pattern") or ""), "WebFetch": str(i.get("url") or ""), "WebSearch": str(i.get("query") or ""), "Task": str(i.get("description") or ""), "Agent": str(i.get("description") or ""), "Skill": str(i.get("skill") or i.get("command") or "")}.get(name) or near or (json.dumps(i, ensure_ascii=False)[:600] if i else "")
    return {"name": m[2].replace("_", " ") if m else name, "does": DOES.get(name) or "", "sym": SYMS.get(name) or ("plug" if m else "wrench"), "what": t[:4000], "why": str(i.get("description") or "")[:300] if name == "Bash" else "", "diff": d}


def always(w):
    """What a yes for good would mean, in the words of the window; without words there is none."""
    r = [x.get("toolName", "") + ("(" + x["ruleContent"] + ")" if x.get("ruleContent") else "") for y in w if y.get("type") == "addRules" for x in y.get("rules") or []]
    if r: return {"t": "Always allow {}", "x": ", ".join(r)[:160]}
    if any(y.get("type") == "setMode" and y.get("mode") == "acceptEdits" for y in w): return {"t": "Accept all changes in this talk", "x": ""}
    return {"t": "Always allow this", "x": ""} if w else None


def words(c):
    if isinstance(c, str): return c
    return "\n".join(x.get("text") or "" if x.get("type") == "text" else "[" + str(x.get("type")) + "]" for x in c or [] if isinstance(x, dict))


class Run:
    def __init__(s, c):
        s.c, s.busy, s.live, s.asks, s.last, s.used, s.n, s.wait, s.err = c, False, {}, {}, 0.0, time.time(), 0, {}, []
        a = [program(), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--permission-prompt-tool", "stdio", "--permission-mode", c["mode"], "--thinking-display", "summarized"]
        if not a[0]: raise ValueError("Claude Code is not on this computer")
        if not os.path.isdir(c["folder"]): raise ValueError("This folder is no longer there")
        if c["model"]: a += ["--model", c["model"]]
        if c["effort"]: a += ["--effort", c["effort"]]
        if c.get("session"): a += ["--resume", c["session"]]
        s.p = subprocess.Popen(a, cwd=c["folder"], env=env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1, start_new_session=True)
        threading.Thread(target=s.hear, daemon=True).start(); threading.Thread(target=s.grumble, daemon=True).start(); s.ask({"subtype": "initialize"}, s.ready)

    def send(s, o):
        with lock:
            try: s.p.stdin.write(json.dumps(o, ensure_ascii=False) + "\n"); s.p.stdin.flush()
            except (OSError, ValueError): pass

    def ask(s, r, then=None): s.n += 1; i = "app-%d" % s.n; s.wait[i] = then; s.send({"type": "control_request", "request_id": i, "request": r})

    def ready(s, r):
        tell({"on": "ways", "c": s.c["id"], "models": [{"id": m["value"], "name": m.get("displayName") or m["value"], "about": m.get("description") or "", "effort": m.get("supportedEffortLevels") or []} for m in r.get("models") or []], "commands": [{"name": x["name"], "about": x.get("description") or ""} for x in r.get("commands") or []]})

    def show(s, x, now=True):
        I = s.c["items"]
        if not any(y is x for y in I): I.append(x)
        if now or time.time() - s.last > 0.07: s.last = time.time(); tell({"on": "item", "c": s.c["id"], "n": next(i for i, y in enumerate(I) if y is x), "is": shape(x)})

    def note(s, t, **k): s.show({"k": "note", "text": t, **k})
    def state(s, on): s.busy = on; s.used = time.time(); tell({"on": "busy", "c": s.c["id"], "is": on, "head": head(s.c)})

    def say(s, t, fs):
        b = []
        for p in fs:
            k = mimetypes.guess_type(p)[0] or ""
            if k in ("image/png", "image/jpeg", "image/gif", "image/webp") and os.path.getsize(p) < 5 << 20: b.append({"type": "image", "source": {"type": "base64", "media_type": k, "data": base64.standard_b64encode(open(p, "rb").read()).decode()}})
            else: t = "@" + p + " " + t
        s.state(True); s.send({"type": "user", "message": {"role": "user", "content": b + [{"type": "text", "text": t}]}, "parent_tool_use_id": None, "session_id": s.c.get("session") or ""})

    def grumble(s):
        for l in s.p.stderr: s.err = (s.err + [l.strip()])[-12:]

    def hear(s):
        for l in s.p.stdout:
            try: m = json.loads(l)
            except ValueError: continue
            try: s.take(m)
            except Exception as e: s.note(type(e).__name__ + ": " + str(e), bad=True)
        s.p.wait(); time.sleep(0.1)
        if runs.get(s.c["id"]) is s: runs.pop(s.c["id"])
        s.close_live()
        for a in s.asks.values(): a["state"] = "gone"; s.show(a)
        s.asks = {}
        if s.busy: s.note("\n".join(s.err).strip() or "Claude Code has ended", bad=True); s.state(False)
        store(s.c)

    def close_live(s):
        for x in s.live.values(): x.pop("live", None); x.pop("at", None); (x["text"].strip() or x["k"] == "think") and s.show(x)
        s.live = {}

    def take(s, m):
        t, c = m.get("type"), s.c
        if t == "control_response":
            r = m["response"]; f = s.wait.pop(r.get("request_id"), None)
            if r.get("subtype") == "error": s.note(str(r.get("error")), bad=True)
            elif f: f(r.get("response") or {})
        elif t == "control_request": s.wants(m["request_id"], m["request"])
        elif t == "control_cancel_request":
            a = s.asks.pop(m.get("request_id"), None)
            if a: a["state"] = "gone"; s.show(a)
        elif t == "system":
            k = m.get("subtype")
            if k == "init":
                c["session"] = m.get("session_id") or c.get("session"); tell({"on": "init", "c": c["id"], "model": m.get("model") or "", "mode": m.get("permissionMode") or ""}); store(c)
            elif k == "api_retry": tell({"on": "retry", "c": c["id"], "n": m.get("attempt"), "of": m.get("max_retries"), "why": m.get("error") or ""})
            elif k == "compact_boundary": s.note("What was said before has been summed up")
            elif k == "permission_denied": s.note("Not allowed: {}", name=str(m.get("tool_name") or ""))
        elif t == "stream_event" and not m.get("parent_tool_use_id"):
            e = m["event"]; k = e.get("type"); i = e.get("index")
            if k == "content_block_start":
                b = e["content_block"]["type"]
                if b == "text": s.live[i] = {"k": "said", "text": "", "live": True}
                elif b == "thinking": s.live[i] = {"k": "think", "text": "", "live": True, "at": time.time()}; s.show(s.live[i])
            elif k == "content_block_delta" and i in s.live:
                d = e["delta"]; x = s.live[i]; x["text"] += d.get("text") or d.get("thinking") or ""; (d["type"] in ("text_delta", "thinking_delta")) and s.show(x, False)
        elif t == "assistant":
            if m.get("parent_tool_use_id"):
                x = next((y for y in reversed(c["items"]) if y.get("id") == m["parent_tool_use_id"]), None)
                for b in m["message"]["content"]:
                    if x and b.get("type") == "tool_use": x["steps"] = x.get("steps", 0) + 1; w = tool(b["name"], b.get("input") or {}, c["folder"]); x["now"] = (w["what"] or w["name"])[:120]; s.show(x)
                return
            for b in m["message"]["content"]:
                k = b.get("type")
                if k in ("text", "thinking"):
                    n = next((i for i, y in s.live.items() if y["k"] == ("said" if k == "text" else "think")), None); x = s.live.pop(n) if n is not None else {"k": "said" if k == "text" else "think", "text": ""}
                    x["text"] = b.get("text") or b.get("thinking") or x["text"]; x.pop("live", None)
                    if k == "thinking": x["secs"] = round(time.time() - x.pop("at", time.time()))
                    if x["text"].strip() or k == "thinking": s.show(x)
                elif k == "tool_use":
                    i = b.get("input") or {}
                    if b["name"] == "TodoWrite": c["todo"] = [{"t": (y.get("activeForm") if y.get("status") == "in_progress" else "") or y.get("content") or "", "s": y.get("status")} for y in i.get("todos") or []]; tell({"on": "todo", "c": c["id"], "is": c["todo"]})
                    elif b["name"] not in ("AskUserQuestion", "ExitPlanMode"): s.show({"k": "tool", "id": b["id"], "state": "runs", "out": "", **tool(b["name"], i, c["folder"])})
        elif t == "user":
            if m.get("parent_tool_use_id") or isinstance(m["message"].get("content"), str): return
            for b in m["message"]["content"]:
                if b.get("type") != "tool_result": continue
                x = next((y for y in reversed(c["items"]) if y.get("id") == b["tool_use_id"]), None)
                if not x: continue
                r = m.get("tool_use_result"); o = words(b.get("content")); x["state"] = "bad" if b.get("is_error") else "good"; x["out"] = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", o)[:20000]; h = r.get("structuredPatch") if isinstance(r, dict) else None
                if h: x["diff"] = [{"s": z[:1] or " ", "t": z[1:]} for n, y in enumerate(h) for z in (["@"] if n else []) + y.get("lines", [])][:400]
                s.show(x)
            store(c)
        elif t == "result":
            s.close_live(); u = m.get("usage") or {}; bad = m.get("is_error")
            if bad:
                w = str(m.get("result") or "; ".join(map(str, m.get("errors") or [])) or m.get("subtype")); s.note(w, bad=True, login=bool(re.search(r"/login|log ?in|authenticat|api key", w, re.I)))
            for x in c["items"]:
                if x.get("state") == "runs": x["state"] = "gone"; s.show(x)
            s.show({"k": "end", "secs": round((m.get("duration_ms") or 0) / 1000), "in": sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")), "out": u.get("output_tokens") or 0, "cost": m.get("total_cost_usd") or 0})
            c["at"] = time.time(); store(c); s.state(False)

    def wants(s, i, r):
        if r.get("subtype") != "can_use_tool": return s.send({"type": "control_response", "response": {"subtype": "error", "request_id": i, "error": "not supported"}})
        n, v = r.get("tool_name") or "", r.get("input") or {}; x = {"rid": i, "state": "open", "raw": v}
        if n == "AskUserQuestion": x = {"k": "quest", **x, "list": [{"q": y.get("question") or "", "head": y.get("header") or "", "many": bool(y.get("multiSelect")), "ways": [{"t": z.get("label") or "", "about": z.get("description") or ""} for z in y.get("options") or []]} for y in v.get("questions") or []]}
        elif n == "ExitPlanMode": x = {"k": "plan", **x, "text": str(v.get("plan") or "")}
        else:
            w = r.get("permission_suggestions") or []; x = {"k": "ask", **x, **tool(n, v, s.c["folder"]), "ways": w, "always": always(w), "reason": str(r.get("decision_reason") or "")[:400]}
            for y in s.c["items"]:
                if y.get("id") and y.get("id") == r.get("tool_use_id"): y["state"] = "asks"; s.show(y)
        s.asks[i] = x; s.show(x); tell({"on": "asks", "c": s.c["id"], "title": s.c["title"], "what": x.get("what") or ""})

    def reply(s, q):
        x = s.asks.pop(q["rid"], None)
        if not x: return
        yes = q["yes"]; v = x.pop("raw"); a = {"behavior": "allow", "updatedInput": v} if yes else {"behavior": "deny", "message": q.get("why") or "The person said no."}
        if yes and q.get("always") and x.get("ways"):
            a["updatedPermissions"] = x["ways"]
            for y in x["ways"]:
                if y.get("type") == "setMode": s.c["mode"] = y["mode"]; tell({"on": "init", "c": s.c["id"], "model": "", "mode": y["mode"]})
        if yes and x["k"] == "quest": a["updatedInput"] = {**v, "answers": q["answers"]}; x["answers"] = q["answers"]
        x["state"] = "always" if yes and q.get("always") else "yes" if yes else "no"; s.show(x)
        for y in s.c["items"]:
            if y.get("state") == "asks": y["state"] = "runs"; s.show(y)
        s.send({"type": "control_response", "response": {"subtype": "success", "request_id": q["rid"], "response": a}})

    def end(s):
        try: s.p.stdin.close()
        except OSError: pass
        try: s.p.wait(2)
        except subprocess.TimeoutExpired: os.killpg(s.p.pid, signal.SIGTERM)


def doze():
    while True:
        time.sleep(60)
        for i, r in list(runs.items()):
            if not r.busy and time.time() - r.used > KEEP_AWAKE: runs.pop(i, None); r.end()


def run(c):
    with lock:
        r = runs.get(c["id"])
        if not r or r.p.poll() is not None: r = runs[c["id"]] = Run(c)
        return r


def work(q):
    """What the person wants done; without a talk it begins one in a folder."""
    if q.get("c"): c = get(q["c"])
    else:
        i = str(uuid.uuid4()); c = talks[i] = {"id": i, "session": "", "title": re.sub(r"\s+", " ", q["text"].strip())[:60], "folder": os.path.realpath(os.path.expanduser(q["folder"])), "model": q.get("model") or "", "mode": q.get("mode") or "default", "effort": q.get("effort") or "", "at": time.time(), "items": [], "todo": []}
        tell({"on": "begun", "c": i, "tag": q.get("tag"), "head": head(c)})
    r = run(c); x = {"k": "me", "text": q["text"].strip(), "files": [{"name": os.path.basename(p), "pic": p if (mimetypes.guess_type(p)[0] or "").startswith("image/") else ""} for p in q.get("files") or []]}
    c["at"] = time.time(); r.show(x); store(c); r.say(x["text"], q.get("files") or []); return head(c)


def work_(q): c = get(q["c"]); r = runs.get(c["id"]); return {**head(c), "busy": bool(r and r.busy), "items": [shape({k: v for k, v in x.items() if k != "raw"}) for x in c["items"]], "todo": c.get("todo") or [], "branch": branch(c["folder"]), "here": os.path.isdir(c["folder"])}


def set_(q):
    c = get(q["c"]); r = runs.get(c["id"])
    if "mode" in q: c["mode"] = q["mode"]; r and r.ask({"subtype": "set_permission_mode", "mode": q["mode"]})
    if "model" in q: c["model"] = q["model"]; r and r.ask({"subtype": "set_model", "model": q["model"] or None})
    if "effort" in q and q["effort"] != c["effort"]:
        c["effort"] = q["effort"]
        if r and not r.busy: runs.pop(c["id"], None); r.end()     # it is told when it starts
    if "name" in q: c["title"] = q["name"].strip() or c["title"]
    store(c)


def halt(q):
    r = runs.get(q["c"])
    if r and r.busy: r.ask({"subtype": "interrupt"})


def off(q):
    r = runs.pop(q["c"], None); r and r.end(); talks.pop(q["c"], None); os.path.exists(path(q["c"])) and os.remove(path(q["c"]))


def reply(q):
    r = runs.get(q["c"]); r and r.reply(q)


def ways(q):
    """The models and commands of Claude Code, before a talk has begun."""
    p = program()
    if not p: return {"models": [], "commands": []}
    with subprocess.Popen([p, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"], cwd=os.path.expanduser("~"), env=env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as h:
        t = threading.Timer(25, h.kill); t.start()
        try:
            h.stdin.write(json.dumps({"type": "control_request", "request_id": "w", "request": {"subtype": "initialize"}}) + "\n"); h.stdin.flush()
            for l in h.stdout:
                m = json.loads(l) if l.startswith("{") else {}
                if m.get("type") == "control_response": r = m["response"].get("response") or {}; return {"models": [{"id": x["value"], "name": x.get("displayName") or x["value"], "about": x.get("description") or "", "effort": x.get("supportedEffortLevels") or []} for x in r.get("models") or []]}
        finally: t.cancel(); h.stdin.close(); h.terminate()
    return {"models": []}


def close():
    for r in list(runs.values()): r.end()


DO = {"prog": prog, "ways": ways, "works": works, "work": work, "worked": work_, "set": set_, "halt": halt, "off": off, "answer": reply, "branch": lambda q: branch(q["folder"])}
