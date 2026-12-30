#!/usr/bin/env python3
"""Fetches Anthropic's library for Python and what it needs from PyPI, for the two kinds of processors of astraOS and
its Python (3.13), and makes build/libs-x86_64.tar.gz, build/libs-aarch64.tar.gz and build/LICENCES.txt.
engine/libs.txt holds the names, versions and sums (SHA-256): `fetch.py --pin` writes it anew."""
import gzip, hashlib, io, json, os, re, sys, tarfile, urllib.request, zipfile

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); ARCH = {"x86_64": "x86_64", "aarch64": "aarch64"}
WANT = ["anthropic==2.25.0", "anyio==4.17.0", "docstring-parser==0.18.0", "httpx2==2.18.4", "httpcore2==2.18.4", "h11==0.16.0", "idna==3.22", "jiter==0.21.0", "opentelemetry-api==1.46.2", "pydantic==2.14.4", "pydantic-core==2.50.5", "annotated-types==0.9.0", "typing-inspection==0.4.5", "sniffio==1.3.1", "typing-extensions==4.16.0", "truststore==0.10.5"]


def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "generic-client"}), timeout=60) as a: return a.read()


def fits(n, a):
    """How well a wheel fits: Python 3.13 with glibc 2.41 on that processor, or any."""
    py, abi, pl = n[:-4].split("-")[-3:]
    if pl == "any": return 1 if "py3" in py or "cp313" in py else 0
    m = re.search(r"manylinux_2_(\d+)_" + a + r"\b|manylinux(2014)_" + a + r"\b", pl)
    return 2 if m and int(m[1] or 17) <= 41 and (py == "cp313" and abi == "cp313" or abi == "abi3") else 0


if "--pin" in sys.argv:
    o = []
    for w in WANT:
        n, v = w.split("=="); d = json.loads(get("https://pypi.org/pypi/%s/json" % n if v == "*" else "https://pypi.org/pypi/%s/%s/json" % (n, v)))
        for a in ARCH:
            f = max((f for f in d["urls"] if f["packagetype"] == "bdist_wheel"), key=lambda f: fits(f["filename"], a))
            if not fits(f["filename"], a): raise SystemExit("nothing of %s fits %s" % (w, a))
            o.append("%s %s %s" % (a, f["digests"]["sha256"], f["url"]))
    open("engine/libs.txt", "w").write("\n".join(o) + "\n")
os.makedirs("build", exist_ok=True); text = {}
for a in ARCH:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as t:
        for l in open("engine/libs.txt"):
            b, want, u = l.split()
            if b != a: continue
            w = get(u); is_ = hashlib.sha256(w).hexdigest()
            if is_ != want: raise SystemExit("%s is not what it should be: %s" % (u, is_))
            z = zipfile.ZipFile(io.BytesIO(w)); n = "-".join(u.split("/")[-1].split("-")[:2])
            for i in sorted(z.namelist()):
                if re.search(r"\.dist-info/(.*/)?(licen[cs]e|copying|notice|authors)[^/]*$", i, re.I): text.setdefault(n, []).append(z.read(i).decode("utf-8", "replace"))
                if i.endswith("/") or i.endswith(".pyi") or re.search(r"\.dist-info/(?!METADATA|entry_points)", i): continue
                d = z.read(i); x = tarfile.TarInfo(i); x.size = len(d); x.mode = 0o644; t.addfile(x, io.BytesIO(d))
    with open("build/libs-%s.tar.gz" % a, "wb") as f, gzip.GzipFile("", "wb", 9, f, 0) as g: g.write(out.getvalue())
    print(a, os.path.getsize("build/libs-%s.tar.gz" % a))
with open("build/LICENCES.txt", "w") as f: f.write("These libraries are in this app as their makers have published them on pypi.org, unchanged.\n\n\n" + "\n\n\n".join("======== %s ========\n\n%s" % (n, "\n\n".join(dict.fromkeys(l))) for n, l in sorted(text.items())))
print(sorted(text))
