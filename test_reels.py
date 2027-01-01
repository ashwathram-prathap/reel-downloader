#!/usr/bin/env python3
"""Reel downloader against hand-written expectations. No internet. Run: python3 test_reels.py"""
import errno, fcntl, importlib.util, json, os, random, shutil, signal, subprocess, sys, tempfile, time, types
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
    now, total, asks, stops, aside, empty = [0], 0, 0, 0, 0, 0
    keep = reels.time; reels.time = types.SimpleNamespace(time=lambda: now[0], strftime=keep.strftime, localtime=keep.localtime)
    def sleep(x): raise Wait      # one attempt an event: a run that would wait ends there
    for seed in range(100):      # from 60 on: few links and many refusals, so links reach their third refusal
        few = seed >= 60; rng = random.Random(seed); n = rng.randint(2, 8) if few else rng.randint(1, 60); now[0] = 0
        codes = [f"Code{seed:03d}x{i:03d}" for i in range(n)]
        s, folder = fresh(f"lean{seed}", codes); lines, real = [str(n)], []
        for _ in range(rng.choice([40, 150])):
            r, q = s.d["refused"], s.d["asked"]      # often land exactly on, or one second beside, a limit
            edges = [t for t in ((q[-1] + 60) if q else 0, (q[0] + DAY) if len(q) == 20 else 0, r["at"] + DAY if r else 0) if t]
            d = max(0, rng.choice(edges) + rng.choice([-1, 0, 1]) - now[0]) if edges and rng.random() < .5 else rng.choice([0, 30, 60, 61, 61, 61, 3000, 90000])
            kind = rng.choices("sudrln", [10, 5, 3, 60, 2, 12] if few else [70, 5, 3, 3, 2, 0])[0]; late = rng.choice([0, 1, 40, 4000]); now[0] += d
            lines.append(f"{d} {'s' if kind == 'n' else kind}" + (f" {late}" if kind == "r" else ""))      # n: answered, no file; the model's "saved"
            if kind == "l":
                (reels.HOME/"state.json").write_text(json.dumps({"queue": s.d["queue"]})); s = reels.State()
            else:
                used = []
                def fetch(code, inc):
                    nonlocal asks, aside, empty
                    if used: raise AssertionError("asked twice in one second")
                    used.append(code); asks += 1
                    if kind == "d": raise Died
                    if kind == "r": now[0] += late; aside += s.d.get("refusals", {}).get(code) == 2; return "refused", "login"
                    if kind == "n": empty += 1; return "nofile", "nothing saved"
                    if kind == "u": return "offline", "no internet"
                    f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
                try: reels.run(s, folder, fetch, lambda f: None, lambda: now[0], sleep, lambda *x: None)
                except (Wait, Died): pass
                stops += not used; s = reels.State()
            r = s.d["refused"]
            real.append(f"= {s.d['asked']} {r['at'] if r else '-'} {[codes.index(c) for c in s.d['queue']]} {[s.d.get('refusals', {}).get(c, 0) for c in s.d['queue']]}")
        out = subprocess.run([lean, "--run", proof], input="\n".join(lines), capture_output=True, text=True, check=True).stdout
        model = [x for x in out.splitlines() if x.startswith("= ")]
        assert model == real, (seed, next((i, lines[i+1], a, b) for i, (a, b) in enumerate(zip(model, real)) if a != b))
        assert out.count("depends on axioms") == 3 and "sorryAx" not in out; total += len(real)
    reels.time = keep; assert asks > 1000 and stops > 1000 and aside > 20 and empty > 20, (asks, stops, aside, empty)
    return f"{total} events ({asks} asks, {stops} held back, {aside} links set aside at a third refusal, {empty} answers with no file) leave the same record as the proven model"

# ---- Added with the fixes of January 2027. Every expectation below is stated from what should happen, not read off the code.
failures = []
def attempt(fn):
    """Runs one test. With REELS_TEST_KEEP_GOING=1 a failure is listed and the rest still run."""
    try: t = time.time(); print(f"PASS {fn.__name__.replace('_', ' ')}: {fn()}" + f" [{time.time() - t:.0f}s]" * bool(os.environ.get("REELS_TEST_KEEP_GOING")))
    except Exception as e:
        if not os.environ.get("REELS_TEST_KEEP_GOING"): raise
        failures.append(fn.__name__); print(f"FAIL {fn.__name__}: {type(e).__name__}: {str(e)[:300]}")

