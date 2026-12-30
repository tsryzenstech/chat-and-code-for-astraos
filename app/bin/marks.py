"""Markdown as pieces that the window can draw, and the colours of a program's words."""
import re

INLINE = re.compile(r"(?P<code>`+)(?P<c>.+?)(?P=code)|!?\[(?P<lt>[^\]\n]*)\]\((?P<lu>[^)\s]+)[^)\n]*\)|(?P<url>https?://[^\s<>()\[\]\"'`]+[^\s<>()\[\]\"'`.,;:!?*_])|(?P<bi>\*\*\*|___)(?=\S)(?P<bit>.+?)(?<=\S)(?P=bi)|(?P<b>\*\*|__)(?=\S)(?P<bt>.+?)(?<=\S)(?P=b)|(?P<s>~~)(?=\S)(?P<st>.+?)(?<=\S)~~|(?<![\w*])\*(?=[^\s*])(?P<i>[^*\n]*?[^\s*])\*(?![\w*])|(?<![\w_])_(?=[^\s_])(?P<j>[^_\n]*?[^\s_])_(?![\w_])|\\(?P<esc>[\\`*_{}\[\]()#+\-.!|~>])", re.S)


def bits(s, **as_):
    """A line as pieces, as the window takes them for `rich`."""
    o, at = [], 0
    def put(t, **k):
        if t: o.append({"text": t, **as_, **k})
    for m in INLINE.finditer(s):
        put(s[at:m.start()]); at = m.end(); g = m.groupdict()
        if g["c"] is not None: put(g["c"].strip() or g["c"], mono=True)
        elif g["lu"]: o += [{**x, "link": g["lu"]} for x in bits(g["lt"] or g["lu"], **as_)]
        elif g["url"]: put(g["url"], link=g["url"])
        elif g["bit"]: o += bits(g["bit"], **{**as_, "bold": True, "italic": True})
        elif g["bt"]: o += bits(g["bt"], **{**as_, "bold": True})
        elif g["st"]: o += bits(g["st"], **{**as_, "strike": True})
        elif g["i"] or g["j"]: o += bits(g["i"] or g["j"], **{**as_, "italic": True})
        elif g["esc"]: put(g["esc"])
    put(s[at:]); return o


# The colours of a program: 0 words, 1 a remark, 2 a text, 3 a number, 4 a word of the language, 5 a name that is called, 6 taken out, 7 put in
WORDS = set("as async await break case catch class const continue def default defer del do elif else end enum except export extends extern final finally fn for from func function global go goto if impl import in instanceof interface is lambda let local loop match mod module mut namespace new nonlocal not of or and package pass pub public private protected raise return self Self static struct super switch then this throw throws trait try type typedef typeof union unless unsafe until use using var virtual void when where while with yield int float double bool boolean string str char long short unsigned true false null none None True False nil undefined component state window echo fi done esac select insert update delete create table join on group order by limit values into set".split())
HASH = {"python", "py", "sh", "bash", "zsh", "shell", "console", "ruby", "rb", "yaml", "yml", "toml", "make", "makefile", "dockerfile", "perl", "r", "conf", "ini", "nix", "elixir"}
DASH = {"sql", "lua", "haskell", "hs", "ada"}


