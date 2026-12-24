"""Session-only, single conversation queue. Never store messages on disk."""
import json
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

URL = re.compile(r"https://(?:chatgpt\.com/(?:g/[\w-]+/)?c/[\w-]+|gemini\.google\.com/(?:u/\d+/)?app/[\w-]+)")
PORT = 49736


class Queue:
    def __init__(self):
        self.lock = threading.RLock()
        self.server = None
        self.reset()

    def reset(self):
        with self.lock:
            self.token = secrets.token_hex(16)
            self.bound = None
            self.items = []
            self.pending = None
            self.seen = self.expiry = 0
            self.status = "Not paired"

    def add(self, target, tasks):
        with self.lock:
            if not target or target != self.bound or time.monotonic()-self.seen > 12:
                raise ValueError("Pair a live conversation first. Open tray > Pair browser.")
            if not tasks or len(self.items)+len(tasks)>10 or any(not t or len(t)>2000 for t in tasks):
                raise ValueError("Use up to 10 messages, each 1 to 2000 characters.")
            self.items.extend(tasks)
            self.status = "Waiting for a complete reply"
            self.expiry = time.monotonic()+3600

    def request(self, data):
        with self.lock:
            if data.get('token') != self.token:
                return {'error':'Pair again from the pet tray.'}
            url = data.get('url','')
            if not URL.fullmatch(url) or not data.get('id'):
                return {'error':'Open a saved ChatGPT or Gemini conversation.'}
            binding = (url, data['id'])
            op = data.get('op')
            now = time.monotonic()
            if op == 'pair' and not self.bound:
                self.bound = binding
                self.status = 'Paired'
            if self.bound != binding:
                return {'error':'Different session. Pair again.'}
            if op == 'stop' or (self.seen and now-self.seen>45) or (self.items and now>self.expiry):
                self.reset()
                return {'error':'Stopped or expired. Review conversation before re-pairing.'}
            self.seen = now
            if op == 'claim' and self.items and not self.pending:
                self.pending = secrets.token_hex(12)
                return {'text':self.items[0], 'ticket':self.pending}
            if op == 'ack' and self.pending and data.get('ticket') == self.pending:
                self.items.pop(0)
                self.pending = None
                self.status = 'Next reply pending' if self.items else 'Queue sent'
            return {'count':len(self.items), 'pending':bool(self.pending)}

    def start(self, port=PORT):
        if self.server:
            return
        queue = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_POST(self):
                try:
                    n = int(self.headers.get('Content-Length','0'))
                    if (self.path!='/pet' or self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}'
                            or self.headers.get('X-Pet')!='3' or not 0<n<=4096):
                        return self.send_error(403)
                    obj = json.loads(self.rfile.read(n))
                    if not isinstance(obj,dict):
                        raise ValueError
                    payload = json.dumps(queue.request(obj)).encode()
                except (TypeError, ValueError):
                    return self.send_error(400)
                self.send_response(200)
                self.send_header('Cache-Control','no-store')
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        class LocalServer(HTTPServer):
            allow_reuse_address = False
            def get_request(self):
                conn, addr = super().get_request()
                conn.settimeout(2)
                return conn, addr
        self.server = LocalServer(('127.0.0.1',port), Handler)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def close(self):
        self.reset()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
