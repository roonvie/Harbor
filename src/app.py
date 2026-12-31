import json, os, shlex, shutil, signal, subprocess, sys, threading, time, queue, re
from pathlib import Path
from urllib.parse import urlparse
import webview

HOME = Path.home() / "Library/Application Support/Harbor"
HOME.mkdir(parents=True, exist_ok=True)
VENV = HOME / "venv"
PY = str(VENV / "bin/python")
CFG, SET, HIST = HOME / "engine.json", HOME / "settings.json", HOME / "downloads.json"
os.environ["PATH"] = os.pathsep.join([str(VENV / "bin"), "/opt/homebrew/bin", "/usr/local/bin", os.environ.get("PATH", "")])
os.environ["PYTHONUTF8"] = "1"
DEFAULTS = {"meta": True, "subs": False, "quality": "ask", "playlist": False, "sponsor": False, "split": False, "aria": False, "priv": False,
            "folder": str(Path.home() / "Downloads/Harbor"), "afmt": "mp3", "container": "mp4", "langs": "en", "clip": "",
            "rate": "", "proxy": "", "browser": "", "cookies": "",
            "template": "%(title).150B [%(id)s] %(resolution)s.%(ext)s", "extra": ""}
procs, cancelled, lock = {}, set(), threading.Lock()

def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default

def bg(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()

def popen(args, err=subprocess.STDOUT):
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
                            encoding="utf-8", errors="replace", start_new_session=True)

def say(text):
    state["status"] = text

def setup():  # first run and weekly engine update
    if not lock.acquire(blocking=False):
        return
    def step(args):
        p = popen(args)
        out = p.communicate()[0]
        if p.returncode:
            raise RuntimeError(out[-400:])
        return out
    try:
        say("Setting up the download engine. The first time takes a few minutes…")
        if not Path(PY).exists():
            step([sys.executable, "-m", "venv", str(VENV)])
        step([PY, "-m", "pip", "install", "-U", "yt-dlp[default,curl-cffi]", "gallery-dl", "deno", "static-ffmpeg"])
        out = step([PY, "-c", "from static_ffmpeg import run;print('FFMPEG=' + run.get_or_fetch_platform_executables_else_raise()[0])"])
        CFG.write_text(json.dumps({"v": 2, "ffmpeg": str(Path(next(l[7:] for l in out.splitlines() if l.startswith("FFMPEG="))).parent)}))
        if not ffmpeg_ok():
            raise RuntimeError("ffmpeg does not run on this Mac")
        say("Ready")
    except Exception as e:
        say(f"Setup failed, press Update engine to retry. {e}")
    finally:
        lock.release()

def base(s):
    a = [PY, "-m", "yt_dlp", "--ignore-config", "--ffmpeg-location", load(CFG, {}).get("ffmpeg", "")]
    for key, flag in (("cookies", "--cookies"), ("browser", "--cookies-from-browser"), ("proxy", "--proxy")):
        if s[key]:
            a += [flag, s[key]]
    return a

def command(url, q, s):
    a = base(s) + ["--newline", "--progress-template",
                   "download:PROG|%(progress.downloaded_bytes|0)s|%(progress.total_bytes,progress.total_bytes_estimate|0)s|%(progress._eta_str|)s|%(info.format_id)s|%(info.title)s",
                   "-P", os.path.expanduser(s["folder"]), "-o", s["template"],
                   "--yes-playlist" if s["playlist"] else "--no-playlist"]
    if q == "audio":
        a += ["-x", "--audio-format", s["afmt"], "--audio-quality", "0"]
    else:
        res = "res" if q == "best" else f"res:{q}"
        a += ["-S", res + ",vcodec:h264,acodec:m4a", "--merge-output-format", s["container"]]
        if s["subs"]:
            a += ["--write-subs", "--write-auto-subs", "--embed-subs", "--sub-langs", s["langs"]]
    if s["meta"]:
        a += ["--embed-metadata", "--embed-chapters"] + (["--embed-thumbnail"] if q == "audio" else [])
    if s["sponsor"]:
        a += ["--sponsorblock-remove", "sponsor,selfpromo,interaction"]
    if s["split"]:
        a += ["--split-chapters"]
    if s["clip"]:
        a += ["--download-sections", "*" + s["clip"], "--force-keyframes-at-cuts"]
    if s["rate"]:
        a += ["-r", s["rate"]]
    if s["aria"] and shutil.which("aria2c"):
        a += ["--downloader", "aria2c"]
    return a + shlex.split(s["extra"]) + ["--", url]

