#!/usr/bin/env python3
"""The engine of Chat & Code (for astraOS): asked and answered in lines of JSON over a pipe.

{"id": 1, "do": "chats"} comes in, {"id": 1, "is": …} or {"id": 1, "wrong": "…"} goes out; what happens by itself
goes out as {"on": "item", …}. Chats go to the Claude API through Anthropic's own library for Python; the coding part
(coder.py) speaks with the person's own Claude Code. A key is only held in memory here: the window keeps it.
"""
import base64, json, mimetypes, os, re, shutil, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); HOME = sys.argv[1] if len(sys.argv) > 1 else "."


def libs(pack):
    """Anthropic's library and what it needs came with the app in one piece; it is laid out beside this file once."""
    to = os.path.join(HERE, "libs-%d" % os.path.getsize(pack))
    if not os.path.isdir(to):
        import tarfile
        t = to + ".%d" % os.getpid()
        with tarfile.open(pack) as f: f.extractall(t, filter="data")
        try: os.rename(t, to)
        except OSError: shutil.rmtree(t, ignore_errors=True)
    return to


sys.path[:0] = [p for p in (HERE, os.environ.get("CHAT_LIBS") or libs(sys.argv[2])) if p not in sys.path]
import marks
import coder

CHATS = os.path.join(HOME, "chats"); FIRST = "claude-opus-5-6"
lock = threading.RLock(); key = [""]; kinds = {}; open_ = {}
# models whose refusals the API can pass on to another one by itself
RESCUE = re.compile(r"claude-(fable-5-[12]|opus-5(-[56])?|sonnet-5-[56])$")


def tell(o):
    s = json.dumps(o, ensure_ascii=False) + "\n"
    with lock: sys.stdout.write(s); sys.stdout.flush()


def keep(f, o):
    t = f + ".new"
    with open(t, "w") as h: json.dump(o, h, ensure_ascii=False)
    os.chmod(t, 0o600); os.replace(t, f)


def client():
    import anthropic
    # without a key of its own the library looks for one: the environment, or who signed in with `ant auth login`
    return anthropic.Anthropic(api_key=key[0]) if key[0] else anthropic.Anthropic()


def plain(e):
    import anthropic
    if isinstance(e, anthropic.AuthenticationError): return "The key or the sign-in is not accepted"
    if isinstance(e, anthropic.PermissionDeniedError): return "This key may not do that"
    if isinstance(e, anthropic.RateLimitError): return "Too many questions at once: wait a moment"
    if isinstance(e, anthropic.APITimeoutError): return "The answer did not come in time"
    if isinstance(e, anthropic.APIConnectionError): return "There is no way to the internet"
    if isinstance(e, anthropic.APIStatusError):
        m = getattr(e, "message", "") or str(e)
        try: m = e.body["error"]["message"]
        except Exception: pass
        return "There is no credit left in the Claude Console" if "credit balance" in m else "The service is overloaded: wait a moment" if e.status_code >= 500 else m
    return str(e) or type(e).__name__


def signed(e):
    import anthropic
    return not isinstance(e, anthropic.AuthenticationError) and "authentication" not in str(e).lower() and "api_key" not in str(e).lower()


def models(q):
    l = []
    try: page = client().models.list(limit=100)
    except Exception as e:
        if not signed(e): return {"in": False, "why": plain(e) if key[0] else ""}
        raise ValueError(plain(e))
    for m in page:
        c = m.capabilities
        if not c or not c.thinking.types.adaptive.supported: continue
        l.append({"id": m.id, "name": re.sub(r"^Claude ", "", m.display_name), "most": m.max_tokens or 64000, "eyes": bool(c.image_input.supported), "effort": [x for x in ("low", "medium", "high", "xhigh", "max") if getattr(getattr(c.effort, x, None), "supported", False)] if c.effort.supported else []})
    kinds.update({m["id"]: m for m in l}); return {"in": True, "models": l, "first": FIRST if FIRST in kinds else l[0]["id"] if l else ""}


# ---- chats
def path(i):
    if not re.fullmatch(r"[0-9a-f-]{8,40}", i): raise ValueError("There is no such chat")
    return os.path.join(CHATS, i + ".json")


def get(i):
    with lock:
        if i not in open_: open_[i] = {**json.load(open(path(i))), "run": None}
        return open_[i]


def store(c):
    with lock: keep(path(c["id"]), {k: v for k, v in c.items() if k != "run"})


def shape(x): return {**x, "blocks": marks.blocks(x["text"])} if x["k"] == "said" else x


def head(c): return {k: c.get(k) for k in ("id", "title", "model", "effort", "web", "at")}


def chats(q):
    o = []
    for f in os.listdir(CHATS):
        if not f.endswith(".json"): continue
        try: o.append(head(open_.get(f[:-5]) or json.load(open(os.path.join(CHATS, f)))))
        except (OSError, ValueError): pass
    return sorted(o, key=lambda c: -c["at"])


def seek(q):
    w = q["w"].lower().split(); o = []
    for c in chats(q):
        d = get(c["id"]); t = (d["title"] + " " + " ".join(x.get("text") or "" for x in d["items"])).lower()
        if all(x in t for x in w): o.append(c)
    return o


