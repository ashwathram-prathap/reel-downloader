"""Queue, pacing, refusal stop and file check around yt-dlp. Public Reels only: no login, no cookies.
Only download what you have permission to download. Instagram's terms restrict automated collection.
Usage: reels LINK...      queue the links and download everything queued ("-" reads links from stdin)
       reels --add LINK...   queue only
       reels                 download what is queued
       reels --status        show the queue
       reels --remove LINK...   take links (or their codes, as --status shows them) out of the queue
       --folder DIR          default: latest ~/Downloads/reels-DATE folder"""
import argparse, fcntl, json, math, os, random, re, shutil, subprocess, sys, time
from pathlib import Path

HOME = Path(os.environ.get("REELS_HOME", Path.home()/".local/share/reels"))
DOWNLOADS = Path(os.environ.get("REELS_DOWNLOADS", Path.home()/"Downloads"))
YTDLP = HOME/"venv/bin/yt-dlp"      # inside HOME, so a test home can never reach the real downloader
GAP, JITTER, DAY, PER_DAY = 60, 30, 86400, 20      # seconds, seconds, seconds, Reels per 24 hours
LINK = re.compile(r"(?<![\w.@/-])(?:https?://)?(?:www\.|m\.)?instagram\.com/(?!share/)(?:[\w.]+/)?(?:p|reels?|tv)/"
                  r"([A-Za-z0-9_-]{8,15})(?![A-Za-z0-9_-])", re.I | re.A)
OFFLINE = ("Failed to resolve", "Network is unreachable", "No route to host")      # never reached Instagram
STRIKES = 3      # refusals of one link before it is set aside, so a deleted or private Reel cannot be asked for forever
DIED = "a run died before Instagram's answer was recorded"
CODE = re.compile(r"[A-Za-z0-9_-]{8,15}", re.A)

def parse(text):
    """Reel codes in the text, first mention first, no repeats. Codes are case sensitive."""
    return list(dict.fromkeys(LINK.findall(re.sub(r"(?=https?://)", " ", text, flags=re.I))))      # links pasted with no space

def wait_needed(now, asked, refused_at):
    """Seconds until Instagram may be asked again. asked is oldest first."""
    until = [now]
    if asked: until.append(asked[-1] + GAP)
    if len(asked) >= PER_DAY: until.append(asked[-PER_DAY] + DAY)
    if refused_at is not None: until.append(refused_at + DAY)
    return max(until) - now

def tool(name):
    return shutil.which(name) or f"/opt/homebrew/bin/{name}"

def missing():
    """What has to be installed before anything is asked or recorded, or None. Contacts nobody."""
    for name in ("ffmpeg", "ffprobe"):
        if not os.access(tool(name), os.X_OK): return f"{name} was not found. Install ffmpeg (it brings ffprobe) and put it on your PATH."
    try: ok = subprocess.run([str(YTDLP), "--ignore-config", "--version"], capture_output=True, stdin=subprocess.DEVNULL, timeout=120).returncode == 0
    except (OSError, subprocess.SubprocessError): ok = False
    return None if ok else f"yt-dlp is missing or broken in {YTDLP.parent.parent}. Run ./setup.sh (again), then try again."

