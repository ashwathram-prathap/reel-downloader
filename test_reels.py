#!/usr/bin/env python3
"""Reel downloader against hand-written expectations. No internet. Run: python3 test_reels.py"""
import errno, importlib.util, json, os, random, shutil, subprocess, tempfile, types
from pathlib import Path
T = Path(tempfile.mkdtemp()); os.environ["REELS_HOME"] = str(T/"home"); os.environ["REELS_DOWNLOADS"] = str(T/"dl")
spec = importlib.util.spec_from_file_location("reels", Path(__file__).resolve().parent/"reels.py")
reels = importlib.util.module_from_spec(spec); spec.loader.exec_module(reels)
DAY = 86400

def legal(asks, refusals):
    """The promise itself, counted directly from what happened."""
    gaps = all(b - a >= 60 for a, b in zip(asks, asks[1:]))
    window = all(sum(a <= x < a + DAY for x in asks) <= 20 for a in asks)
    quiet = all(not (r < x < r + DAY) for r in refusals for x in asks)
    return gaps and window and quiet

def fresh(name, codes):
    reels.HOME = T/name; reels.HOME.mkdir(); reels.DOWNLOADS = T/(name + "-dl")
    folder = reels.DOWNLOADS/"reels-1"; folder.mkdir(parents=True)
    s = reels.State(); reels.add(s, codes); return s, folder

def matches_lean():
    """The shipped State and run() do what the proven model in proofs/ReelsPacing.lean does, event by event."""
    lean, proof = Path(shutil.which("lean") or Path.home()/".elan/bin/lean"), Path(__file__).resolve().parent/"proofs/ReelsPacing.lean"
    if not lean.exists(): return "SKIPPED, Lean is not installed"
    text = proof.read_text(); assert not any(w in text for w in ("sorry", "native_decide", "\naxiom"))
    class Wait(BaseException): pass
    class Died(BaseException): pass
    now, total, asks, stops = [0], 0, 0, 0
    keep = reels.time; reels.time = types.SimpleNamespace(time=lambda: now[0], strftime=keep.strftime, localtime=keep.localtime)
    def sleep(x): raise Wait      # one attempt an event: a run that would wait ends there
    for seed in range(60):
        rng = random.Random(seed); n = rng.randint(1, 60); now[0] = 0
        codes = [f"Code{seed:03d}x{i:03d}" for i in range(n)]
        s, folder = fresh(f"lean{seed}", codes); lines, real = [str(n)], []
        for _ in range(rng.choice([40, 150])):
            r, q = s.d["refused"], s.d["asked"]      # often land exactly on, or one second beside, a limit
            edges = [t for t in ((q[-1] + 60) if q else 0, (q[0] + DAY) if len(q) == 20 else 0, r["at"] + DAY if r else 0) if t]
            d = max(0, rng.choice(edges) + rng.choice([-1, 0, 1]) - now[0]) if edges and rng.random() < .5 else rng.choice([0, 30, 60, 61, 61, 61, 3000, 90000])
            kind = rng.choices("sudrl", [70, 5, 3, 3, 2])[0]; late = rng.choice([0, 1, 40, 4000]); now[0] += d
            lines.append(f"{d} {kind}" + (f" {late}" if kind == "r" else ""))
            if kind == "l":
                (reels.HOME/"state.json").write_text(json.dumps({"queue": s.d["queue"]})); s = reels.State()
            else:
                used = []
                def fetch(code, inc):
                    nonlocal asks
                    if used: raise AssertionError("asked twice in one second")
                    used.append(code); asks += 1
                    if kind == "d": raise Died
                    if kind == "r": now[0] += late; return "refused", "login"
                    if kind == "u": return "offline", "no internet"
                    f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
                try: reels.run(s, folder, fetch, lambda f: None, lambda: now[0], sleep, lambda *x: None)
                except (Wait, Died): pass
                stops += not used; s = reels.State()
            r = s.d["refused"]
            real.append(f"= {s.d['asked']} {r['at'] if r else '-'} {[codes.index(c) for c in s.d['queue']]}")
        out = subprocess.run([lean, "--run", proof], input="\n".join(lines), capture_output=True, text=True, check=True).stdout
        model = [x for x in out.splitlines() if x.startswith("= ")]
        assert model == real, (seed, next((i, lines[i+1], a, b) for i, (a, b) in enumerate(zip(model, real)) if a != b))
        assert out.count("depends on axioms") == 2 and "sorryAx" not in out; total += len(real)
    reels.time = keep; assert asks > 1000 and stops > 1000
    return f"{total} events ({asks} asks, {stops} held back) leave the same record as the proven model"

