"""Explicit contract-check runner for the proposed barrel API (app.barrels).

NOT collected by pytest/CI. Run from backend/: python scripts/run_barrel_checks.py

Exit codes: 0 all checks passed | 1 a check failed | 2 API unavailable
            3 checks passed except for a platform-dependent skipped check.
"""
from __future__ import annotations

import argparse
import builtins
import importlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
for _p in (BACKEND, BACKEND / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import barrel_fixtures as fx  # noqa: E402

BARREL_RE = re.compile(r"barrel-[0-9]{6}\.jsonl")
BAD_IDS = [-1, True, False, "1", 1.0, None, [1]]


class Skip(Exception):
    pass

@dataclass
class Result:
    name: str
    status: str
    detail: str = ""

CHECKS: list = []

def check(name):
    def deco(fn):
        CHECKS.append((name, fn))
        return fn
    return deco

def ensure(cond, msg):
    if not cond:
        raise AssertionError(msg)

def expect_error(fn, what):
    try:
        result = fn()
    except Exception:
        return
    raise AssertionError(f"{what}: no error raised (returned {str(result)[:80]!r})")

class _Proxy:
    def __init__(self, f, rec):
        self._f, self._rec = f, rec

    def read(self, *a):
        d = self._f.read(*a)
        self._rec["bytes"] += len(d)
        return d

    def readline(self, *a):
        d = self._f.readline(*a)
        self._rec["bytes"] += len(d)
        return d

    def readlines(self, *a):
        d = self._f.readlines(*a)
        self._rec["bytes"] += sum(len(x) for x in d)
        return d

    def readinto(self, b):
        n = self._f.readinto(b)
        self._rec["bytes"] += n or 0
        return n

    def __iter__(self):
        for line in self._f:
            self._rec["bytes"] += len(line)
            yield line

    def __enter__(self):
        self._f.__enter__()
        return self

    def __exit__(self, *a):
        return self._f.__exit__(*a)

    def __getattr__(self, n):
        return getattr(self._f, n)

class IOTracker:
    """Records opens (and bytes read through them) of files under `root`.
    Limitation: sees open()/io.open()/Path.open() only, not os.pread/mmap."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.opens: list[dict] = []

    def __enter__(self):
        self._b, self._i = builtins.open, io.open      # saved and restored independently
        orig = io.open

        def tracked(file, *a, **k):
            f = orig(file, *a, **k)
            try:
                p = Path(file).resolve() if isinstance(file, (str, os.PathLike)) else None
            except OSError:
                p = None
            if p is not None and (p == self.root or self.root in p.parents):
                rec = {"path": p, "bytes": 0}
                self.opens.append(rec)
                return _Proxy(f, rec)
            return f

        builtins.open = io.open = tracked
        return self

    def __exit__(self, *a):
        builtins.open, io.open = self._b, self._i

    def barrel_opens(self):
        return [r for r in self.opens if BARREL_RE.fullmatch(r["path"].name)]

class Ctx:
    def __init__(self, mod, work):
        self.mod, self.work, self._n = mod, Path(work), 0

    def fresh(self) -> Path:
        self._n += 1
        d = self.work / f"case{self._n:03d}"
        d.mkdir()
        return d

    def build(self, postings, target, raw=None):
        d = self.fresh()
        src = d / "inverted.jsonl"
        if raw is None:
            fx.write_inverted_index(src, postings)
        else:
            src.write_bytes(raw)
        (d / "out").mkdir()
        out = d / "out" / "barrels"
        manifest = self.mod.build_barrels(src, out, target_bytes=target)
        return src, out, Path(manifest)

def load_manifest(out):
    return json.loads((Path(out) / "manifest.json").read_text(encoding="utf-8"))

def save_manifest(out, m):
    (Path(out) / "manifest.json").write_text(json.dumps(m, separators=(",", ":")), encoding="utf-8")

# checks
@check("build: manifest and barrel layout match the agreed format")
def _layout(ctx):
    for label, target in fx.TARGETS.items():
        _, out, mpath = ctx.build(fx.EXPECTED, target)
        ensure(mpath.resolve() == (out / "manifest.json").resolve(), f"[{label}] wrong manifest path returned")
        m = load_manifest(out)
        ensure(m.get("format") == "aerotrace-barrels" and m.get("version") == 1, f"[{label}] format/version")
        ensure(m.get("target_bytes") == target, f"[{label}] target_bytes")
        terms = m["terms"]
        ensure(sorted(terms, key=int) == [str(t) for t in sorted(fx.EXPECTED)], f"[{label}] manifest term keys")
        names = sorted(p.name for p in out.iterdir() if p.name != "manifest.json")
        ensure(all(BARREL_RE.fullmatch(n) for n in names), f"[{label}] unexpected file in barrel dir: {names}")
        ensure(names == [f"barrel-{i:06d}.jsonl" for i in range(len(names))], f"[{label}] barrels not numbered 0..n-1")
        per: dict[str, list] = {}
        for t in sorted(fx.EXPECTED):
            e = terms[str(t)]
            rec = fx.record_bytes(t, fx.EXPECTED[t])
            data = (out / e["barrel"]).read_bytes()
            ensure(data[e["offset"]:e["offset"] + e["length"]] == rec, f"[{label}] term {t}: stored bytes differ from source record")
            ensure(e["length"] == len(rec), f"[{label}] term {t}: length must include newline")
            ensure(e["doc_freq"] == len(fx.EXPECTED[t]), f"[{label}] term {t}: doc_freq")
            per.setdefault(e["barrel"], []).append((e["offset"], e["length"], t))
        for name, items in per.items():
            items.sort()
            pos = 0
            for off, length, t in items:
                ensure(off == pos, f"[{label}] {name}: gap/overlap at term {t}")
                pos += length
            ensure(pos == (out / name).stat().st_size, f"[{label}] {name}: trailing/unreferenced bytes")
            if len(items) > 1:
                ensure(pos <= target, f"[{label}] multi-term barrel {name} exceeds target")
        seq = [int(terms[str(t)]["barrel"][7:13]) for t in sorted(fx.EXPECTED)]
        ensure(seq == sorted(seq), f"[{label}] adjacent terms not grouped in order")
        if label == "large":
            ensure(len(names) == 1, "large target should give one barrel")
        if label in ("tiny", "small"):
            ensure(len(names) > 1, f"[{label}] expected several barrels")
        if label == "tiny":
            ensure(len(per[terms[str(fx.OVERSIZED_TERM)]["barrel"]]) == 1, "oversized term must be alone in its barrel")

@check("reader: exact postings, missing terms, dedup and batch lookups")
def _reader(ctx):
    for label, target in fx.TARGETS.items():
        _, out, _ = ctx.build(fx.EXPECTED, target)
        idx = ctx.mod.BarrelIndex.open(out)
        ensure(idx.terms() == sorted(fx.EXPECTED), f"[{label}] terms()")
        for t, postings in fx.EXPECTED.items():
            got = idx.get(t)
            ensure(got == postings, f"[{label}] get({t}) differs: {got!r}")
            ensure(isinstance(got, list) and all(type(p) is tuple and isinstance(p[2], list) for p in got),
                   f"[{label}] postings must be list of (doc, freq, list) tuples")
            ensure(idx.doc_freq(t) == len(postings), f"[{label}] doc_freq({t})")
        for t in fx.MISSING_TERMS:
            ensure(idx.get(t) == [] and idx.doc_freq(t) == 0, f"[{label}] missing term {t} must give []/0")
        ensure(idx.get_many(sorted(fx.EXPECTED)) == fx.EXPECTED, f"[{label}] get_many all terms")
        mixed = idx.get_many([5, 5, 3, 0, 3])
        ensure(mixed == {5: fx.EXPECTED[5], 3: [], 0: fx.EXPECTED[0]}, f"[{label}] get_many dedup/missing: {mixed!r}")
        ensure(idx.get_many([]) == {}, f"[{label}] get_many([])")
        ensure(idx.get_many(iter([2, 9])) == {2: fx.EXPECTED[2], 9: fx.EXPECTED[9]}, f"[{label}] get_many(generator)")
        ensure(idx.get_many({1, 7}) == {1: fx.EXPECTED[1], 7: fx.EXPECTED[7]}, f"[{label}] get_many(set)")

@check("invalid ids: negative, bool, non-int raise clear errors")
def _invalid_ids(ctx):
    _, out, _ = ctx.build(fx.EXPECTED, fx.TINY_TARGET)
    idx = ctx.mod.BarrelIndex.open(out)
    for bad in BAD_IDS:
        expect_error(lambda: idx.get(bad), f"get({bad!r})")
        expect_error(lambda: idx.doc_freq(bad), f"doc_freq({bad!r})")
        expect_error(lambda: idx.get_many([0, bad]), f"get_many([0, {bad!r}])")

@check("reopen: save, copy elsewhere and reopen gives identical results")
def _reopen(ctx):
    _, out, _ = ctx.build(fx.EXPECTED, fx.SMALL_TARGET)
    moved = ctx.fresh() / "moved"
    shutil.copytree(out, moved)
    for d in (out, out, moved):
        idx = ctx.mod.BarrelIndex.open(d)
        ensure(idx.get_many(sorted(fx.EXPECTED)) == fx.EXPECTED, f"reopen mismatch in {d}")

@check("empty input: empty manifest, no barrels, lookups give []")
def _empty(ctx):
    _, out, _ = ctx.build(None, fx.TINY_TARGET, raw=b"")
    ensure(load_manifest(out)["terms"] == {}, "empty input must give empty terms")
    ensure([p.name for p in out.iterdir()] == ["manifest.json"], "empty input must create no barrels")
    idx = ctx.mod.BarrelIndex.open(out)
    ensure(idx.terms() == [] and idx.get(0) == [] and idx.doc_freq(0) == 0, "empty reader behaviour")
    ensure(idx.get_many([1, 2]) == {1: [], 2: []}, "empty get_many")

@check("determinism: two builds of the same input are byte-identical")
def _determinism(ctx):
    outs = [ctx.build(fx.EXPECTED, fx.SMALL_TARGET)[1] for _ in range(2)]
    files = [sorted(p.name for p in o.iterdir()) for o in outs]
    ensure(files[0] == files[1], "file lists differ")
    for name in files[0]:
        ensure((outs[0] / name).read_bytes() == (outs[1] / name).read_bytes(), f"{name} differs between builds")

@check("selective reads: only needed barrels/bytes are read; metadata calls read nothing")
def _selective(ctx):
    _, out, _ = ctx.build(fx.EXPECTED, fx.SMALL_TARGET)
    m = load_manifest(out)["terms"]

    def info(t):
        return m[str(t)]["barrel"], m[str(t)]["length"]

    with IOTracker(out) as tr:
        idx = ctx.mod.BarrelIndex.open(out)
    ensure(not tr.barrel_opens(), "open() must not open barrel files (no eager loading)")
    with IOTracker(out) as tr:
        idx.terms(), idx.doc_freq(5), idx.doc_freq(999)
    ensure(not tr.opens, "terms()/doc_freq() must use metadata only")
    with IOTracker(out) as tr:
        ensure(idx.get(3) == [], "missing term get")
    ensure(not tr.barrel_opens(), "a missing-term lookup should not read barrels")
    for t in (0, 7, fx.OVERSIZED_TERM):
        with IOTracker(out) as tr:
            res = idx.get(t)
        ensure(res == fx.EXPECTED[t], f"get({t}) result")
        opened = tr.barrel_opens()
        ensure([r["path"].name for r in opened] == [info(t)[0]], f"get({t}) opened wrong files: {[r['path'].name for r in opened]}")
        ensure(opened[0]["bytes"] <= info(t)[1], f"get({t}) read {opened[0]['bytes']} bytes > record length {info(t)[1]}")
    ids = [0, 9, 9, 3, 0]
    needed = {info(t)[0] for t in (0, 9)}
    with IOTracker(out) as tr:
        res = idx.get_many(ids)
    ensure(res == {0: fx.EXPECTED[0], 9: fx.EXPECTED[9], 3: []}, "get_many result")
    counts = Counter(r["path"].name for r in tr.barrel_opens())
    ensure(set(counts) == needed, f"get_many opened {sorted(counts)}, needed {sorted(needed)}")
    ensure(all(c == 1 for c in counts.values()), f"a barrel was opened more than once per call: {dict(counts)}")
    ensure(sum(r["bytes"] for r in tr.barrel_opens()) <= info(0)[1] + info(9)[1], "get_many read more than the needed records")
    ensure(needed < {e["barrel"] for e in m.values()}, "fixture should leave some barrels untouched")

@check("build safety: refuses non-empty destination; malformed input leaves no output")
def _build_safety(ctx):
    d = ctx.fresh()
    src = fx.write_inverted_index(d / "inverted.jsonl")
    dest = d / "out" / "barrels"
    dest.mkdir(parents=True)
    (dest / "stale.txt").write_text("old")
    expect_error(lambda: ctx.mod.build_barrels(src, dest, target_bytes=64), "build into non-empty destination")
    ensure([p.name for p in dest.iterdir()] == ["stale.txt"] and (dest / "stale.txt").read_text() == "old",
           "non-empty destination was modified")
    bad = {
        "not-json": b'{"term_id":0,"postings":[[1,1,[0]]]}\nnot json\n',
        "unordered-terms": b'{"term_id":1,"postings":[[1,1,[0]]]}\n{"term_id":0,"postings":[[1,1,[0]]]}\n',
        "duplicate-term": b'{"term_id":0,"postings":[[1,1,[0]]]}\n{"term_id":0,"postings":[[2,1,[0]]]}\n',
        "freq-mismatch": b'{"term_id":0,"postings":[[1,2,[0]]]}\n',
        "zero-freq": b'{"term_id":0,"postings":[[1,0,[]]]}\n',
        "unsorted-positions": b'{"term_id":0,"postings":[[1,2,[3,1]]]}\n',
        "duplicate-positions": b'{"term_id":0,"postings":[[1,2,[1,1]]]}\n',
        "unordered-docs": b'{"term_id":0,"postings":[[2,1,[0]],[1,1,[0]]]}\n',
        "negative-term": b'{"term_id":-1,"postings":[[1,1,[0]]]}\n',
        "bool-term": b'{"term_id":true,"postings":[[1,1,[0]]]}\n',
        "empty-postings": b'{"term_id":0,"postings":[]}\n',
        "truncated-json": b'{"term_id":0,"postings":[[1,1,[0]',
    }
    for name, raw in bad.items():
        d = ctx.fresh()
        (d / "inverted.jsonl").write_bytes(raw)
        parent = d / "out"
        parent.mkdir()
        dest = parent / "barrels"
        expect_error(lambda: ctx.mod.build_barrels(d / "inverted.jsonl", dest, target_bytes=64), f"malformed source '{name}'")
        left = sorted(p.name for p in parent.iterdir())
        ensure(left == [] or (left == ["barrels"] and not any(dest.iterdir())),
               f"failed build '{name}' left output behind: {left}")

@check("corruption: damaged files, bad manifests, bad offsets and unsafe paths are rejected")
def _corruption(ctx):
    _, base, _ = ctx.build(fx.EXPECTED, fx.TINY_TARGET)
    bm = load_manifest(base)["terms"]
    size2 = (base / bm["2"]["barrel"]).stat().st_size

    def barrel_path(d, t):
        return Path(d) / load_manifest(d)["terms"][str(t)]["barrel"]

    def patch_entry(t, **kw):
        def mut(d):
            m = load_manifest(d)
            m["terms"][str(t)].update(kw)
            save_manifest(d, m)
        return mut

    def patch_bytes(t, fn):
        def mut(d):
            e = load_manifest(d)["terms"][str(t)]
            p = Path(d) / e["barrel"]
            p.write_bytes(fn(p.read_bytes(), e))
        return mut

    def edit_m(fn):
        def mut(d):
            m = load_manifest(d)
            fn(m)
            save_manifest(d, m)
        return mut

    def unsafe(name_fn):
        def mut(d):
            d = Path(d)
            src = barrel_path(d, 7)
            outside = d.parent / "barrel-000000.jsonl"
            shutil.copyfile(src, outside)
            (d / "sub").mkdir()
            shutil.copyfile(src, d / "sub" / "barrel-000000.jsonl")
            shutil.copyfile(src, d / "evil.jsonl")
            m = load_manifest(d)
            m["terms"]["7"]["barrel"] = name_fn(outside)
            save_manifest(d, m)
        return mut

    cases = [
        ("truncated last record", 20, patch_bytes(20, lambda b, e: b[:-5])),
        ("barrel truncated to zero", 7, patch_bytes(7, lambda b, e: b"")),
        ("final newline removed", 7, patch_bytes(7, lambda b, e: b[:-1])),
        ("barrel file deleted", 5, lambda d: barrel_path(d, 5).unlink()),
        ("record replaced by garbage", 2, patch_bytes(2, lambda b, e: b[:e["offset"]] + b"x" * (e["length"] - 1) + b"\n" + b[e["offset"] + e["length"]:])),
        ("wrong term_id inside record", 2, patch_bytes(2, lambda b, e: b.replace(b'"term_id":2', b'"term_id":3', 1))),
        ("manifest doc_freq too large", 2, patch_entry(2, doc_freq=99)),
        ("manifest doc_freq too small", 2, patch_entry(2, doc_freq=1)),
        ("offset beyond EOF", 2, patch_entry(2, offset=size2 + 10)),
        ("negative offset", 2, patch_entry(2, offset=-1)),
        ("zero length", 2, patch_entry(2, length=0)),
        ("length beyond EOF", 2, patch_entry(2, length=bm["2"]["length"] + 1000)),
        ("length too short", 2, patch_entry(2, length=bm["2"]["length"] - 3)),
        ("misaligned offset", 2, patch_entry(2, offset=bm["2"]["offset"] + 1)),
        ("string offset", 2, patch_entry(2, offset="0")),
        ("float offset", 2, patch_entry(2, offset=0.0)),
        ("boolean length", 2, patch_entry(2, length=True)),
        ("barrel name not a string", 2, patch_entry(2, barrel=5)),
        ("wrong manifest format", 2, edit_m(lambda m: m.__setitem__("format", "other"))),
        ("unsupported manifest version", 2, edit_m(lambda m: m.__setitem__("version", 2))),
        ("manifest without terms", 2, edit_m(lambda m: m.pop("terms"))),
        ("manifest terms is a list", 2, edit_m(lambda m: m.__setitem__("terms", []))),
        ("non-numeric term key", 2, edit_m(lambda m: m["terms"].__setitem__("abc", m["terms"]["2"]))),
        ("manifest invalid JSON", 2, lambda d: (Path(d) / "manifest.json").write_text("{not json")),
        ("manifest empty file", 2, lambda d: (Path(d) / "manifest.json").write_text("")),
        ("manifest missing", 2, lambda d: (Path(d) / "manifest.json").unlink()),
        ("path traversal ../", 7, unsafe(lambda o: "../barrel-000000.jsonl")),
        ("absolute barrel path", 7, unsafe(lambda o: str(o))),
        ("subdirectory barrel path", 7, unsafe(lambda o: "sub/barrel-000000.jsonl")),
        ("backslash traversal", 7, unsafe(lambda o: "..\\barrel-000000.jsonl")),
        ("filename not matching barrel-NNNNNN.jsonl", 7, unsafe(lambda o: "evil.jsonl")),
    ]
    undetected = []
    for name, term, mut in cases:
        d = ctx.fresh() / "copy"
        shutil.copytree(base, d)
        mut(d)
        try:
            ctx.mod.BarrelIndex.open(d).get(term)
        except Exception:
            continue
        undetected.append(name)
    skipped = False
    d = ctx.fresh() / "copy"
    shutil.copytree(base, d)
    p = barrel_path(d, 7)
    outside = d.parent / "outside.jsonl"
    shutil.copyfile(p, outside)
    p.unlink()
    try:
        p.symlink_to(outside)
    except (OSError, NotImplementedError):
        skipped = True
    else:
        try:
            ctx.mod.BarrelIndex.open(d).get(7)
            undetected.append("barrel symlink escaping root")
        except Exception:
            pass
    ensure(not undetected, "NOT rejected (silently accepted): " + "; ".join(undetected))
    if skipped:
        raise Skip("all other corruption/path cases passed; symlink case could not be created on this platform")

# runner
def run_checks(mod, work, only: str | None = None) -> list[Result]:
    ctx, results = Ctx(mod, work), []
    for name, fn in CHECKS:
        if only and only not in name:
            continue
        try:
            fn(ctx)
            results.append(Result(name, "PASS"))
        except Skip as exc:
            results.append(Result(name, "SKIP", str(exc)))
        except AssertionError as exc:
            results.append(Result(name, "FAIL", str(exc)))
        except Exception as exc:  # unexpected crash is a failure, never a pass
            results.append(Result(name, "FAIL", f"{type(exc).__name__}: {exc}"))
    return results

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--module", default="app.barrels")
    ap.add_argument("--only", help="run checks whose name contains this text")
    args = ap.parse_args(argv)
    try:
        mod = importlib.import_module(args.module)
        mod.build_barrels
        mod.BarrelIndex.open
    except (ImportError, AttributeError) as exc:
        print(f"NOT EXECUTED: cannot import the barrel API ({exc}).\n"
              "No barrel check was run; this is NOT a pass. Retry once issue #5 is available.", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="barrel-checks-") as work:
        results = run_checks(mod, work, args.only)
    if not results:
        print("NOT EXECUTED: no checks matched the filter.", file=sys.stderr)
        return 2
    for r in results:
        print(f"[{r.status}] {r.name}" + (f"\n        {r.detail}" if r.detail else ""))
    n = Counter(r.status for r in results)
    print(f"\n{n['PASS']} passed, {n['FAIL']} failed, {n['SKIP']} skipped")
    if n["FAIL"]:
        return 1
    if n["SKIP"]:
        return 3
    return 0

if __name__ == "__main__":
    sys.exit(main())