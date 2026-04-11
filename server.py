# server.py  (add to your project root)
import json, glob
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/api/skills':
            skills = []
            for f in glob.glob('skills/*.json'):
                try:
                    d = json.loads(Path(f).read_text())
                    if 'id' in d: skills.append(d)
                except: pass
            body = json.dumps(skills).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()
    def log_message(self, *a): pass

HTTPServer(('localhost', 8765), Handler).serve_forever()