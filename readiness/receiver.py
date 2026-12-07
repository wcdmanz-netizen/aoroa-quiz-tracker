#!/usr/bin/env python3
"""Local receiver for the readiness collectors.

The collectors run in a signed-in browser tab (MedMoodle or Aoroa) and POST what they read to this
server on localhost, which writes it under readiness/data/ (git-ignored: it is course content).

    python receiver.py            # listens on http://localhost:8765 until stopped

Only accepts requests from the two university sites, only writes inside data/, and only serves
files that were put in data/out/.
"""
import json, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
OUT = DATA / "out"  # files offered back to the browser (wizard upload): only what is copied here
ORIGINS = {"https://aoroa.otago.ac.nz", "https://medschool.otago.ac.nz", "https://otagotest.brightspace.com"}
# Chrome blocks a university page from calling localhost directly (Local Network Access). Instead the
# collector opens /recv.html in a popup and hands it the data with postMessage; that page (same origin
# as this server) saves it. It accepts messages only from the two university sites.
RECV = """<!doctype html><meta charset=utf-8><title>readiness receiver</title><pre id=log>waiting</pre><script>
const OK=%s, log=s=>document.getElementById('log').textContent+='\\n'+s;
addEventListener('message', async e => {
  if (!OK.includes(e.origin) || !e.data || !e.data.name) return;
  const r = await fetch('/' + e.data.name, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(e.data.payload)});
  log(e.data.name + ' ' + r.status); e.source.postMessage({saved: e.data.name, status: r.status}, e.origin);
});
// Hand a file from data/out/ back to the university page (used to upload the wizard and its data).
addEventListener('message', async e => {
  if (!OK.includes(e.origin) || !e.data || !e.data.get) return;
  const r = await fetch('/out/' + e.data.get, {cache: 'no-store'});
  log('sent ' + e.data.get + ' ' + r.status);
  e.source.postMessage({got: e.data.get, status: r.status, text: r.ok ? await r.text() : ''}, e.origin);
});
if (opener) opener.postMessage({ready: true}, '*');
</script>""" % json.dumps(sorted(ORIGINS))
SELF = "http://localhost:8765"


class H(BaseHTTPRequestHandler):
    def _cors(self):
        o = self.headers.get("Origin", "")
        if o in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        m = re.fullmatch(r"/out/([A-Za-z0-9_.-]{1,120}\.(?:json|html))", self.path)
        if m and (OUT / m.group(1)).is_file():
            body = (OUT / m.group(1)).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path != "/recv.html":
            self.send_response(404); self.end_headers(); return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(RECV.encode())

    def do_POST(self):
        if self.headers.get("Origin", "") not in ORIGINS | {SELF}:
            self.send_response(403); self.end_headers(); return
        name = self.path.strip("/")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}\.json", name):
            self.send_response(400); self.end_headers(); return
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        json.loads(body)  # must be JSON
        DATA.mkdir(exist_ok=True)
        # Moodle → test exports (m2b_*) go straight to out/, where the test tab reads them back.
        ((OUT if name.startswith("m2b_") else DATA) / name).write_bytes(body)
        print(f"saved {name} ({len(body):,} bytes)", flush=True)
        self.send_response(200)
        self._cors()
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"listening on http://localhost:{port}, saving to {DATA}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