HERE = Path(__file__).parent
state = {"newer": "", "status": "", "busy": False, "url": "", "title": "", "qualities": [], "jobs": load(HIST, [])}

def settings():
    s = {**DEFAULTS, "templates": {}, **load(SET, {})}
    if Path(os.path.expanduser(s["folder"])) == Path.home() / "Downloads":
        s["folder"] = DEFAULTS["folder"]
    return s

def ffmpeg_ok():
    d = Path(load(CFG, {}).get("ffmpeg") or "/missing")
    try:
        return all(subprocess.run([str(d / n), "-version"], capture_output=True).returncode == 0 for n in ("ffmpeg", "ffprobe"))
    except OSError:
        return False

def mb(n):
    return f"{n / 1e9:.2f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB"

def estimate(info, heights):
    seconds = info.get("duration") or 0
    size = lambda f: f.get("filesize") or f.get("filesize_approx") or (f.get("tbr") or 0) * seconds * 125
    formats = info.get("formats", [])
    audio = max((f for f in formats if f.get("vcodec") == "none"), key=lambda f: (f.get("ext") == "m4a", f.get("tbr") or 0), default={})
    out = {"audio": size(audio)}
    for h in heights:
        v = max((f for f in formats if f.get("height") and f.get("vcodec") != "none" and min(f.get("width") or f["height"], f["height"]) == h),
                key=lambda f: (str(f.get("vcodec")).startswith(("avc", "h264")), f.get("fps") or 0, f.get("tbr") or 0))
        out[str(h)] = size(v) + (size(audio) if v.get("acodec") == "none" else 0)
    if heights:
        out["best"] = out[str(heights[0])]
    return out

def social(url):
    host = urlparse(url).hostname or ""
    return any(host == d or host.endswith("." + d) for d in ("instagram.com", "facebook.com", "fb.watch", "tiktok.com"))

def only_all(url, note=""):
    state.update(url=url, title=url, qualities=["all"], thumb="", channel="", length="", bytes={}, sizes={}, status=note, busy=False)

def gallery_command(url, s):
    a = [PY, "-m", "gallery_dl", "--config-ignore", "-o", "audio=false", "-D", os.path.expanduser(s["folder"])]
    for key, flag in (("cookies", "--cookies"), ("browser", "--cookies-from-browser"), ("proxy", "--proxy"), ("rate", "--limit-rate")):
        if s[key]:
            a += [flag, s[key]]
    return a + ["--", url]

def run_gallery(j, args, private):
    files, last, ok = [], [], False
    total = lambda: mb(sum(map(os.path.getsize, files)))
    try:
        os.environ["PATH"] = load(CFG, {}).get("ffmpeg", "") + os.pathsep + os.environ["PATH"]
        p = procs[j["id"]] = popen(args)
        for line in p.stdout:
            path = line.strip().removeprefix("# ")
            if os.path.isfile(path):
                files.append(path)
                j["status"] = f"Files: {len(files)}, {total()}"
            elif path:
                last = (last + [path])[-6:]
        ok = p.wait() == 0 and bool(files)
    except Exception as e:
        last.append(str(e))
    procs.pop(j["id"], None)
    result = f"Saved, {total()}, files: {len(files)}" if ok else "Cancelled" if j["id"] in cancelled else (plain(" ".join(last)) if last else "Nothing found. You may need to sign in.")
    j.update(done=True, ok=ok, pct=100, path=files[-1] if files else "", status=result)
    if not private:
        HIST.write_text(json.dumps([x for x in state["jobs"] if x["done"] and not x["private"]][:50]))

def read_qualities(url):
    if social(url) and ("/stories" in url or "/photo" in url):
        return only_all(url)
    try:
        p = popen(base(settings()) + ["-J", "--flat-playlist", "--no-playlist", "--", url], subprocess.PIPE)
        out, err = p.communicate()
        if p.returncode:
            raise RuntimeError(err.strip()[-300:])
        info = json.loads(out)
        found = {min(f.get("width") or f["height"], f["height"]) for f in info.get("formats", [])
                 if f.get("height") and f.get("vcodec") != "none"}
        sizes = estimate(info, sorted(found, reverse=True))
        n = int(info.get("duration") or 0)
        state.update(thumb=info.get("thumbnail") or "", channel=info.get("uploader") or info.get("channel") or "", length=f"{n // 60}:{n % 60:02}" if n else "", bytes=sizes, sizes={k: "~" + mb(v) for k, v in sizes.items() if v}, url=url, title=info.get("title") or url,
                     qualities=["best", *(sorted(found, reverse=True) or ([] if social(url) else [2160, 1440, 1080, 720, 480, 360])), "audio"] + (["all"] if social(url) else []), status="")
    except Exception as e:
        if social(url):
            only_all(url, "No video found here. Try Photos and videos.")
        else:
            say(plain(str(e)))
    finally:
        state["busy"] = False