def paint(t, lang=""):
    lang = (lang or "").lower()
    if lang in ("diff", "patch"): return [{"text": l, "c": 7 if l.startswith("+") else 6 if l.startswith("-") else 1 if l.startswith("@@") else 0} for l in t.splitlines(True)]
    if lang in ("text", "txt", "plain", "plaintext", "output") or len(t) > 60000: return [{"text": t, "c": 0}]
    rem = r"/\*.*?(?:\*/|\Z)|//[^\n]*" if lang not in HASH | DASH else r"(?:(?<=\s)|(?<=\A))#[^\n]*" if lang in HASH else r"--[^\n]*"
    if lang in ("html", "xml", "svg", "markdown", "md"): rem = r"<!--.*?(?:-->|\Z)"
    if lang in ("css", "scss"): rem = r"/\*.*?(?:\*/|\Z)"
    if lang in ("", "json", "jsonc"): rem = r"(?!)" if lang == "json" else rem.replace("//", r"(?<!:)//")
    o = []; at = 0
    def put(s, c):
        if not s: return
        if o and o[-1]["c"] == c: o[-1]["text"] += s
        else: o.append({"text": s, "c": c})
    for m in re.finditer(r"(?P<r>" + rem + r")|(?P<s>\"\"\".*?(?:\"\"\"|\Z)|'''.*?(?:'''|\Z)|\"(?:\\.|[^\"\\\n])*\"?|(?<!\w)'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|(?P<n>\b0x[0-9a-fA-F]+\b|\b\d[\d_]*(?:\.\d+)?(?:e[+-]?\d+)?\b)|(?P<w>[A-Za-z_]\w*)(?P<p>(?=\s?\())?", t, re.S):
        put(t[at:m.start()], 0); at = m.end()
        if m["r"]: put(m["r"], 1)
        elif m["s"]: put(m["s"], 2)
        elif m["n"]: put(m["n"], 3)
        else: put(m["w"], 4 if m["w"] in WORDS else 5 if m["p"] is not None else 0)
    put(t[at:], 0); return o


ITEM = re.compile(r"^(\s*)([-*+]|\d{1,4}[.)])\s+(.*)$")


def blocks(text):
    """k says what it is: p words, h a title, li a point, code a program, q a quotation, t a table, hr a line."""
    o, l, i = [], text.replace("\r\n", "\n").expandtabs(4).split("\n"), 0; par = []
    def flush():
        if par: o.append({"k": "p", "b": bits("\n".join(par))}); par.clear()
    while i < len(l):
        s = l[i]; m = re.match(r"^(\s*)(`{3,}|~{3,})\s*([^\s`]*)[^`]*$", s)
        if m:
            flush(); pad, end, lang, c = len(m[1]), m[2], m[3], []; i += 1
            while i < len(l) and not re.match(r"^\s*" + re.escape(end[0]) + "{" + str(len(end)) + r",}\s*$", l[i]): c.append(l[i][pad:] if l[i][:pad].strip() == "" else l[i]); i += 1
            t = "\n".join(c); o.append({"k": "code", "lang": lang, "t": t, "c": paint(t, lang)}); i += 1; continue
        m = re.match(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*$", s)
        if m: flush(); o.append({"k": "h", "n": len(m[1]), "b": bits(m[2])}); i += 1; continue
        if re.match(r"^ {0,3}([-*_])(\s*\1){2,}\s*$", s): flush(); o.append({"k": "hr"}); i += 1; continue
        if "|" in s and i + 1 < len(l) and re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-+:?\s*)*\|?\s*$", l[i + 1]) and "|" in l[i + 1]:
            flush(); cut = lambda x: [bits(y.strip().replace("\\|", "|")) for y in re.split(r"(?<!\\)\|", x.strip().strip("|"))]; h = cut(s); i += 2; r = []
            while i < len(l) and "|" in l[i] and l[i].strip(): r.append((cut(l[i]) + [[]] * len(h))[:len(h)]); i += 1
            o.append({"k": "t", "h": h, "r": r}); continue
        if s.lstrip().startswith(">"):
            flush(); q = []
            while i < len(l) and l[i].lstrip().startswith(">"): q.append(re.sub(r"^\s*>\s?", "", l[i])); i += 1
            o.append({"k": "q", "b": bits("\n".join(q).strip())}); continue
        m = ITEM.match(s)
        if m:
            flush(); w = [m[3]]; i += 1
            while i < len(l) and l[i].strip() and not ITEM.match(l[i]) and not re.match(r"^\s*(`{3,}|~{3,}|#{1,6}\s)", l[i]) and l[i].startswith(" "): w.append(l[i].strip()); i += 1
            t = " ".join(w); box = re.match(r"^\[([ xX])\]\s+(.*)$", t, re.S)
            o.append({"k": "li", "d": min(5, len(m[1]) // 2), "m": ("☑" if box[1] != " " else "☐") if box else "•" if m[2] in "-*+" else m[2], "b": bits(box[2] if box else t)}); continue
        if not s.strip(): flush()
        else: par.append(s.strip() if not s.endswith("  ") else s.strip())
        i += 1
    flush(); return o
