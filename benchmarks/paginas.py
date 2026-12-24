"""Servidor local com as páginas de teste (as mesmas das medições anteriores)."""
import http.server, random, struct, threading, zlib


def _png(w, h, seed):
    rnd = random.Random(seed)
    raw = b"".join(b"\x00" + bytes(rnd.getrandbits(8) for _ in range(w * 3)) for _ in range(h))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def pesada(n_imgs=120, n_rows=3000):
    imgs = "".join(f'<img src="/img/{i}.png" width=160 height=120 loading=eager>' for i in range(n_imgs))
    rows = "".join(f"<tr><td>{i}</td><td>Item {i}</td><td>{i*3.14:.2f}</td><td><button>Ver</button></td></tr>"
                   for i in range(n_rows))
    return f"""<!doctype html><html><head><meta charset=utf-8><title>Pesada</title>
<style>.spin{{width:40px;height:40px;background:#c33;animation:s 1s linear infinite;display:inline-block;margin:4px}}
@keyframes s{{to{{transform:rotate(360deg)}}}} td{{border:1px solid #ccc;padding:2px 6px}}</style></head><body>
<h1>Página pesada</h1><div>{'<div class=spin></div>' * 30}</div><div id=imgs>{imgs}</div><table>{rows}</table>
<script>let a=[];for(let i=0;i<300000;i++)a.push({{i,s:String(i*7)}});a.sort((x,y)=>y.s.localeCompare(x.s));
window.__big=a.slice(0,50000);setInterval(()=>{{let t=0;for(let i=0;i<20000;i++)t+=Math.sqrt(i);document.title='Pesada '+(t|0);}},100);
</script></body></html>"""


FUNC = """<!doctype html><html><head><meta charset=utf-8><title>Funcoes</title></head><body>
<button id=b onclick="this.textContent='clicado'">clique</button><input id=i></body></html>"""
FRAME = "<!doctype html><title>frame</title><p id=t>pagina simples</p>"


class H(http.server.BaseHTTPRequestHandler):
    cache = {}
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/pesada": b, t = pesada().encode(), "text/html"
        elif p == "/func": b, t = FUNC.encode(), "text/html"
        elif p == "/frame": b, t = FRAME.encode(), "text/html"
        elif p.startswith("/img/"): b, t = H.cache.setdefault(p, _png(160, 120, p)), "image/png"
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", t); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)


def iniciar():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":  # modo processo separado: imprime a porta e fica servindo
    srv, base = iniciar(); print(base, flush=True); threading.Event().wait()