def run_job(j, args, private, expect):
    last, ok, parts = [], False, {}
    tmp = HOME / "tmp" / j["id"]
    tmp.mkdir(parents=True, exist_ok=True)
    args[-2:-2] = ["-P", f"temp:{tmp}", "--print-to-file", "after_move:filepath", str(tmp / "done.txt"), "--no-quiet", "--progress"]
    try:
        p = procs[j["id"]] = popen(args)
        for line in p.stdout:
            line = line.strip()
            if line.startswith("PROG|"):
                _, got, total, eta, fid, title = line.split("|", 5)
                parts[title, fid] = float(got), float(total)
                got = sum(g for g, t in parts.values())
                total = max(expect, sum(t for g, t in parts.values()))
                pct = min(99, 100 * got / total) if total else 0
                j.update(title=title, pct=pct, status=f"{pct:.0f}% of {mb(total)}, {eta.strip()} left")
            elif line:
                if line.startswith(("[Merger]", "[ExtractAudio]")):
                    j["status"] = "Finishing the file…"
                last = (last + [line])[-10:]
        ok = p.wait() == 0
    except Exception as e:
        last.append(str(e))
    procs.pop(j["id"], None)
    errors = [l for l in last if "ERROR" in l] or last
    log = tmp / "done.txt"
    files = [f for f in log.read_text().splitlines() if os.path.exists(f)] if log.exists() else []
    size = sum(os.path.getsize(f) for f in files)
    shutil.rmtree(tmp, ignore_errors=True)
    j.update(done=True, ok=ok, path=files[-1] if files else "", status=(f"Saved, {mb(size)}" if size else "Saved") if ok else "Cancelled" if j["id"] in cancelled else plain(" ".join(errors)))
    if not private:
        HIST.write_text(json.dumps([x for x in state["jobs"] if x["done"] and not x["private"]][:50]))

def stop_all():
    for p in list(procs.values()):
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except OSError:
            pass

REPO, VERSION = "roonvie/Harbor", "1.2"
pending = queue.Queue()
HINTS = [("resolve|timed out|connection (reset|refused)", "No internet, or the site did not answer."),
         ("sign in|log ?in|cookies|private|rate.limit", "This needs you to be signed in. In Settings, pick your browser."),
         ("unsupported url", "This link is not supported."),
         ("geo.?restrict|your country", "This video is blocked in your country."),
         ("404|unavailable|removed|does not exist", "This video is gone, or the link is wrong."),
         ("no space", "Your disk is full."),
         ("403", "The site refused. Press Update engine in Settings, then Retry.")]

def plain(text):
    return next((m for p, m in HINTS if re.search(p, text, re.I)), "Download failed: " + text[-160:])

def enqueue(url, title, q, expect=0):
    s = settings()
    try:
        args = gallery_command(url, s) if q == "all" else command(url, q, s)
    except ValueError as e:
        return say(f"Check your custom options: {e}")
    j = {"id": str(time.time_ns()), "url": url, "title": title, "quality": q, "pct": 0,
         "status": "Waiting", "done": False, "ok": False, "private": s["priv"]}
    state["jobs"].insert(0, j)
    pending.put((j, args, expect))

def worker():
    while True:
        j, args, expect = pending.get()
        if j["id"] in cancelled:
            continue
        j["status"] = "Starting"
        try:
            run_gallery(j, args, j["private"]) if j["quality"] == "all" else run_job(j, args, j["private"], expect)
            if j["id"] not in cancelled:
                subprocess.run(["osascript", "-e", "on run a", "-e", 'display notification (item 1 of a) with title "Harbor"', "-e", "end run",
                                ("Saved: " if j["ok"] else "Failed: ") + j["title"][:100]], capture_output=True)
        except Exception as e:
            if not j["done"]:
                j.update(done=True, status=plain(str(e)))