if __name__ == "__main__":
    A, B, a = "AbCdEfGh12k", "ZyXw9--vUTs", "abcdefgh12k"
    assert reels.parse(f"x https://www.instagram.com/reel/{A}/?igsh=1, instagram.com/p/{B} http://m.instagram.com/some.one/reels/{a}/ "
                       f"https://instagram.com/tv/{A}") == [A, B, a]
    for bad in ("https://instagram.com/reels/audio/123456789", f"https://notinstagram.com/p/{A}", f"https://instagram.com/share/reel/{A}",
                f"https://instagram.com.evil.test/p/{A}", "https://instagram.com/stories/x/123456789", f"https://instagram.com/p/{A}{B}{A}", "hi"):
        assert reels.parse(bad) == [], bad
    assert reels.parse(f"https://instagram.com/p/{A}/https://instagram.com/p/{B}/") == [A, B]
    print("PASS links")

    # Check: made files of known length, then broken in known ways.
    ff = lambda *x: subprocess.run([reels.tool("ffmpeg"), "-v", "error", "-y", *map(str, x)], check=True, stdin=subprocess.DEVNULL)
    V, S = ["-f", "lavfi", "-i", "testsrc=d=10:s=320x568:r=30"], lambda d: ["-f", "lavfi", "-i", f"sine=d={d}"]
    enc = ["-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    good, mute, deaf, short, cut, rot = (T/f"{n}.mp4" for n in ("good", "mute", "deaf", "short", "cut", "rot"))
    ff(*V, *S(10), *enc, good); ff(*V, *enc, mute); ff(*S(10), deaf); ff(*V, *S(5), *enc, short)
    frozen = T/"frozen.mp4"; ff("-f", "lavfi", "-i", "testsrc=d=1:s=320x568:r=30", *S(10), *enc, frozen); assert "video ends early: 1.0s" in reels.check(frozen)
    data = good.read_bytes(); cut.write_bytes(data[:len(data)*7//10])
    b = bytearray(data); mid = len(b)*6//10; b[mid:mid+3000] = random.Random(1).randbytes(3000) if hasattr(random.Random, "randbytes") else os.urandom(3000); rot.write_bytes(b)
    assert reels.check(good) is None
    assert reels.check(mute) == "no audio" and reels.check(deaf) == "no video" and "ends early: 5.0s of 10.0s" in reels.check(short)
    for f in (cut, rot): assert reels.check(f), f
    (T/"html.mp4").write_text("<html>login</html>"); assert reels.check(T/"html.mp4")
    print("PASS file check - full, silent, soundless, short, cut off, damaged, not a video")

    p = T/"none.mp4"
    for err, want in (("ERROR: [Instagram] x: Instagram sent an empty media response", "refused"), ("ERROR: login required", "refused"),
                      ("ERROR: HTTP Error 429: Too Many Requests", "refused"), ("ERROR: something new", "refused"), ("", "refused"), ("ERROR: The read operation timed out", "refused"), ("ERROR: Connection reset by peer", "refused"),
                      ("ERROR: Failed to resolve 'www.instagram.com'", "offline"), ("ERROR: No space left on device", "local")):
        assert reels.outcome(1, err, p)[0] == want, err
    assert reels.outcome(0, "", p)[0] == "local" and reels.outcome(0, "", good) == ("ok", good)
    print("PASS refusals - anything unclear stops the run")

    # Many whole histories on a fake clock: restarts, refusals, waits. Judged by legal(), not by the code's own rule.
    class Killed(BaseException): pass
    most = refusals_seen = kills = 0
    for seed in range(200):
        rng = random.Random(seed); now = [1e9]; asks, refused = [], []
        codes = [f"Code{seed:03d}x{i:03d}" for i in range(rng.randint(1, 50))]
        s, folder = fresh(f"h{seed}", codes)
        def fetch(code, inc):
            asks.append(now[0])
            x = rng.random()
            if x < .03: refused.append(now[0]); return "refused", "login"
            if x < .05: refused.append(now[0]); raise Killed      # refused, but the run dies before it can say so
            f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
        def sleep(x): now[0] += x
        for _ in range(400):
            try: rc = reels.run(s, folder, fetch, lambda f: None, lambda: now[0], sleep, lambda *x: None)
            except Killed: rc = 3; kills += 1
            if rc == 0: break
            assert rc == 3; now[0] += rng.choice([1, 50, 3600, 40000, DAY]); s = reels.State()      # a new run reads the disk
        assert rc == 0 and legal(asks, refused), seed
        assert sorted(os.listdir(folder)) == sorted(c + ".mp4" for c in codes)      # each exactly once, none lost
        assert all((folder/(c + ".mp4")).read_text() == c for c in codes) and len(asks) == len(codes) + len(refused)
        most = max(most, len(codes)); refusals_seen += len(refused)
    assert refusals_seen > 20 and kills > 10 and most > 40
    assert not legal([0, 59], []) and not legal([i*60 for i in range(21)], []) and not legal([0, 100], [0])     # the judge can fail
    print(f"PASS pacing - 200 histories, {refusals_seen} refusals ({kills} in runs that died): 60s apart, 20 a day, 24h quiet after a refusal, nothing lost or repeated")

    s, folder = fresh("skip", [A, B]); shutil.copy(good, folder/f"{A}.mp4"); shutil.copy(cut, folder/f"{B}.mp4"); before = (folder/f"{B}.mp4").read_bytes()
    def never(*x): raise AssertionError("asked Instagram")
    assert reels.run(s, folder, fetch=never, say=lambda *x: None) == 1
    assert list(s.d["failed"]) == [B] and (folder/f"{B}.mp4").read_bytes() == before
    s, folder = fresh("case", [a]); (folder/f"{A}.mp4").write_text("first")
    def lower(code, inc): f = inc/f"{code}.mp4"; f.write_text("second"); return "ok", f
    reels.run(s, folder, lower, lambda f: None, say=lambda *x: None)
    assert (folder/f"{A}.mp4").read_text() == "first"
    print("PASS existing files are skipped and never overwritten, even when codes differ only by case")

    quiet = lambda *x: None
    s, folder = fresh("dead", ["DEADLINK001", A, B]); now = [1e9]; asks = []
    def dead(code, inc):
        asks.append((now[0], code))
        if code.startswith("DEAD"): return "refused", "gone"
        f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
    def later(x): now[0] += x
    go = lambda: reels.run(s, folder, dead, lambda f: None, lambda: now[0], later, quiet)
    assert go() == 3 and go() == 3 and len(asks) == 1
    now[0] += DAY; assert go() == 3 and sorted(os.listdir(folder)) == sorted([A + ".mp4", B + ".mp4"]) and [c for _, c in asks] == ["DEADLINK001", A, B, "DEADLINK001"]
    print("PASS one dead link does not block the others, and still costs 24 quiet hours each time")

    for name, damage in (("gone", None), ("empty", ""), ("torn", '{"queue": ['), ("list", "[]"), ("bare", "{}"), ("null", "null"), ("half", '{"queue": [], "asked": []}')):
        s, folder = fresh("lost-" + name, [A]); p = reels.HOME/"state.json"
        p.unlink() if damage is None else p.write_text(damage)
        for _ in range(2):      # the second start must remember it too
            s = reels.State(); reels.add(s, [A]); assert reels.run(s, folder, fetch=never, say=quiet) == 3, name
    reels.HOME = T/"brand-new"; reels.HOME.mkdir(); assert reels.State().d["refused"] is None
    print("PASS a missing or damaged record means 24 quiet hours, a first use does not")

    s, folder = fresh("bad", [A]); now = [1e9]
    def saves(text):
        def f(code, inc): p = inc/f"{code}.mp4"; assert not p.exists(); p.write_text(text); return "ok", p
        return f
    judge = lambda f: "cut off" if Path(f).read_text() == "cut" else None
    assert reels.run(s, folder, saves("cut"), judge, lambda: now[0], later, quiet) == 1 and not os.listdir(folder)
    reels.add(s, [A]); assert reels.run(s, folder, saves("whole"), judge, lambda: now[0], later, quiet) == 0
    assert (folder/f"{A}.mp4").read_text() == "whole" and [p.read_text() for p in (reels.HOME/"incoming").iterdir()] == ["cut"]
    print("PASS a bad file is kept aside and a later try can replace it")

    real, src, dest = os.link, T/"src", T/"dest.mp4"
    def far(a, b):
        if Path(a).parent != Path(b).parent or Path(a) == src: raise OSError(errno.EXDEV, "other disk")
        real(a, b)
    os.link = far
    try:
        src.write_text("one"); reels.place(src, dest); assert dest.read_text() == "one" and not src.exists()
        src.write_text("two")
        try: reels.place(src, dest); assert False
        except FileExistsError: pass
        assert dest.read_text() == "one" and src.exists() and not list(T.glob(".*.part"))
    finally: os.link = real
    print("PASS another disk: copied over, never overwriting, nothing half-written left")
    print("PASS Lean:", matches_lean())
    shutil.rmtree(T)
