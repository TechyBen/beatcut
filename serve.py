"""beatcut server: serves the app and one project folder, saves edits, renders.

    python serve.py <project folder> [port]      -> http://127.0.0.1:8231/

/app/...       the tool (explorer, sequencer)
/project/...   the project's files (scenes, frames, song, analysis, order, timeline, renders)
POST /save?name=order|timeline (or *_sandbox for testing)   writes <project>/<name>.json
POST /render/start, /render/frame, /render/finish            renders/render_vN.mp4 (never overwrites)
"""
import json, os, re, subprocess, sys
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tools"))
from common import ffmpeg_exe, load_project  # noqa: E402

SAVE_NAMES = {"order", "timeline", "order_sandbox", "timeline_sandbox"}


def next_version(renders, prefix):
    os.makedirs(renders, exist_ok=True)
    used = [int(m.group(1)) for f in os.listdir(renders) for m in [re.match(rf"{prefix}_v(\d+)", f)] if m]
    return max(used, default=0) + 1


def make_handler(project):
    proj_dir = project["_dir"]
    renders = os.path.join(proj_dir, "renders")

    class Handler(SimpleHTTPRequestHandler):
        def translate_path(self, path):
            path = unquote(path.split("?", 1)[0].split("#", 1)[0])
            if path.startswith("/project/"):
                base, rel = proj_dir, path[len("/project/"):]
            elif path.startswith("/app/"):
                base, rel = os.path.join(HERE, "app"), path[len("/app/"):]
            else:
                base, rel = os.path.join(HERE, "app"), ""
            full = os.path.normpath(os.path.join(base, rel))
            if not full.startswith(os.path.normpath(base)):
                return os.path.join(base, "__denied__")
            return full

        def do_GET(self):
            if self.path in ("/", ""):
                self.send_response(302)
                self.send_header("Location", "/app/sequencer/")
                self.end_headers()
                return
            if self.path.startswith("/project.json"):
                return self.reply({k: v for k, v in project.items() if not k.startswith("_")})
            return super().do_GET()

        def send_head(self):
            # byte ranges, so the browser can seek in the song
            rng = self.headers.get("Range")
            path = self.translate_path(self.path)
            if not rng or not rng.startswith("bytes=") or not os.path.isfile(path):
                return super().send_head()
            size = os.path.getsize(path)
            a, _, b = rng[6:].split(",")[0].partition("-")
            start = int(a) if a else max(0, size - int(b))
            end = min(size - 1, int(b)) if (a and b) else size - 1
            if start >= size:
                self.send_error(416)
                return None
            f = open(path, "rb")
            f.seek(start)
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self._remaining = end - start + 1
            return f

        def copyfile(self, source, outputfile):
            n = getattr(self, "_remaining", None)
            if n is None:
                return super().copyfile(source, outputfile)
            self._remaining = None
            while n > 0:
                chunk = source.read(min(65536, n))
                if not chunk:
                    break
                outputfile.write(chunk)
                n -= len(chunk)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def reply(self, obj, code=200):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            path, _, query = self.path.partition("?")
            q = dict(kv.split("=", 1) for kv in query.split("&") if "=" in kv)
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if path == "/save":
                name = q.get("name", "")
                if name not in SAVE_NAMES:
                    return self.send_error(400)
                data = json.loads(body)
                assert isinstance(data, dict)
                out = os.path.join(proj_dir, name + ".json")
                with open(out + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=1)
                os.replace(out + ".tmp", out)
                return self.reply({"ok": True})
            if path.startswith("/render/"):
                return self.render(path, q, body)
            return self.send_error(404)

        def render(self, path, q, body):
            if path == "/render/start":
                data = json.loads(body or b"{}")
                prefix = "sandbox_render" if data.get("sandbox") else "render"
                d = f"{prefix}_v{next_version(renders, prefix)}"
                os.makedirs(os.path.join(renders, d + "_frames"))
                return self.reply({"dir": d})
            d = q.get("d", "")
            if not re.fullmatch(r"(sandbox_)?render_v\d+", d):
                return self.send_error(400)
            frames = os.path.join(renders, d + "_frames")
            if path == "/render/frame":
                with open(os.path.join(frames, f"{int(q['i']):05d}.jpg"), "wb") as f:
                    f.write(body)
                return self.reply({"ok": True})
            if path == "/render/finish":
                data = json.loads(body)
                out = os.path.join(renders, d + ".mp4")
                if os.path.exists(out):
                    return self.reply({"error": f"{d}.mp4 exists"}, 409)
                with open(os.path.join(renders, d + ".json"), "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=1)
                song = os.path.join(proj_dir, project["song"])
                cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-framerate", str(int(data["fps"])),
                       "-i", os.path.join(frames, "%05d.jpg"), "-i", song,
                       # frames are full-range bt601 JPEGs: keep bt601, convert to standard (tv) range, even size
                       "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2:in_range=full:out_range=tv,format=yuv420p",
                       "-color_range", "tv", "-colorspace", "smpte170m", "-color_primaries", "smpte170m",
                       "-color_trc", "smpte170m", "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                       "-c:a", "aac", "-b:a", "320k", "-shortest", "-movflags", "+faststart", out]
                r = subprocess.run(cmd, capture_output=True, text=True)
                if r.returncode:
                    return self.reply({"error": r.stderr[-2000:]}, 500)
                return self.reply({"ok": True, "file": f"renders/{d}.mp4", "frames": f"renders/{d}_frames/",
                                   "list": f"renders/{d}.json"})
            return self.send_error(404)

        def log_message(self, *a):
            pass

    return Handler


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    project = load_project(sys.argv[1])
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8231
    print(f"{project.get('title', 'project')}: http://127.0.0.1:{port}/")
    ThreadingHTTPServer(("127.0.0.1", port), make_handler(project)).serve_forever()
