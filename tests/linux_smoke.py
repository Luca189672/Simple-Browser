"""Local GTK smoke test. Run with a graphical session or Xvfb."""
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

profile = tempfile.TemporaryDirectory()
os.environ.update(XDG_DATA_HOME=profile.name+'/data', XDG_CACHE_HOME=profile.name+'/cache')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'linux'))
import simple_browser as b

class Local(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type','text/html')
        self.end_headers()
        self.wfile.write(b'<title>Simple Browser test</title><p>Local test</p>')

def idle(condition, limit=7):
    end = time.monotonic()+limit
    while not condition():
        if time.monotonic()>end:
            raise TimeoutError("WebKit failed to reach the expected state")
        while b.Gtk.events_pending():
            b.Gtk.main_iteration_do(False)
        time.sleep(.005)

server=ThreadingHTTPServer(('127.0.0.1',0),Local)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(server.server_port)+'/'
b.APP=None
b.Browser.show_all=lambda w: None
w=b.Browser()
assert w.get_title()=='Simple Browser' and w.context is None
assert b.target("!gh ein & zwei")=="https://github.com/search?q=ein+%26+zwei"
assert b.target("!w Köln").endswith("K%C3%B6ln")
assert b.target("example.org")=="https://example.org"
assert b.target("hello world").endswith('q=hello+world')
t=w.active
t.open(url)
idle(lambda:t.title=='Simple Browser test' and not t.view.is_loading())
assert t.view.get_context().get_sandbox_enabled()
other=w.add_tab(url,focus=False)
assert not other.view and w.duplicates()==[other]
other.keep=True
assert not w.duplicates()
w.quiet(t)
assert other.muted and not t.muted
w.quiet(None)
assert not other.muted
w.bookmark_all()
assert len(b.read_json('bookmarks.json',{}))==1
w.menu(t).destroy()
w.close_tab(other)
w.reopen()
idle(lambda:w.active.title=='Simple Browser test')
t.keep=True
assert not t.eligible(True)
t.keep=False
w.sleep_now()
idle(lambda:t.view is None)
w.select(t)
idle(lambda:t.view is not None and not t.view.is_loading())
assert t.uri==url
print('PASS: navigation, search shortcuts, context menu, bookmarks, tabs, mute, unload and wake')
server.shutdown()