def check(path):
    """Problem with the file, or None. Decodes every frame and compares the count with the file's own index."""
    r = subprocess.run([tool("ffprobe"), "-v", "error", "-threads", "4", "-count_frames", "-show_entries",
        "stream=codec_type,codec_name,duration,nb_frames,nb_read_frames", "-of", "json", str(path)],
        capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode or r.stderr.strip(): return "does not decode cleanly: " + (r.stderr.strip().splitlines() or ["?"])[0][:150]
    length = {}
    for s in json.loads(r.stdout).get("streams", []):
        kind = s["codec_type"]
        if kind not in ("video", "audio") or kind in length: continue
        want, got = int(s.get("nb_frames", 0)), int(s.get("nb_read_frames", 0))
        if not want or abs(want - got) > 2: return f"{kind} is incomplete: {got} of {want} frames"
        length[kind] = float(s["duration"])
    for kind in ("video", "audio"):
        if kind not in length: return f"no {kind}"
    if length["audio"] < 0.9 * length["video"]: return f"audio ends early: {length['audio']:.1f}s of {length['video']:.1f}s"
    if length["video"] < 0.9 * length["audio"]: return f"video ends early: {length['video']:.1f}s of {length['audio']:.1f}s"
    return None

def fetch(code, folder):
    """(kind, detail): ok with the file, or refused, offline, local, nofile."""
    try: r = subprocess.run([str(YTDLP), "--ignore-config", "--no-cookies", "--no-cookies-from-browser", "--no-playlist",
        "--retries", "0", "--extractor-retries", "0", "--fragment-retries", "0", "--no-cache-dir", "--quiet", "--no-warnings",
        # One file with sound if there is one, otherwise best video plus audio.
        "-f", "b/bv*+ba", "--merge-output-format", "mp4", "--ffmpeg-location", str(Path(tool("ffmpeg")).parent),
        "-o", str(folder/"%(id)s.%(ext)s"), f"https://www.instagram.com/p/{code}/"],
        capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except OSError as e:
        if e.filename != str(YTDLP): raise
        return "local", f"yt-dlp could not be started, so nothing was sent ({e.strerror}). Run ./setup.sh again."
    return outcome(r.returncode, r.stderr, folder/f"{code}.mp4")

def outcome(rc, err, path):
    line = next((x for x in err.splitlines() if x.startswith("ERROR")), err.strip()[:200] or f"exit {rc}")[:300]
    if rc == 0: return ("ok", path) if path.exists() else ("nofile", f"yt-dlp finished but saved no {path.name} (a post with several videos, or none?)")
    if "No space left" in err: return "local", line
    if any(x in err for x in OFFLINE): return "offline", line
    return "refused", line          # anything unclear counts as a refusal

def number(x): return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
SHAPE = {"queue": lambda v: isinstance(v, list) and all(isinstance(c, str) and CODE.fullmatch(c) for c in v),
         "asked": lambda v: isinstance(v, list) and all(map(number, v)),
         "refused": lambda v: v is None or (isinstance(v, dict) and number(v.get("at")) and "why" in v),
         "failed": lambda v: isinstance(v, dict),
         "refusals": lambda v: isinstance(v, dict) and all(isinstance(n, int) for n in v.values())}

class State:
    def __init__(self):
        self.path = HOME/"state.json"
        self.d = {"queue": [], "asked": [], "refused": None, "failed": {}, "refusals": {}}
        used = (HOME/"used").exists()      # left by the first save, so a lost record is noticed
        try: d = json.loads(self.path.read_text()) if self.path.exists() else None
        except ValueError: d = {}      # damaged: treated like a lost record
        if isinstance(d, dict): d = {k: v for k, v in d.items() if k not in SHAPE or SHAPE[k](v)}; self.d.update(d)      # a wrong-shaped part counts as lost
        if (used or d is not None) and not (isinstance(d, dict) and {"queue", "asked", "refused"} <= set(d)):
            self.d["refused"] = {"code": None, "at": time.time(), "why": "the record of earlier downloads was lost"}; self.save()
    def save(self):
        t = self.path.with_suffix(".tmp"); t.write_text(json.dumps(self.d, indent=1)); os.replace(t, self.path); (HOME/"used").touch()

def have(folder=None):
    """Codes already saved in any reels-* folder or in the folder in use. Reads exact names: the disk ignores case, codes do not."""
    return {n[:-4]: d/n for d in sorted(DOWNLOADS.glob("reels-*")) + [folder] * (folder is not None) if d.is_dir() for n in os.listdir(d) if n.endswith(".mp4")}

def add(state, codes):
    for c in codes:
        state.d["failed"].pop(c, None); state.d["refusals"].pop(c, None)
        if c not in state.d["queue"]: state.d["queue"].append(c)
    state.save()

def remove(state, codes):
    """Takes the codes out of the queue. Touches nothing the pacing depends on."""
    gone = [c for c in codes if c in state.d["queue"]]
    state.d["queue"] = [c for c in state.d["queue"] if c not in gone]
    for c in gone: state.d["refusals"].pop(c, None)
    state.save(); return gone

def place(src, dest):
    """Move without ever overwriting, also to another disk or to one without hard links (exFAT, FAT, some shares)."""
    try: os.link(src, dest)
    except FileExistsError: raise
    except OSError:
        tmp = dest.with_name(f".{dest.name}.part")
        open(dest, "xb").close()      # fails if the name is taken; from here on the (empty) name is ours to fill
        try: shutil.copy2(src, tmp); os.replace(tmp, dest)
        except BaseException:
            for f in (tmp, dest):
                if f.exists(): f.unlink()
            raise
    os.unlink(src)

def run(state, folder, fetch=fetch, check=check, clock=time.time, sleep=time.sleep, say=print):
    """0 all done, 1 some files bad, 3 stopped with links still queued."""
    d, bad, total, n = state.d, 0, len(state.d["queue"]), 0
    incoming = HOME/"incoming"; incoming.mkdir(parents=True, exist_ok=True)
    while d["queue"]:
        code = d["queue"][0]; n += 1; tag = f"[{n}/{total}] {code}"
        old = have(folder).get(code)
        if old:
            problem = check(old)
            say(f"{tag}  already here" if not problem else f"{tag}  already here but {problem}. Left alone: {old}")
            if problem: d["failed"][code] = problem; bad += 1
            d["queue"].pop(0); state.save(); continue
        r = d["refused"]
        wait = wait_needed(clock(), d["asked"], r and r["at"])
        if wait > GAP + JITTER:
            why = (f"24 quiet hours, because of: {r['why']}" if r and r["at"] + DAY > clock() else
                   f"{PER_DAY} Reels in 24 hours is the limit" if len(d["asked"]) >= PER_DAY and d["asked"][-PER_DAY] + DAY > clock() + GAP + JITTER else
                   "the last download is recorded at a later time than this computer's clock shows now (was the date set back?)")
            say(f"STOPPED: {why}. {len(d['queue'])} still queued. Next try after {time.strftime('%a %d %b %Y %H:%M', time.localtime(clock() + wait))}.")
            return 3
        if wait > 0:
            wait += random.uniform(0, JITTER); say(f"{tag}  waiting {wait:.0f}s"); sleep(wait)
        # Saved first as if refused: if this run dies before the answer, the next one still stays quiet for 24 hours.
        d["asked"] = (d["asked"] + [clock()])[-PER_DAY:]
        d["refused"] = {"code": code, "at": clock(), "why": DIED}; state.save()
        say(f"{tag}  downloading")
        kind, detail = fetch(code, incoming)
        if kind == "nofile":      # answered, but this link gives no file: set aside like a bad file, so it cannot block the rest
            d["refused"] = None; d["failed"][code] = detail; bad += 1; d["queue"].pop(0); d["refusals"].pop(code, None); state.save()
            say(f"{tag}  BAD: {detail}. Set aside. Anything it did save is in {incoming}"); continue
        if kind != "ok":
            d["refused"] = {"code": code, "at": clock(), "why": detail} if kind == "refused" else None
            out = ""
            if kind == "refused":
                d["queue"].pop(0); d["refusals"][code] = d["refusals"].get(code, 0) + 1
                if d["refusals"][code] < STRIKES: d["queue"].append(code)      # to the back, so one dead link cannot block the rest
                else:
                    del d["refusals"][code]; d["failed"][code] = f"refused {STRIKES} times, last: {detail}"
                    out = f"\n  Refused {STRIKES} times, so this link is set aside (deleted or private?). Add it again to retry."
            state.save()
            say(f"STOPPED ({kind}) at https://www.instagram.com/p/{code}/\n  {detail}{out}\n  {len(d['queue'])} still queued."
                + (" Not trying again for 24 hours." if kind == "refused" else ""))
            return 3
        d["refused"] = None; state.save()
        problem = check(detail)
        stuck = False
        if not problem:
            try: place(detail, folder/f"{code}.mp4")
            except FileExistsError: problem = "a different file already has this name"
            except OSError as e: problem, stuck = f"it could not be put in {folder} ({e.strerror or e})", True
        if problem:
            kept = incoming/f"{code}.bad-{int(clock())}.mp4"; os.replace(detail, kept)      # out of the way of a later try
            d["failed"][code] = problem; bad += 1; say(f"{tag}  BAD: {problem}. Kept as {kept}")
        else: say(f"{tag}  saved, full video and audio ({(folder/f'{code}.mp4').stat().st_size/1e6:.1f} MB)")
        d["queue"].pop(0); d["refusals"].pop(code, None); state.save()
        if stuck:      # the folder cannot be written: stop, rather than ask for more Reels that cannot be saved
            say(f"STOPPED: nothing can be saved in {folder}. {len(d['queue'])} still queued."); return 3 if d["queue"] else 1
    say(f"Done: {n - bad} good, {bad} bad. Folder: {folder}")
    return 1 if bad else 0

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("links", nargs="*"); p.add_argument("--add", action="store_true")
    p.add_argument("--status", action="store_true"); p.add_argument("--folder", type=Path)
    p.add_argument("--remove", action="store_true")
    a = p.parse_args()
    HOME.mkdir(parents=True, exist_ok=True)
    lock = open(HOME/"lock", "w")
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if a.status:      # only reads; the record is always replaced whole, never written in place
            try: print(json.dumps({k: v for k, v in json.loads((HOME/"state.json").read_text()).items() if k in ("queue", "refused", "failed")}, indent=1)); return 0
            except (OSError, ValueError, AttributeError): pass
        sys.exit("Another reels run is going (one Reel a minute, so it can take a while). Only --status works until it ends.")
    state = State()
    if a.status:
        print(json.dumps({k: state.d[k] for k in ("queue", "refused", "failed")}, indent=1)); return 0
    codes, unread = [], []
    for w in " ".join(sys.stdin.read() if x == "-" else x for x in a.links).split():
        got = parse(w); codes += got
        if not got: unread.append(w)
    if a.remove:
        gone = remove(state, list(dict.fromkeys(codes + [w for w in unread if CODE.fullmatch(w)])))
        print(f"Removed {len(gone)}: {' '.join(gone) or 'none of those were queued'}. {len(state.d['queue'])} queued"); return 0 if gone else 2
    if unread: print("Not public Reel links, ignored:", " ".join(unread))
    if a.links and not codes: return 2
    add(state, codes)
    if a.add: print(f"{len(state.d['queue'])} queued"); return 0
    folder = a.folder or max((d for d in DOWNLOADS.glob("reels-20*") if d.is_dir()), default=DOWNLOADS/time.strftime("reels-%Y-%m-%d"))
    problem = missing()
    if problem: print(f"Nothing was sent and no waiting is owed: {problem}"); return 4
    folder.mkdir(parents=True, exist_ok=True)
    started = time.time()
    try: return run(state, folder)
    except KeyboardInterrupt:
        r = state.d["refused"]; r = r and r["at"] >= started and r
        print("\nInterrupted " + ("while Instagram was being asked. Its answer is unknown, so this is counted as a refusal: nothing is tried "
              "for 24 hours. The queue is kept." if r and r["why"] == DIED else "while nothing was being asked, so no quiet time is owed. Run it again any time."))
        return 130

if __name__ == "__main__": sys.exit(main())