HERE = Path(__file__).resolve().parent
quiet = lambda *x: None
A, B = "AbCdEfGh12k", "ZyXw9--vUTs"
STAND_IN = f"""#!{sys.executable}
# Stand-in for yt-dlp. Contacts nobody. Writes the link it was given to $FAKE_LOG.
import os, shutil, sys, time
a = sys.argv[1:]
if "--version" in a: print("2026.12.12"); sys.exit(0)
open(os.environ["FAKE_LOG"], "a").write(a[-1] + "\\n")
mode, code = os.environ.get("FAKE_MODE", "ok"), a[-1].rstrip("/").rsplit("/", 1)[1]
if mode == "hang": time.sleep(60)
out = a[a.index("-o") + 1].replace("%(id)s", "31415926535" if mode == "otherid" else code).replace("%(ext)s", "mp4")
shutil.copy(os.environ["FAKE_MEDIA"], out)
"""

class Box:
    """A throwaway home for running the real command line, with the stand-in as its yt-dlp."""
    def __init__(self, name, ytdlp=STAND_IN):
        self.root = T/name; self.home, self.log = self.root/"home", self.root/"log"; self.home.mkdir(parents=True)
        self.env = {**os.environ, "REELS_HOME": str(self.home), "REELS_DOWNLOADS": str(self.root/"dl"), "FAKE_LOG": str(self.log),
                    "FAKE_MEDIA": str(T/"good.mp4"), "PYTHONUNBUFFERED": "1"}
        if ytdlp: self.install(ytdlp)
    def install(self, text):
        y = self.home/"venv/bin/yt-dlp"; y.parent.mkdir(parents=True, exist_ok=True); y.write_text(text); y.chmod(0o755)
    def run(self, *args, **env):
        return subprocess.run([sys.executable, HERE/"reels.py", *args], env={**self.env, **env}, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    def state(self): return json.loads((self.home/"state.json").read_text())
    def sent(self): return self.log.read_text().split() if self.log.exists() else []
    def lose_a_day(self):      # as if 25 hours had passed: every recorded time moves back
        d = self.state(); d["asked"] = [t - 90000 for t in d["asked"]]
        if d["refused"]: d["refused"]["at"] -= 90000
        (self.home/"state.json").write_text(json.dumps(d))

def no_lockout_when_nothing_was_sent():
    """Nothing can have reached Instagram when yt-dlp or ffprobe cannot even start, so no quiet day is owed."""
    link = f"https://www.instagram.com/reel/{A}/"
    broken = {"never installed": None, "not a program any more": f"#!{T}/no-such-python\n",
              "its Python lost the yt_dlp module": f"#!{sys.executable}\nimport sys; sys.stderr.write('ModuleNotFoundError: yt_dlp\\n'); sys.exit(1)\n"}
    for why, text in broken.items():
        b = Box("nolock-" + why.split()[0], text); r = b.run(link)
        assert r.returncode not in (0, 1, 3) and "Traceback" not in r.stderr and "setup.sh" in r.stdout, (why, r)
        b.install(STAND_IN); r = b.run()      # after the repair the very next run downloads: one request, no waiting
        assert r.returncode == 0 and b.sent() == [f"https://www.instagram.com/p/{A}/"] and list((b.root/"dl").glob(f"reels-*/{A}.mp4")), (why, r)
        assert b.state()["refused"] is None
    if not Path("/opt/homebrew/bin/ffprobe").exists():      # there the tool may fall back to Homebrew's copy
        b = Box("nolock-ffprobe"); bare = b.root/"path"; bare.mkdir()
        for _ in range(2):
            r = b.run(link, PATH=str(bare))
            assert r.returncode not in (0, 1, 3) and "Traceback" not in r.stderr and "ffmpeg" in r.stdout and b.sent() == [], r
        assert b.state()["refused"] is None and b.state()["queue"] == [A]
    keep = reels.YTDLP; reels.YTDLP = T/"nolock-bad-interpreter"; reels.YTDLP.write_text(f"#!{T}/no-such-python\n"); reels.YTDLP.chmod(0o755)
    try: kind = reels.fetch(A, T)[0]      # breaks between the start check and the download
    finally: reels.YTDLP = keep
    assert kind == "local", kind      # "local" stops the run without the 24 hours
    return "missing, broken and half-installed yt-dlp and a missing ffprobe stop the run before anything is asked or recorded"

def ctrl_c():
    """Ctrl-C while waiting owes nothing. Ctrl-C while Instagram is being asked keeps the 24 hours: the answer is unknown."""
    def interrupt(b, at, **env):
        p = subprocess.Popen([sys.executable, HERE/"reels.py"], env={**b.env, **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        seen = ""
        while at not in seen:
            line = p.stdout.readline(); assert line, (seen, p.stderr.read())
            seen += line
        time.sleep(1); os.killpg(p.pid, signal.SIGINT); out, err = p.communicate(timeout=30)
        return p.returncode, seen + out, err
    b = Box("ctrlc-wait"); assert b.run("--add", f"instagram.com/p/{A}", f"instagram.com/p/{B}").returncode == 0
    rc, out, err = interrupt(b, "waiting")
    assert rc == 130 and "Traceback" not in err and b.state()["refused"] is None and b.state()["queue"] == [B] and len(b.sent()) == 1, (rc, out, err)
    assert "24" not in out.split("Interrupted")[1]
    b = Box("ctrlc-ask"); assert b.run("--add", f"instagram.com/p/{A}").returncode == 0
    rc, out, err = interrupt(b, "downloading", FAKE_MODE="hang")
    assert rc == 130 and "Traceback" not in err and "24 hours" in out.split("Interrupted")[1] and b.state()["queue"] == [A], (rc, out, err)
    r = b.run(); assert r.returncode == 3 and "24 quiet hours" in r.stdout and len(b.sent()) == 1, r      # still held back, nothing more sent
    return "while waiting: no quiet time and a plain message; while asking: the 24 hours stay, and the message says so"

def link_with_no_file_is_set_aside():
    """yt-dlp ends without an error but leaves no file for the link: asked once, set aside, the rest go on."""
    b = Box("nofile"); assert b.run("--add", "https://www.instagram.com/p/STUCKcode01/").returncode == 0
    r = b.run(FAKE_MODE="otherid"); assert r.returncode == 1 and "Traceback" not in r.stderr, r
    for _ in range(3):
        b.lose_a_day(); r = b.run(FAKE_MODE="otherid"); assert r.returncode == 0, r
    assert b.sent() == ["https://www.instagram.com/p/STUCKcode01/"] and b.state()["queue"] == [] and "STUCKcode01" in b.state()["failed"]
    s, folder = fresh("nofile-run", ["STUCKcode01", A, B]); now = [1e9]; asks = []
    def fetch(code, inc):
        asks.append((now[0], code))
        if code.startswith("STUCK"): return reels.outcome(0, "", inc/f"{code}.mp4")
        f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
    def later(x): now[0] += x
    assert reels.run(s, folder, fetch, lambda f: None, lambda: now[0], later, quiet) == 1
    assert [c for _, c in asks] == ["STUCKcode01", A, B] and sorted(os.listdir(folder)) == sorted([A + ".mp4", B + ".mp4"])
    assert list(s.d["failed"]) == ["STUCKcode01"] and s.d["queue"] == [] and s.d["refused"] is None and legal([t for t, _ in asks], [])
    return "asked once in four days instead of daily, and the two links behind it were saved in the same run, 60 seconds apart"

def dead_link_leaves_after_three_refusals():
    """A deleted Reel is refused every time. Three tries, a day apart, and then it is out of the way for good."""
    s, folder = fresh("dead3", ["DEADLINK001"]); now = [1e9]; asks, refused = [], []
    def fetch(code, inc):
        asks.append((now[0], code))
        if code.startswith("DEAD"): refused.append(now[0]); return "refused", "gone"
        f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
    def later(x): now[0] += x
    go = lambda: reels.run(s, folder, fetch, lambda f: None, lambda: now[0], later, quiet)
    codes = lambda: [c for _, c in asks]
    assert go() == 3 and codes() == ["DEADLINK001"]                                                   # day 1
    now[0] += DAY + 1; reels.add(s, [A]); assert go() == 3 and codes() == ["DEADLINK001"] * 2         # day 2: the dead one is first in line
    now[0] += DAY + 1; assert go() == 3 and codes() == ["DEADLINK001"] * 2 + [A, "DEADLINK001"]       # day 3: the new link, then the third refusal
    assert s.d["queue"] == [] and "DEADLINK001" in s.d["failed"] and os.listdir(folder) == [A + ".mp4"]
    for _ in range(10):                                                                               # ten more days: never asked again
        now[0] += DAY + 1; assert go() == 0
    assert len(asks) == 4 and legal([t for t, _ in asks], refused)
    now[0] += DAY; reels.add(s, ["DEADLINK001"]); assert s.d["queue"] == ["DEADLINK001"] and "DEADLINK001" not in s.d["failed"]
    for n in (5, 6, 7):                                                                               # added again by hand: three more tries, no more
        assert go() == 3 and len(asks) == n; now[0] += DAY + 1
    assert go() == 0 and len(asks) == 7 and legal([t for t, _ in asks], refused)
    return "3 requests for the dead link in 13 days instead of 13, each still followed by 24 quiet hours; adding it again gives 3 more"

def remove_command():
    b = Box("remove"); link = lambda c: f"https://www.instagram.com/reel/{c}/"
    assert b.run("--add", link(A), link(B), link("CcCcCcCc333")).returncode == 0
    r = b.run("--remove", link(B)); assert r.returncode == 0 and b.state()["queue"] == [A, "CcCcCcCc333"], r      # by link
    r = b.run("--remove", "CcCcCcCc333"); assert r.returncode == 0 and b.state()["queue"] == [A], r               # by the code --status shows
    r = b.run("--remove", link(B), "nonsense"); assert r.returncode == 2 and b.state()["queue"] == [A], r         # not queued: nothing changes
    assert b.sent() == [] and b.state()["asked"] == [] and b.state()["refused"] is None                           # removing never asks or unlocks
    s, folder = fresh("remove-lock", [A, B]); s.d["refused"] = {"code": A, "at": 5.0, "why": "x"}; s.d["asked"] = [1.0, 5.0]; s.save()
    reels.remove(s, [A]); d = reels.State().d
    assert d["queue"] == [B] and d["refused"] == {"code": A, "at": 5.0, "why": "x"} and d["asked"] == [1.0, 5.0]
    return "--remove takes a link or a code out of the queue and leaves the pacing record alone"

def custom_folder_is_searched():
    """A Reel already in the --folder in use is not asked for again."""
    s, _ = fresh("custom", [A]); out = T/"custom-elsewhere"; out.mkdir(); (out/f"{A}.mp4").write_text("the earlier copy")
    def never(*x): raise AssertionError("asked Instagram")
    assert reels.run(s, out, never, lambda f: None, say=quiet) == 0
    assert (out/f"{A}.mp4").read_text() == "the earlier copy" and s.d["failed"] == {} and s.d["queue"] == []
    return "no request, file untouched"

def disk_without_hard_links():
    """exFAT and FAT disks and some network shares have no hard links: the file is copied, still never overwriting."""
    real = os.link
    def nolinks(a, b):
        raise OSError(errno.EXDEV, "other disk") if Path(a).parent != Path(b).parent else OSError(errno.EPERM, "Operation not permitted")
    os.link = nolinks
    try:
        far = T/"nolinks"; far.mkdir(); src, dest = T/"nl-src", far/"dest.mp4"
        src.write_bytes(b"one" * 50000); reels.place(src, dest)
        assert dest.read_bytes() == b"one" * 50000 and not src.exists() and os.listdir(far) == ["dest.mp4"]
        src.write_text("two")
        try: reels.place(src, dest); assert False, "overwrote"
        except FileExistsError: pass
        assert dest.read_bytes() == b"one" * 50000 and src.read_text() == "two" and os.listdir(far) == ["dest.mp4"]
        copy = shutil.copy2      # the disk fills up half way: no half file and no empty name may be left behind
        def full(a, b): Path(b).write_text("ha"); raise OSError(errno.ENOSPC, "No space left on device")
        shutil.copy2 = full
        try: reels.place(src, far/"other.mp4"); assert False, "no error"
        except OSError as e: assert e.errno == errno.ENOSPC
        finally: shutil.copy2 = copy
        assert os.listdir(far) == ["dest.mp4"] and src.read_text() == "two"
        s, folder = fresh("nolinks-run", [A, B]); now = [1e9]; asks = []      # the whole run, as the user meets it
        def fetch(code, inc): asks.append(code); f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
        def later(x): now[0] += x
        assert reels.run(s, folder, fetch, lambda f: None, lambda: now[0], later, quiet) == 0
        assert asks == [A, B] and sorted(os.listdir(folder)) == sorted([A + ".mp4", B + ".mp4"]) and (folder/f"{A}.mp4").read_text() == A
        s, folder = fresh("nolinks-gone", [A, B]); asks = []; move = reels.place      # a folder that cannot be written at all
        def unplugged(a, b): raise OSError(errno.EIO, "Input/output error")
        reels.place = unplugged
        try: assert reels.run(s, folder, fetch, lambda f: None, lambda: now[0], later, quiet) == 3 and asks == [A]
        finally: reels.place = move
        assert s.d["queue"] == [B] and A in s.d["failed"] and [f.read_text() for f in (reels.HOME/"incoming").iterdir()] == [A]
    finally: os.link = real
    return "copied whole, never overwriting, nothing left behind when the copy fails; a folder that cannot be written stops the run with the file kept"

def clock_set_back_message():
    s, folder = fresh("back", [A, B]); now = [1e9]; said = []
    class Stop(BaseException): pass
    def once(x): raise Stop
    def fetch(code, inc): f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
    go = lambda: reels.run(s, folder, fetch, lambda f: None, lambda: now[0], once, said.append)
    try: go()
    except Stop: pass
    now[0] -= 2 * DAY; assert go() == 3      # still waits: that is the safe direction
    assert "20 Reels" not in said[-1] and "clock" in said[-1] and time.strftime("%Y", time.localtime(1e9)) in said[-1], said[-1]
    s, folder = fresh("limit", [A]); s.d["asked"] = [1e9 + 61 * i for i in range(20)]; now[0] = 1e9 + 61 * 19 + 3600; said.clear()
    assert go() == 3 and "20 Reels in 24 hours is the limit" in said[-1], said      # the real limit keeps its own words
    s, folder = fresh("refusal", [A]); s.d["refused"] = {"code": A, "at": now[0] - 100, "why": "login"}; said.clear()
    assert go() == 3 and "24 quiet hours, because of: login" in said[-1], said
    return "a record ahead of the clock is named as such, with a full date; the two real limits keep their own messages"

def odd_record_shapes():
    """A record that is valid JSON but the wrong shape is a damaged record: 24 quiet hours, no crash, no request."""
    def never(*x): raise AssertionError("asked Instagram")
    shapes = ('{"queue": [], "asked": [], "refused": 5}', '{"queue": ["AbCdEfGh12k"], "asked": ["yesterday"], "refused": null}',
              '{"queue": "AbCdEfGh12k", "asked": [], "refused": null}', '{"queue": ["AbCdEfGh12k"], "asked": [], "refused": {}}',
              '{"queue": ["AbCdEfGh12k"], "asked": [NaN], "refused": null}', '{"queue": ["AbCdEfGh12k"], "asked": [true], "refused": null}',
              '{"queue": [["AbCdEfGh12k"]], "asked": [], "refused": null}', '{"queue": ["../../../x"], "asked": [], "refused": null}',
              '{"queue": ["AbCdEfGh12k"], "asked": [], "refused": {"at": "noon", "why": "x"}}', '{"queue": ["AbCdEfGh12k"], "asked": {}, "refused": null}')
    for i, text in enumerate(shapes):
        s, folder = fresh(f"shape{i}", []); (reels.HOME/"state.json").write_text(text)
        for _ in range(2):
            s = reels.State(); reels.add(s, [A]); assert reels.run(s, folder, fetch=never, say=quiet) == 3, text
        assert s.d["queue"] == [A], text
    s, folder = fresh("shape-old", [A]); (reels.HOME/"state.json").write_text('{"queue": ["AbCdEfGh12k"], "asked": [5.0], "refused": null, "failed": {}}')
    assert reels.State().d["refused"] is None and reels.State().d["asked"] == [5.0]      # a record written by the first version still loads
    return f"{len(shapes)} wrong shapes, none crashes, none lets a request through"

def launcher_and_status():
    b = Box("launcher"); assert b.run("--add", f"instagram.com/p/{A}").returncode == 0
    bin_ = b.root/"bin"; bin_.mkdir(); os.symlink(HERE/"reels", bin_/"reels"); os.symlink("reels", bin_/"again")      # a link, and a relative link to it
    for name in ("reels", "again"):
        r = subprocess.run([bin_/name, "--status"], env=b.env, capture_output=True, text=True)
        assert r.returncode == 0 and json.loads(r.stdout)["queue"] == [A], r
    r = subprocess.run(["reels", "--status"], env={**b.env, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}, capture_output=True, text=True)
    assert r.returncode == 0 and json.loads(r.stdout)["queue"] == [A], r
    with open(b.home/"lock", "w") as lock:      # as while another run is going
        fcntl.flock(lock, fcntl.LOCK_EX)
        r = b.run("--status"); assert r.returncode == 0 and json.loads(r.stdout)["queue"] == [A], r
        r = b.run("--add", f"instagram.com/p/{B}"); assert r.returncode != 0 and "--status" in r.stderr, r
    assert b.state()["queue"] == [A]
    return "a symlinked launcher finds reels.py; --status answers during a run, --add says it cannot"

def setup_warns_about_old_ytdlp():
    """setup.sh with stand-ins for python3, pip and yt-dlp: no network. The old version is the one pip gives Python 3.9."""
    seen = {}
    for version in ("2025.10.14", time.strftime("%Y.%m.%d")):
        root = T/("setup-" + version); fake = root/"bin"; fake.mkdir(parents=True)
        (fake/"python3").write_text(f"""#!/bin/sh
[ "$1" = -m ] || exit 9
mkdir -p "$3/bin"; ln -s {sys.executable} "$3/bin/python"
printf '#!/bin/sh\\nexit 0\\n' > "$3/bin/pip"; printf '#!/bin/sh\\necho {version}\\n' > "$3/bin/yt-dlp"; chmod +x "$3/bin/pip" "$3/bin/yt-dlp"
"""); (fake/"python3").chmod(0o755)
        r = subprocess.run(["sh", HERE/"setup.sh"], env={**os.environ, "REELS_HOME": str(root/"home"), "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}"},
                           capture_output=True, text=True)
        assert r.returncode == 0 and version in r.stdout and "Ready" in r.stdout, r
        seen[version] = "Warning" in r.stdout
    assert list(seen.values()) == [True, False], seen
    return "prints the yt-dlp version it installed; warns for 2025.10.14, not for one dated today"

def pacing_survives_everything():
    """The promise, counted directly by legal(), over whole random histories that use every path touched by the fixes:
    links with no file, dead links, yt-dlp failing to start, Ctrl-C while waiting and while asking, runs that die,
    links removed and added again, and records lost or damaged in several ways."""
    class Killed(BaseException): pass
    keep = reels.time; now = [0.0]
    reels.time = types.SimpleNamespace(time=lambda: now[0], strftime=keep.strftime, localtime=keep.localtime)
    seen = dict(asks=0, refusals=0, aside=0, nofile=0, unstarted=0, killed=0, ctrlc_ask=0, ctrlc_wait=0, removed=0, readded=0, lost=0, runs=0)
    damage = (None, "", '{"queue": [', "[]", '{"queue": "x", "asked": [], "refused": null}', '{"queue": [], "asked": ["y"], "refused": 5}',
              '{"queue": [], "asked": [NaN], "refused": null}')
    try:
        for seed in range(300):
            rng = random.Random(70000 + seed); now[0] = 1e9
            asks, quiet_from, refusals, lives, removed, forgotten = [], [], {}, {}, set(), set()
            def new(): c = f"{'Dead' if rng.random() < .15 else 'Live'}{seed:03d}x{len(lives):03d}"; lives[c] = 1; return c
            s, folder = fresh(f"all{seed}", [new() for _ in range(rng.randint(1, 30))])
            def fetch(code, inc):
                assert code in s.d["queue"] and code not in removed, "asked for a link that is not queued"
                asks.append((now[0], code)); x = rng.random(); seen["asks"] += 1
                if code.startswith("Dead") or x < .04:
                    quiet_from.append(now[0]); refusals[code] = refusals.get(code, 0) + 1; seen["refusals"] += 1
                    seen["aside"] += refusals[code] % 3 == 0; return "refused", "login"
                if x < .06: quiet_from.append(now[0]); seen["killed"] += 1; raise Killed      # the answer never arrives: may have been a refusal
                if x < .08: quiet_from.append(now[0]); seen["ctrlc_ask"] += 1; raise KeyboardInterrupt
                if x < .11: seen["nofile"] += 1; return "nofile", "nothing saved"
                if x < .13: seen["unstarted"] += 1; return "local", "yt-dlp could not be started"
                if x < .15: return "offline", "no internet"
                f = inc/f"{code}.mp4"; f.write_text(code); return "ok", f
            def sleep(x):
                if rng.random() < .03: seen["ctrlc_wait"] += 1; raise KeyboardInterrupt
                now[0] += x
            def go():
                nonlocal s
                seen["runs"] += 1
                try: rc = reels.run(s, folder, fetch, lambda f: None, lambda: now[0], sleep, quiet)
                except (Killed, KeyboardInterrupt): rc = 3
                s = reels.State(); return rc      # the next run is a new process and reads the disk
            for _ in range(rng.randint(5, 60)):
                now[0] += rng.choice([0, 1, 59, 60, 61, 90, 3600, 40000, DAY - 1, DAY, DAY + 1, 3 * DAY]); e = rng.random()
                if e < .08 and s.d["queue"]:
                    c = rng.choice(s.d["queue"]); assert reels.remove(s, [c]) == [c]; removed.add(c); seen["removed"] += 1
                elif e < .16:
                    c = new() if rng.random() < .5 else rng.choice(list(lives))
                    if c in s.d["queue"]: continue
                    lives[c] += 1; removed.discard(c); forgotten.discard(c); reels.add(s, [c]); seen["readded"] += 1
                elif e < .21:      # the record is lost or damaged; the user queues the waiting links again
                    waiting = list(s.d["queue"]); forgotten |= set(s.d["failed"]); text = rng.choice(damage); p = reels.HOME/"state.json"
                    p.unlink() if text is None else p.write_text(text)
                    s = reels.State(); quiet_from.append(now[0]); seen["lost"] += 1
                    for c in waiting: lives[c] += 1
                    reels.add(s, waiting)
                else: go()
            for _ in range(3000):      # then run it until the queue is empty: it must get there
                if go() in (0, 1): break
                now[0] += rng.choice([50, 3600, 40000, DAY])
            times = [t for t, _ in asks]
            assert s.d["queue"] == [], (seed, "never finished")
            assert legal(times, quiet_from), (seed, "a pacing promise was broken")
            saved = {n[:-4] for n in os.listdir(folder)}
            assert all((folder/f"{c}.mp4").read_text() == c for c in saved) and not any(c.startswith("Dead") for c in saved), seed
            for c in lives:      # every link is accounted for, in one place
                assert (c in saved) + (c in s.d["failed"]) <= 1 and (c in saved or c in s.d["failed"] or c in removed or c in forgotten), (seed, c)
                assert refusals.get(c, 0) <= 3 * lives[c], (seed, c, "asked for again after three refusals")
    finally: reels.time = keep
    assert all(seen[k] > 50 for k in ("refusals", "aside", "nofile", "unstarted", "killed", "ctrlc_ask", "ctrlc_wait", "removed", "readded", "lost")), seen
    assert not legal([0, 60, 86400], [60]) and not legal([0, 86399], [0]) and legal([0, 86400], [0])      # the judge can fail, and is exact at the edge
    return (f"300 histories, {seen['runs']} runs, {seen['asks']} requests, {seen['refusals']} refusals ({seen['aside']} third refusals), {seen['nofile']} with no file, "
            f"{seen['unstarted']} yt-dlp not starting, {seen['killed']} dead runs, {seen['ctrlc_ask'] + seen['ctrlc_wait']} Ctrl-C, {seen['lost']} lost records, "
            f"{seen['removed']} removed, {seen['readded']} added again: 60s apart, 20 a day, 24h quiet after every refusal, every link accounted for")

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
    assert reels.outcome(0, "", good) == ("ok", good)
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
    for t in (no_lockout_when_nothing_was_sent, ctrl_c, link_with_no_file_is_set_aside, dead_link_leaves_after_three_refusals, remove_command,
              custom_folder_is_searched, disk_without_hard_links, clock_set_back_message, odd_record_shapes, launcher_and_status, setup_warns_about_old_ytdlp,
              pacing_survives_everything): attempt(t)
    attempt(matches_lean)
    shutil.rmtree(T)
    if failures: sys.exit("FAILED: " + ", ".join(failures))