def read(url):
    auto = settings()["quality"]
    read_qualities(url)
    if auto != "ask" and state["qualities"] and state["url"] == url:
        enqueue(url, state["title"], "all" if state["qualities"] == ["all"] else auto)
        state["qualities"] = []

def check_update():
    try:
        out = subprocess.run(["curl", "-sL", "--max-time", "10", f"https://api.github.com/repos/{REPO}/releases/latest"], capture_output=True, text=True).stdout
        tag = json.loads(out)["tag_name"].lstrip("v")
        if [int(x) for x in tag.split(".")] > [int(x) for x in VERSION.split(".")]:
            state["newer"] = tag
    except Exception:
        pass

class Api:
    def state(self):
        window.confirm_close = any(not j["done"] for j in state["jobs"])
        return state

    def settings(self):
        return settings()

    def save(self, s):
        SET.write_text(json.dumps(s))

    def fetch(self, url):
        links = re.findall(r"https?://(?:(?!https?://)[^\s,])+", url or subprocess.run(["pbpaste"], capture_output=True, text=True).stdout)
        url = links[0] if links else ""
        if not url.startswith(("http://", "https://")):
            say("Copy a video link first, then press Download.")
        elif "facebook.com/stories" in url:
            say("Facebook stories can't be downloaded. Videos, reels and photos work.")
        elif "instagram.com/stories" in url and not (settings()["browser"] or settings()["cookies"]):
            say("Instagram stories need your login. In Settings, pick the browser you are signed in with.")
        elif not ffmpeg_ok() or load(CFG, {}).get("v") != 2:
            say("Video tools are not ready. Wait a minute, or press Update engine in Settings.")
        elif len(links) > 1:
            q = settings()["quality"]
            for u in links:
                if "facebook.com/stories" not in u:
                    enqueue(u, u, "all" if social(u) and ("/stories" in u or "/photo" in u) else "best" if q == "ask" else q)
            say(f"Added {len(links)} links to the queue.")
        else:
            state.update(busy=True, qualities=[], status="")
            bg(read, url)

    def start(self, q):
        s = settings()
        expect = 0 if s["playlist"] or s["clip"] else state.get("bytes", {}).get(str(q), 0)
        enqueue(state["url"], state["title"], q, expect)
        state["qualities"] = []

    def retry(self, i):
        for j in [j for j in state["jobs"] if j["id"] == i and j["done"]]:
            state["jobs"].remove(j)
            enqueue(j["url"], j["title"], j["quality"])

    def cancel(self, i):
        cancelled.add(i)
        if i in procs:
            os.killpg(procs[i].pid, signal.SIGTERM)
        for j in state["jobs"]:
            if j["id"] == i and j["status"] == "Waiting":
                j.update(done=True, status="Cancelled")

    def releases(self):
        subprocess.Popen(["open", f"https://github.com/{REPO}/releases/latest"])

    def clear(self):
        state["jobs"] = [j for j in state["jobs"] if not j["done"]]
        HIST.unlink(missing_ok=True)

    def open(self):
        folder = Path(os.path.expanduser(settings()["folder"]))
        folder.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["open", str(folder)])

    def reveal(self, i):
        for j in state["jobs"]:
            if j["id"] == i and os.path.exists(j.get("path", "")):
                subprocess.Popen(["open", "-R", j["path"]])

    def update(self):
        bg(setup)

    def choose(self):
        return subprocess.run(["osascript", "-e", "POSIX path of (choose folder)"], capture_output=True, text=True).stdout.strip()

try:
    from AppKit import NSApplication, NSImage
    from Foundation import NSBundle
    NSBundle.mainBundle().infoDictionary()["CFBundleName"] = "Harbor"
    NSApplication.sharedApplication().setApplicationIconImage_(NSImage.alloc().initWithContentsOfFile_(str(HERE / "icon.icns")))
except Exception:
    pass
window = webview.create_window("Harbor", str(HERE / "ui.html"), js_api=Api(), width=840, height=620, min_size=(640, 480))
window.events.closed += stop_all
shutil.rmtree(HOME / "tmp", ignore_errors=True)
if not ffmpeg_ok() or load(CFG, {}).get("v") != 2 or time.time() - CFG.stat().st_mtime > 7 * 86400:
    bg(setup)
bg(worker)
bg(check_update)
webview.start(localization={"global.quitConfirmation": "A download is still running. Quit anyway?"})
stop_all()
