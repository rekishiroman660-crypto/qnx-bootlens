"""Local-only UI. Input is analyzed as text and is never executed."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .core import analyze
ROOT=Path(__file__).resolve().parent.parent
LIMIT=256_000
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,status,body,kind='application/json'):
        if not isinstance(body,bytes): body=json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.end_headers(); self.wfile.write(body)
    def allowed(self):
        host=self.headers.get('Host','')
        expected=f'127.0.0.1:{self.server.server_port}'
        return host==expected and self.headers.get('Origin',f'http://{expected}')==f'http://{expected}' and self.headers.get('Sec-Fetch-Site','same-origin') in ('none','same-origin')
    def do_GET(self):
        if not self.allowed(): return self.send(403,{'error':'Local same-origin requests only'})
        if self.path=='/':
            return self.send(200,(ROOT/'bootlens/ui.html').read_bytes(),'text/html; charset=utf-8')
        if self.path=='/examples':
            return self.send(200,{'broken':(ROOT/'examples/robot-broken.build').read_text(),'fixed':(ROOT/'examples/robot-fixed.build').read_text(),'unsupported':(ROOT/'examples/unsupported.build').read_text(),'contract':json.loads((ROOT/'examples/robot-contract.json').read_text())})
        self.send(404,{'error':'Not found'})
    def do_POST(self):
        if not self.allowed(): return self.send(403,{'error':'Local same-origin requests only'})
        if self.path!='/analyze': return self.send(404,{'error':'Not found'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=LIMIT: return self.send(413,{'error':'Input must be between 1 and 256000 bytes'})
            if self.headers.get('Content-Type','').split(';')[0]!='application/json': return self.send(415,{'error':'JSON required'})
            payload=json.loads(self.rfile.read(size))
            if not isinstance(payload,dict) or not isinstance(payload.get('text'),str): raise ValueError('text must be a string')
            result=analyze(payload['text'],payload.get('contract'))
            self.send(200,result)
        except (ValueError,TypeError) as exc: self.send(400,{'error':str(exc)})

def serve(port=8765):
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    print(f'BootLens local UI: http://127.0.0.1:{server.server_port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