def file_(p):
    """A file as the API takes it."""
    n, k = os.path.basename(p), (mimetypes.guess_type(p)[0] or ""); z = os.path.getsize(p)
    if z > 20 << 20: raise ValueError("This file is too large")
    b = open(p, "rb").read(); s = lambda: base64.standard_b64encode(b).decode()
    if k in ("image/png", "image/jpeg", "image/gif", "image/webp"):
        if z > 5 << 20: raise ValueError("A picture may have 5 MB at most")
        return {"type": "image", "source": {"type": "base64", "media_type": k, "data": s()}}
    if k == "application/pdf": return {"type": "document", "title": n, "source": {"type": "base64", "media_type": k, "data": s()}}
    try: t = b.decode()
    except UnicodeDecodeError: raise ValueError("This kind of file cannot be read")
    return {"type": "document", "title": n, "source": {"type": "text", "media_type": "text/plain", "data": t or " "}}


def say(q):
    """A message of the person; without a chat it begins one."""
    fs = [(os.path.basename(p), file_(p), p) for p in q.get("files") or []]; now = time.time()
    if q.get("c"): c = get(q["c"])
    else:
        about = "You are speaking with a person through a chat window on their computer, which runs Linux. The window shows Markdown: headings, lists, tables and code. It does not show LaTeX, so write formulas in plain characters. Today is " + time.strftime("%A, %d %B %Y") + "."
        c = {"id": str(uuid.uuid4()), "title": "", "model": q["model"], "effort": q["effort"], "web": bool(q.get("web")), "system": about + ("\n\nWhat the person wants you to know and to do:\n" + q["about"] if (q.get("about") or "").strip() else ""), "at": now, "messages": [], "items": [], "run": None}
        with lock: open_[c["id"]] = c
        tell({"on": "begun", "c": c["id"], "tag": q.get("tag"), "head": head(c)})
    if c["run"]: raise ValueError("An answer is still coming")
    c["model"], c["effort"], c["at"] = q["model"], q["effort"], now; t = q["text"].strip()
    if not c["title"]: c["title"] = re.sub(r"\s+", " ", t)[:60] or (fs[0][0] if fs else "")
    c["items"].append({"k": "me", "text": t, "files": [{"name": n, "pic": p if f["type"] == "image" else ""} for n, f, p in fs], "m": len(c["messages"])})
    c["messages"].append({"role": "user", "content": [f for _, f, _ in fs] + ([{"type": "text", "text": t}] if t else [])})
    store(c); tell({"on": "item", "c": c["id"], "n": len(c["items"]) - 1, "is": c["items"][-1]}); start(c); return head(c)


def again(q):
    """The last answer once more, or the talk from an earlier message on, with other words."""
    c = get(q["c"])
    if c["run"]: raise ValueError("An answer is still coming")
    n = q.get("n"); n = max((i for i, x in enumerate(c["items"]) if x["k"] == "me"), default=-1) if n is None else n; x = c["items"][n]; m = c["messages"][x["m"]]
    if q.get("text") is not None: x["text"] = q["text"].strip(); m["content"] = [b for b in m["content"] if b["type"] != "text"] + [{"type": "text", "text": x["text"]}]
    c["messages"] = c["messages"][:x["m"] + 1]; c["items"] = c["items"][:n + 1]; c["at"] = time.time()
    if q.get("model"): c["model"], c["effort"] = q["model"], q["effort"]
    store(c); tell({"on": "cut", "c": c["id"], "n": n + 1}); tell({"on": "item", "c": c["id"], "n": n, "is": x}); start(c); return head(c)


def stop(q):
    r = get(q["c"])["run"]
    if r: r["stop"] = True; (lambda s: s and s.close())(r.get("stream"))


def start(c): c["run"] = {"stop": False, "stream": None}; tell({"on": "busy", "c": c["id"], "is": True}); threading.Thread(target=run, args=(c, c["run"]), daemon=True).start()


