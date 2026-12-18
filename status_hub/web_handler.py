import json
from http.server import BaseHTTPRequestHandler


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def respond(self,obj,status=200):
        html=isinstance(obj,bytes)
        raw=obj if html else json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",("text/html" if html else "application/json")+"; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except OSError:
            pass

    def do_GET(self):
        if self.headers.get("Host")!=self.server.host:
            return self.respond({},403)
        if self.path=="/":
            return self.respond(self.server.page)
        if self.path!="/state":
            return self.respond({},404)
        with self.server.app.lock:
            state=self.server.app.snapshot()
        self.respond(state)

    def do_POST(self):
        srv=self.server
        if (self.path!="/action" or self.headers.get("Host")!=srv.host
                or self.headers.get("X-Session")!=srv.key
                or self.headers.get("Origin")!="http://"+srv.host):
            return self.respond({},403)
        try:
            n=int(self.headers.get("Content-Length",0))
            if not 0<n<=32768:
                raise ValueError("요청 크기 오류")
            msg=json.loads(self.rfile.read(n))
            with srv.app.lock:
                srv.app.action(msg)
        except (ValueError,KeyError,TypeError,AttributeError,RecursionError,OSError) as exc:
            return self.respond(dict(error=str(exc)[:140]),400)
        self.respond(dict(ok=True))