def run(c, r):
    began, last = time.time(), [0.0]; I = c["items"]; used = [0, 0]
    def show(x, now=True):
        if x not in I: I.append(x)
        if now or time.time() - last[0] > 0.07: last[0] = time.time(); tell({"on": "item", "c": c["id"], "n": next(i for i, y in enumerate(I) if y is x), "is": shape(x)})
    note = lambda t, **k: show({"k": "note", "text": t, **k})
    live = {}
    try:
        for turn in range(12):                       # more than once only when the service pauses a long search
            k = kinds.get(c["model"]) or {}; b = []; more = {}
            if RESCUE.match(c["model"]): b.append("server-side-fallback-2026-07-01"); more["fallbacks"] = "default"
            if not c["model"].startswith("claude-haiku-4"): b.append("compact-2026-01-12"); more["context_management"] = {"edits": [{"type": "compact_20260112"}]}
            if c["web"]: more["tools"] = [{"type": "web_search_20260318", "name": "web_search"}]
            if c["effort"]: more["output_config"] = {"effort": c["effort"]}
            with client().beta.messages.stream(model=c["model"], max_tokens=min(64000, k.get("most") or 64000), system=c["system"], messages=c["messages"], thinking={"type": "adaptive", "display": "summarized"}, cache_control={"type": "ephemeral"}, betas=b, **more) as s:
                r["stream"] = s; live = {}
                for e in s:
                    if r["stop"]: break
                    if e.type == "content_block_start":
                        t = e.content_block.type
                        if t == "text": live[e.index] = {"k": "said", "text": "", "live": True}
                        elif t == "thinking": live[e.index] = {"k": "think", "text": "", "live": True, "at": time.time()}; show(live[e.index])
                        elif t == "server_tool_use": live[e.index] = {"k": "web", "text": "", "live": True, "what": e.content_block.name}
                    elif e.type == "content_block_delta" and e.index in live:
                        x = live[e.index]
                        if e.delta.type == "text_delta": x["text"] += e.delta.text; show(x, False)
                        elif e.delta.type == "thinking_delta": x["text"] += e.delta.thinking; show(x, False)
                    elif e.type == "content_block_stop" and e.index in live:
                        x = live.pop(e.index); x.pop("live", None)
                        if x["k"] == "think": x["secs"] = round(time.time() - x.pop("at"))
                        if x["k"] == "web":
                            x["text"] = str((getattr(e.content_block, "input", None) or {}).get("query") or "")
                            if not x["text"]: continue
                        if x["k"] == "said" and not x["text"].strip():
                            if x in I: I.remove(x)
                            continue
                        show(x)
                if r["stop"]: raise InterruptedError
                m = s.get_final_message()
            d = m.to_dict(); used[0] += (m.usage.input_tokens or 0) + (m.usage.cache_read_input_tokens or 0) + (m.usage.cache_creation_input_tokens or 0); used[1] += m.usage.output_tokens or 0
            if m.stop_reason == "refusal":           # what was refused does not stay in the talk
                c["messages"] = c["messages"][:next(x["m"] for x in reversed(I) if x["k"] == "me")]
                note("This was not answered, for reasons of safety. The question is no longer part of the talk.", bad=True); break
            for x in d["content"]: x.pop("parsed_output", None)
            if d["content"]: c["messages"].append({"role": "assistant", "content": d["content"]})
            if m.model != c["model"] and not m.model.startswith(c["model"]): note("{} answered in its place", name=(kinds.get(m.model) or {}).get("name") or m.model)
            if m.stop_reason == "pause_turn": continue
            if m.stop_reason == "max_tokens": note("The answer became too long and was cut")
            if m.stop_reason == "model_context_window_exceeded": note("This talk has become too long: begin a new one", bad=True)
            break
        show({"k": "end", "secs": round(time.time() - began), "in": used[0], "out": used[1]})
    except Exception as e:
        for x in live.values(): x.pop("live", None); x.pop("at", None); (x["k"] != "said" or x["text"].strip()) and show(x)
        said = "".join(x["text"] for x in live.values() if x["k"] == "said")
        if said.strip(): c["messages"].append({"role": "assistant", "content": [{"type": "text", "text": said.rstrip()}]})
        if r["stop"]: note("Stopped")
        else: note(plain(e), bad=True, again=True, sign=not signed(e))
    c["run"] = None; c["at"] = time.time()
    try: store(c)
    except OSError as e: note(str(e), bad=True)
    tell({"on": "busy", "c": c["id"], "is": False, "head": head(c)})


def show_(q): c = get(q["c"]); return {**head(c), "busy": bool(c["run"]), "items": [shape(x) for x in c["items"]]}
def name(q): c = get(q["c"]); c["title"] = q["name"].strip() or c["title"]; store(c)
def drop(q): stop(q); open_.pop(q["c"], None); os.path.exists(path(q["c"])) and os.remove(path(q["c"]))


def ant():
    """Anthropic's own tool for signing in (another program is called ant too: Apache's)."""
    for p in (os.path.expanduser("~/.local/bin/ant"), shutil.which("ant") or ""):
        if p and os.path.isfile(p) and os.access(p, os.X_OK) and b"#!" != open(p, "rb").read(2): return p
    return ""


def key_(q): key[0] = (q.get("key") or "").strip()


DO = {"key": key_, "models": models, "ant": lambda q: ant(), "chats": chats, "seek": seek, "show": show_, "say": say, "again": again, "stop": stop, "name": name, "drop": drop, "marks": lambda q: marks.blocks(q["text"]), **coder.DO}


def answer(q):
    try: tell({"id": q.get("id"), "is": DO[q["do"]](q)})
    except Exception as e: tell({"id": q.get("id"), "wrong": str(e) or type(e).__name__})


if __name__ == "__main__":
    os.makedirs(CHATS, exist_ok=True); coder.begin(tell, keep, HOME)
    with ThreadPoolExecutor(8) as p:
        for l in sys.stdin:
            try: q = json.loads(l)
            except ValueError: continue
            if q["do"] in ("key", "answer", "stop"): answer(q)
            else: p.submit(answer, q)
        coder.close(); sys.stdout.flush(); os._exit(0)
