#!/usr/bin/python3
"""Simple Browser – GTK and WebKitGTK desktop client."""
import os
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote_plus, urlsplit, unquote

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gio, Gdk, GdkPixbuf, GLib, Gtk, Pango

# Separate Videoausgabe vermeidet leere bzw. grüne Frames auf Hybrid-GPUs.
os.environ.setdefault("WEBKIT_GST_DISABLE_GL_SINK", "1")
IDLE_SECONDS = 60
VIDEO_SITES = ("youtube.com", "youtube-nocookie.com", "youtu.be", "tiktok.com", "twitch.tv", "vimeo.com")
WINDOWS = set()
PROFILE = Path(GLib.get_user_data_dir()) / "de.lokal.Browser"


def video_site(uri):
    try:
        host = (urlsplit(uri).hostname or "").rstrip(".")
    except ValueError:
        return False
    return any(host == name or host.endswith("." + name) for name in VIDEO_SITES)


def read_json(name, fallback):
    try:
        value = json.loads((PROFILE / name).read_text())
        if isinstance(value, type(fallback)):
            return value
    except (OSError, ValueError):
        pass
    return fallback


def store_json(name, data):
    PROFILE.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = PROFILE / name
    temp = file.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False))
    temp.chmod(0o600)
    temp.replace(file)


def delay():
    value = read_json("preferences.json", {}).get("idle")
    return value if value in (30, 60, 120, 300, 600) else IDLE_SECONDS



WORLD = "BrowserTabState"
W = None   # WebKit erst beim Laden der ersten Webseite importieren.


TYPES = ("pdf html htm xhtml txt log md markdown csv json css js xml yaml yml svg "
         "png jpeg jpg gif bmp webp avif ico wav mp3 mp4 m4a flac ogg oga ogv webm opus").split()
PLAIN = {"txt", "log", "md", "markdown", "csv", "json", "css", "js", "xml", "yaml", "yml"}
APP = None


def local_file(uri):
    if not uri.startswith("file:"):
        return None
    try:
        parts = urlsplit(uri)
        if parts.netloc not in ("", "localhost") or not parts.path.startswith("/"):
            return None
        return Path(unquote(parts.path))
    except (ValueError, OSError):
        return None


QUICK_SEARCH = {
    "!w": "https://de.wikipedia.org/w/index.php?search=",
    "!yt": "https://www.youtube.com/results?search_query=",
    "!gh": "https://github.com/search?q=",
    "!maps": "https://www.google.com/maps/search/?api=1&query=",
    "!img": "https://www.google.com/search?udm=2&q=",
}


def target(value):
    text = value.strip()
    if not text:
        return None
    shortcut, _, terms = text.partition(" ")
    if shortcut.lower() in QUICK_SEARCH and terms.strip():
        return QUICK_SEARCH[shortcut.lower()] + quote_plus(terms.strip())
    if text.lower().startswith("file:"):
        return "file:" + text[5:] if local_file("file:" + text[5:]) else None
    if text.startswith(("/", "~/", "./", "../")):
        return Path(text).expanduser().absolute().as_uri()
    if text == "about:blank":
        return text
    if re.match(r"^https?://", text, re.I):
        return text
    if not re.search(r"\s", text) and "://" not in text:
        try:
            url = urlsplit("https://" + text)
            host = url.hostname or ""
            if url.username is None and (host == "localhost" or "." in host or ":" in host):
                if host.strip(".") and not host.startswith("."):
                    if host in ("localhost", "127.0.0.1", "::1") and url.port:
                        url = url._replace(scheme="http")
                    return url.geturl()
        except ValueError:
            pass
    return "https://www.google.com/search?udm=14&q=" + quote_plus(text)


# Keine Treffer kopieren, keine Inhalte ausblenden. Nur die Darstellung der
# organischen Webtreffer verändern, auf anderen Seiten greift kein Stylesheet.
SEARCH_CSS = """
#rso {
  --browser-ink: #17479b;
  --browser-sub: #4a5260;
  --browser-line: rgba(99,114,139,.20);
  font-family: Inter, system-ui, sans-serif !important;
}
@media (prefers-color-scheme: dark) {
  #rso { --browser-ink: #9dc2ff; --browser-sub: #c1c8d3; }
}
body[style*="background-color: rgb(32, 33, 36)"] #rso,
html[dark] #rso, body[bgcolor="#202124"] #rso {
  --browser-ink: #9dc2ff; --browser-sub: #c1c8d3;
}
#rso > div:has(h3) {
  padding-block: 6px 12px !important;
  margin-bottom: 12px !important;
  border-bottom: 1px solid var(--browser-line) !important;
}
#rso a h3 {
  font: 550 20px/1.35 Inter, system-ui, sans-serif !important;
  letter-spacing: -.45px !important;
  margin-block: 4px !important;
  color: var(--browser-ink) !important;
}
#rso a:visited h3 { color: #9669c2 !important; }
#rso cite { font: 13px/1.5 system-ui, sans-serif !important; }
#rso [data-sncf], #rso .VwiC3b {
  color: var(--browser-sub) !important;
  font: 14px/1.58 Inter, system-ui, sans-serif !important;
}
"""
# Im isolierten JavaScript-Kontext bleiben Eingaben auf der Seite. Das Programm
# liest nur einen Wahrheitswert aus, keine Feldinhalte.
WATCH = """
globalThis.edited = false;
for (const name of ['input', 'change']) {
  addEventListener(name, e => {
    if (e.isTrusted && !e.target.matches?.('input[type=range], input[type=button]'))
      globalThis.edited = true;
  }, true);
}
"""
CAN_SLEEP = """
globalThis.edited === false &&
!Array.from(document.querySelectorAll('audio,video')).some(m => !m.paused && !m.ended) &&
!document.pictureInPictureElement &&
!document.querySelector('input[type=password]:focus, iframe:focus')
"""

# Einheitliche dünne Linien unabhängig vom installierten Symbolthema.
PATHS = {
    "audio": "M3 9h4l5-4v14l-5-4H3z M16 9q3 3 0 6 M19 6q6 6 0 12",
    "muted": "M3 9h4l5-4v14l-5-4H3z M16 9l6 6 M22 9l-6 6",
    "back": 'M20 12H4 M11 5l-7 7 7 7',
    "forward": 'M4 12h16 M13 5l7 7-7 7',
    "reload": 'M20 10a8.1 8.1 0 1 0-.85 6 M20 4v6h-6',
    "plus": 'M5 12h14 M12 5v14',
    "close": 'M6 6l12 12M6 18L18 6',
    "globe": 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M2 12h20 M12 2C6 7 6 17 12 22C18 17 18 7 12 2',
    "sleep": 'M20.8 15A9.2 9.2 0 0 1 9 3.2 9.2 9.2 0 1 0 20.8 15Z',
}
APP_ICON = """<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 512 512">
  <title>Simple Browser</title>
  <defs>
    <linearGradient id="ocean" x1="0.28" y1="0" x2="0.68" y2="1">
      <stop stop-color="#42baff"/>
      <stop offset=".52" stop-color="#1667e3"/>
      <stop offset="1" stop-color="#143a9e"/>
    </linearGradient>
    <linearGradient id="glass" x2="0" y2="1">
      <stop stop-color="white" stop-opacity=".3"/>
      <stop offset="1" stop-color="white" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <circle cx="256" cy="260" r="238" fill="#10347b"/>
  <circle cx="256" cy="252" r="238" fill="url(#ocean)"/>
  <circle cx="256" cy="252" r="233" fill="none" stroke="#fff" stroke-opacity=".22" stroke-width="5"/>
  <g fill="none" stroke="#fff" stroke-width="19" stroke-linecap="round">
    <circle cx="256" cy="252" r="195"/>
    <ellipse cx="256" cy="252" rx="91" ry="195"/>
    <path d="M66 252h380M96 143Q256 204 416 143M96 361Q256 300 416 361"/>
  </g>
  <ellipse cx="256" cy="139" rx="177" ry="109" fill="url(#glass)"/>
</svg>
"""


def svg(text):
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(text.encode())
    loader.close()
    return loader.get_pixbuf()


def symbol(name, size, color="#3f4753"):
    return svg(f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
               f'viewBox="0 0 24 24"><path d="{PATHS[name]}" stroke="{color}" '
               'stroke-width="1.9" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def style(widget, *names):
    for name in names:
        widget.get_style_context().add_class(name)
    return widget


THEME = """
window.browser { background: white; }
.browser .titlebar, .browser .top, .browser .tabbar {
  min-height: 0; padding: 0; margin: 0; border: 0; box-shadow: none;
  background: #e9ecf1; color: #232934; border-radius: 12px 12px 0 0;
}
.browser.maximized .tabbar, .browser.maximized .top, .browser.maximized .titlebar {border-radius: 0;}
.browser button {
  background: transparent; padding: 0; margin: 0; min-height: 0; min-width: 0;
  box-shadow: none; text-shadow: none; border: none; color: #424a56;
  border-radius: 8px; outline: none; transition: background-color 100ms ease;
}
.browser button:hover { background-color: rgba(55,69,93,.09); }
.browser button:active { background-color: rgba(55,69,93,.15); }
.browser button:disabled image { opacity: .38; }
.browser .traffic button { min-height: 14px; min-width: 14px; border-radius: 50%;
  font: bold 9px sans-serif; color: transparent; box-shadow: inset 0 0 0 1px rgba(0,0,0,.09); }
.browser .traffic:hover button { color: rgba(0,0,0,.65); }
.browser .traffic .red { background-color: #ff605c; }
.browser .traffic .yellow { background-color: #ffbd44; }
.browser .traffic .green { background-color: #29c840; }
.browser .traffic button:active { box-shadow: inset 0 0 0 8px rgba(0,0,0,.14); }
.browser .tab { border-radius: 10px 10px 0 0; color: #525c6d; padding: 0; }
.browser .tab:hover { background-color: #dfe4eb; }
.browser .tab.selected { background-color: white; color: #202531; }
.browser .tab.asleep { color: #707c8d; }
.browser .tab label { font: 500 13px "Inter", "Ubuntu Sans", sans-serif; }
.browser .tab button { border-radius: 6px; }
.browser .tools { background-color: white; border-bottom: 1px solid #e4e6eb; padding: 8px 13px 9px 10px; }
.browser entry.address {
  background: #f1f3f6; background-image: none; border: 1px solid transparent;
  box-shadow: none; border-radius: 17px; padding: 0 15px; min-height: 32px;
  color: #202633; caret-color: #235ac6; font: 14px "Inter", "Ubuntu Sans", sans-serif;
}
.browser entry.address:focus { background: #f8faff; border-color: #94b5ef; }
.browser entry.address > text, .browser entry.address text { color: #202633; }
.browser entry.address selection { background-color: #bdd8ff; color: #122443; }
.browser entry.address.placeholder, .browser entry.address placeholder { color: #6a7485; }
.browser viewport, .browser scrolledwindow { background: transparent; border: 0; }
.browser .empty { background: white; }
"""


def button(name, tip, action, size=32, pixels=18):
    b = Gtk.Button(can_focus=False, valign=Gtk.Align.CENTER)
    b.add(Gtk.Image.new_from_pixbuf(symbol(name, pixels)))
    b.set_size_request(size, size)
    b.set_tooltip_text(tip)
    b.get_accessible().set_name(tip)
    b.connect("clicked", lambda *_: action())
    return b


class Tab:
    def __init__(self, browser):
        self.browser = browser
        self.uri = self.title = self.draft = self.nickname = ""
        self.view = self.session = None
        self.since = None
        self.loading = self.checking = False
        self.method = "GET"
        self.muted = self.pinned = self.keep = False
        self.fast_video = False
        self.zoom = 1.0
        self.widget = style(Gtk.EventBox(visible_window=True), "tab")
        self.widget.connect("button-press-event", self.pressed)
        row = Gtk.Box(spacing=8, margin_start=13, margin_end=8)
        self.widget.add(row)
        self.pic = Gtk.Image()
        self.label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, width_chars=1)
        self.label.set_max_width_chars(1)
        self.sound = Gtk.EventBox(visible_window=False)
        self.sound.add(self.pic)
        self.sound.connect("button-press-event", self.sound_click)
        row.pack_start(self.sound, False, False, 0)
        row.pack_start(self.label, True, True, 0)
        row.pack_end(button("close", "Tab schließen", lambda: browser.close_tab(self), 22, 14), False, False, 0)
        self.update()

    def sound_click(self, _, e):
        if e.button == 1 and (self.muted or (self.view and self.view.is_playing_audio())):
            self.browser.mute(self)
            return True
        return False

    def pressed(self, _, e):
        if e.button == 1:
            self.browser.select(self)
        elif e.button == 2:
            self.browser.close_tab(self)
        elif e.button == 3:
            self.browser.menu(self, e)
        return True

    def update(self):
        try:
            file = local_file(self.uri)
            title = self.title or (file.name if file else urlsplit(self.uri).hostname) or "Neuer Tab"
        except ValueError:
            title = "Seite"
        title = self.nickname or title
        asleep = self.view is None and bool(self.uri)
        self.label.set_text(("◆ " if self.pinned else "") + title)
        self.widget.set_tooltip_text(title + (" · Entladen" if asleep else ""))
        ctx = self.widget.get_style_context()
        (ctx.add_class if asleep else ctx.remove_class)("asleep")
        playing = self.view and self.view.is_playing_audio()
        self.sound.set_tooltip_text("Ton einschalten" if self.muted else "Stummschalten" if playing else None)
        self.pic.set_from_pixbuf(self.browser.silent if self.muted else self.browser.audio if playing
                                else self.browser.moon if asleep else self.browser.globe)
        if self is self.browser.active:
            suffix = "Simple Browser · Privat" if self.browser.private else "Simple Browser"
            self.browser.set_title(title + " – " + suffix if self.uri else suffix)
            self.browser.update_tools()

    def graphics(self, uri):
        if not self.view or self.fast_video:
            return
        if os.getenv("BROWSER_GPU") == "1" or (video_site(uri) and os.getenv("BROWSER_GPU") != "0"):
            self.fast_video = True
            self.view.get_settings().set_hardware_acceleration_policy(W.HardwareAccelerationPolicy.ALWAYS)

    def create(self, related=None, uri=""):
        b = self.browser
        b.start_engine()
        if related:
            v = W.WebView.new_with_related_view(related)
        else:
            v = W.WebView(web_context=b.context, user_content_manager=b.manager)
        self.view = v
        self.fast_video = False
        settings = v.get_settings()
        settings.set_enable_page_cache(False)
        settings.set_enable_fullscreen(True)
        self.graphics(uri or self.uri)
        if not self.fast_video:
            settings.set_hardware_acceleration_policy(W.HardwareAccelerationPolicy.NEVER)
        v.set_is_muted(self.muted)
        v.set_zoom_level(self.zoom)
        v.connect("notify::is-playing-audio", lambda *_: self.update() if self.view is v else None)
        v.connect("button-press-event", self.mouse)
        v.connect("notify::title", self.on_title)
        v.connect("notify::uri", self.on_uri)
        v.connect("notify::is-loading", self.on_loading)
        v.connect("load-changed", self.on_load)
        v.connect("decide-policy", self.policy)
        v.connect("create", self.popup)
        v.connect("close", lambda *_: b.close_tab(self))
        v.connect("web-process-terminated", self.crash)
        v.connect("enter-fullscreen", lambda *_: b.full(True))
        v.connect("leave-fullscreen", lambda *_: b.full(False))
        b.stack.add(v)
        v.show()
        if self is b.active:
            b.stack.set_visible_child(v)
        return v

    def mouse(self, _, event):
        if event.button in (8, 9):
            self.browser.navigate(-1 if event.button == 8 else 1)
            return True
        return False

    def on_title(self, v, _):
        if v is self.view:
            self.title = v.get_title() or ""
            self.update()

    def on_uri(self, v, _):
        if v is self.view and v.get_uri():
            self.uri = v.get_uri()
            self.browser.show_uri(self)
            self.update()

    def on_loading(self, v, _):
        if v is self.view:
            self.loading = v.is_loading()
            self.update()

    def on_load(self, v, event):
        if v is self.view and event in (W.LoadEvent.COMMITTED, W.LoadEvent.FINISHED):
            if v.get_uri() and v.get_uri() != self.uri:
                self.on_uri(v, None)
            if (v.get_title() or "") != self.title:
                self.on_title(v, None)
            if event == W.LoadEvent.FINISHED and self.uri.startswith(("http://", "https://")):
                history = self.browser.history
                history.pop(self.uri, None)
                history[self.uri] = self.title
                if len(history) > 200:
                    del history[next(iter(history))]

    def policy(self, v, decision, kind):
        if kind == W.PolicyDecisionType.RESPONSE:
            if decision.is_main_frame_main_resource() and not decision.is_mime_type_supported():
                decision.download()
                return True
            return False
        if kind not in (W.PolicyDecisionType.NAVIGATION_ACTION, W.PolicyDecisionType.NEW_WINDOW_ACTION):
            return False
        action = decision.get_navigation_action()
        req = action.get_request()
        uri = req.get_uri() or ""
        if action.get_navigation_type() == W.NavigationType.LINK_CLICKED and (
                action.get_mouse_button() == 2 or action.get_modifiers() & Gdk.ModifierType.CONTROL_MASK):
            if uri.startswith(("http://", "https://")):
                decision.ignore()
                self.browser.add_tab(uri, focus=False)
                return True
        if kind == W.PolicyDecisionType.NAVIGATION_ACTION and video_site(uri):
            self.graphics(uri)
        if req.get_http_method() == "POST":
            self.method = "POST"
        return False

    def popup(self, v, action):
        if not action.is_user_gesture():
            return None
        tab = self.browser.add_tab()
        return tab.create(v, action.get_request().get_uri() or "")

    def crash(self, v, reason):
        if self.view is v:
            self.loading = False
            self.title = "Seite beendet · Neu laden"
            self.update()

    def open(self, uri):
        self.draft = ""
        self.method = "GET"
        if not self.view:
            self.create(uri=uri)
        self.graphics(uri)
        file = local_file(uri)
        if file:
            try:
                if not file.is_file():
                    raise OSError("Die Datei ist nicht verfügbar.")
                ext = file.suffix.lower().lstrip(".")
                if ext in PLAIN:
                    if file.stat().st_size > 16 * 1024 * 1024:
                        raise OSError("Textdateien bis 16 MiB werden unterstützt.")
                    self.view.load_bytes(GLib.Bytes.new(file.read_bytes()), "text/plain", "utf-8", uri)
                elif ext in TYPES:
                    self.view.load_uri(uri)
                else:
                    raise OSError("Dieses Dateiformat wird nicht unterstützt.")
            except (OSError, ValueError) as err:
                self.view.load_plain_text(str(err))
        else:
            self.view.load_uri(uri)
        if self is self.browser.active:
            self.view.grab_focus()

    def discard(self):
        v, self.view = self.view, None
        if v:
            v.destroy()

    def eligible(self, manual=False):
        v = self.view
        return (v and not self.keep and self is not self.browser.active and self.since is not None
                and (manual or time.monotonic() - self.since >= min(
                    self.browser.idle, 20 if video_site(self.uri) else self.browser.idle))
                and self.uri.startswith(("http://", "https://"))
                and self.method == "GET" and not v.is_loading() and not v.is_playing_audio()
                and all(getattr(v, "get_" + name + "_capture_state")() == W.MediaCaptureState.NONE
                        for name in ("camera", "microphone", "display")))

    def check_sleep(self, manual=False):
        if not self.checking and self.eligible(manual):
            self.checking = True
            self.view.evaluate_javascript(CAN_SLEEP, -1, WORLD, None, None, self.checked,
                                          (self.uri, manual, self.since))

    def checked(self, v, result, state):
        uri, manual, since = state
        self.checking = False
        try:
            safe = v.evaluate_javascript_finish(result).to_boolean()
        except GLib.Error:
            return
        if safe and v is self.view and uri == self.uri and since == self.since and self.eligible(manual):
            self.session = v.get_session_state()
            self.zoom = v.get_zoom_level()
            self.discard()
            self.update()

    def wake(self):
        v = self.create()
        if self.session:
            v.restore_session_state(self.session)
            self.session = None
            item = v.get_back_forward_list().get_current_item()
            if item:
                v.go_to_back_forward_list_item(item)
                return
        self.open(self.uri)


class Browser(Gtk.Window):
    def __init__(self, urls=(), private=False):
        super().__init__(title="Simple Browser")
        if APP:
            self.set_application(APP)
        self.private = private
        self.idle = delay()
        self.history = {}
        self.downloads = []
        WINDOWS.add(self)
        self.set_default_size(1120, 740)
        self.set_size_request(430, 250)
        self.set_icon(svg(APP_ICON))
        self.connect("destroy", self.shutdown)
        self.connect("key-press-event", self.key)
        self.tabs = []
        self.active = self.context = None
        self.closed = []
        self.fullscreened = False
        self.audio = symbol("audio", 16, "#235ac6")
        self.silent = symbol("muted", 16, "#a24040")
        self.globe = symbol("globe", 16, "#63738a")
        self.moon = symbol("sleep", 16, "#707e95")
        css = Gtk.CssProvider()
        css.load_from_data(THEME.encode())
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        style(self, "browser")
        self.top = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "top")
        self.set_titlebar(self.top)
        line = Gtk.Box(spacing=0, height_request=43)
        tabbar = style(Gtk.EventBox(), "tabbar")
        tabbar.add(line)
        self.top.add(tabbar)
        if private:
            controls_color = Gtk.CssProvider()
            controls_color.load_from_data(b".browser .tabbar { background: #e6e1f6; }")
            tabbar.get_style_context().add_provider(controls_color, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        controls = style(Gtk.Box(spacing=8, valign=Gtk.Align.CENTER, margin_start=16, margin_end=17), "traffic")
        line.pack_start(controls, False, False, 0)
        for color, mark, tip, action in (
                ("red", "×", "Schließen", self.close),
                ("yellow", "−", "Minimieren", self.iconify),
                ("green", "+", "Maximieren oder wiederherstellen", self.maximize_toggle)):
            btn = style(Gtk.Button(label=mark, can_focus=False), color)
            btn.set_tooltip_text(tip)
            btn.get_accessible().set_name(tip)
            btn.connect("clicked", lambda _, fn=action: fn())
            controls.add(btn)

        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
        self.scroll.set_overlay_scrolling(False)
        self.scroll.connect("scroll-event", self.wheel)
        self.scroll.get_hadjustment().connect("changed", lambda *_: self.reveal())
        self.scroll.set_propagate_natural_width(True)
        self.scroll.set_max_content_width(240)
        self.line = line
        self.controls = controls
        line.connect("size-allocate", lambda *_: GLib.idle_add(self.layout_tabs))
        line.pack_start(self.scroll, False, False, 0)
        self.strip = Gtk.Box(spacing=2, margin_top=6, margin_end=6)
        self.scroll.add(self.strip)
        self.plus = button("plus", "Neuer Tab (Strg+T)", self.add_tab, 29, 18)
        self.plus.set_margin_start(3)
        self.plus.set_margin_bottom(5)
        line.pack_start(self.plus, False, False, 0)
        self.plus.set_margin_top(5)
        tabbar.connect("button-press-event", self.drag)
        self.plus.connect("button-press-event", self.plus_click)

        self.tools = style(Gtk.Box(spacing=2), "tools")
        self.top.add(self.tools)
        self.back = button("back", "Zurück (Alt+Links)", lambda: self.navigate(-1))
        self.forward = button("forward", "Vorwärts (Alt+Rechts)", lambda: self.navigate(1))
        self.reload = button("reload", "Neu laden (Strg+R)", self.refresh)
        for b in (self.back, self.forward, self.reload):
            self.tools.add(b)
        self.address = style(Gtk.Entry(placeholder_text="Mit Google suchen oder Adresse eingeben",
                                       width_chars=8, hexpand=True, margin_start=6), "address")
        self.address.get_accessible().set_name("Adresse oder Google-Suche")
        self.address.connect("activate", self.submit)
        self.address.connect("changed", self.typed)
        self.address.connect("focus-out-event", self.blur)
        self.writing = False
        self.prepare_id = 0
        self.tools.add(self.address)
        self.stack = Gtk.Stack(homogeneous=False)
        self.blank = style(Gtk.Box(), "empty")
        self.stack.add(self.blank)
        self.add(self.stack)
        self.show_all()
        for url in urls or [None]:
            self.add_tab(url, focus=not self.tabs)
        self.timer = GLib.timeout_add_seconds(max(1, min(5, self.idle)), self.sweep)

    def start_engine(self):
        global W
        if self.context:
            return
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2 as W
        other = next((w for w in WINDOWS if w is not self and not self.private
                      and not w.private and w.context), None)
        if other:
            self.context, self.manager = other.context, other.manager
            return
        if self.private:
            storage = W.WebsiteDataManager.new_ephemeral()
        else:
            cache = Path(GLib.get_user_cache_dir()) / "de.lokal.Browser"
            for path in (PROFILE, cache):
                path.mkdir(mode=0o700, parents=True, exist_ok=True)
            storage = W.WebsiteDataManager(base_data_directory=str(PROFILE), base_cache_directory=str(cache))
        # Weiche Schwellen pro Webprozess, niemals einen Tab zwangsweise beenden.
        pressure = W.MemoryPressureSettings.new()
        pressure.set_memory_limit(768)
        pressure.set_conservative_threshold(0.25)
        pressure.set_strict_threshold(0.5)
        pressure.set_kill_threshold(0)
        pressure.set_poll_interval(5)
        c = self.context = W.WebContext(website_data_manager=storage, memory_pressure_settings=pressure)
        c.set_sandbox_enabled(True)
        # Ressourcen wiederverwenden, aber keine kompletten Seiten im RAM halten.
        c.set_cache_model(W.CacheModel.DOCUMENT_BROWSER)
        if not self.private:
            c.get_cookie_manager().set_persistent_storage(str(PROFILE / "cookies.sqlite"),
                                                         W.CookiePersistentStorage.SQLITE)
        c.connect("download-started", Browser.download)
        self.manager = W.UserContentManager()
        self.manager.add_style_sheet(W.UserStyleSheet.new(
            SEARCH_CSS, W.UserContentInjectedFrames.TOP_FRAME, W.UserStyleLevel.USER,
            ["https://www.google.com/search*", "https://www.google.de/search*"], None))
        self.manager.add_script(W.UserScript.new_for_world(
            WATCH, W.UserContentInjectedFrames.TOP_FRAME, W.UserScriptInjectionTime.START,
            WORLD, None, None))

    @staticmethod
    def download(context, dl):
        view = dl.get_web_view()
        self = view.get_toplevel() if view else None
        if self not in WINDOWS:
            self = next((w for w in WINDOWS if w.context == context), None)
        if not self:
            dl.cancel()
            return
        def choose(d, name):
            dialog = Gtk.FileChooserDialog(title="Datei speichern", transient_for=self,
                                           action=Gtk.FileChooserAction.SAVE)
            dialog.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Speichern", Gtk.ResponseType.ACCEPT)
            dialog.set_do_overwrite_confirmation(True)
            dialog.set_current_name(os.path.basename(name) or "Download")
            if dialog.run() == Gtk.ResponseType.ACCEPT:
                d.set_allow_overwrite(True)
                item = dict(name=os.path.basename(dialog.get_filename()), uri=dialog.get_uri(),
                            active=d, status="Lädt …")
                self.downloads.append(item)
                def failed(_, error):
                    item.update(status="Abgebrochen oder fehlgeschlagen", active=None)
                def finished(_):
                    if item["active"]:
                        item.update(status="Fertig", active=None)
                d.connect("failed", failed)
                d.connect("finished", finished)
                d.set_destination(item["uri"])
            else:
                d.cancel()
            dialog.destroy()
            return True
        dl.connect("decide-destination", choose)

    def layout_tabs(self, *_):
        width = max(120, self.line.get_allocated_width() - self.controls.get_allocated_width() - 78)
        if self.scroll.get_max_content_width() != width:
            self.scroll.set_max_content_width(width)
            self.scroll.queue_resize()
        tw = max(124, min(226, (width - 6) // max(1, len(self.tabs)) - 2))
        for tab in self.tabs:
            if tab.widget.get_size_request().width != tw:
                tab.widget.set_size_request(tw, -1)

    def reveal(self):
        if not self.active:
            return False
        a = self.scroll.get_hadjustment()
        rect = self.active.widget.get_allocation()
        end = rect.x + rect.width + (6 if self.active is self.tabs[-1] else 0)
        a.clamp_page(rect.x, end)
        return False

    def wheel(self, _, e):
        a = self.scroll.get_hadjustment()
        if e.direction == Gdk.ScrollDirection.SMOOTH:
            _, dx, dy = e.get_scroll_deltas()
            delta = dx if abs(dx) > abs(dy) else dy
        else:
            delta = 1 if e.direction in (Gdk.ScrollDirection.DOWN, Gdk.ScrollDirection.RIGHT) else -1
        a.set_value(a.get_value() + delta * 72)
        return True

    def add_tab(self, uri=None, focus=True, index=None, snapshot=None):
        t = Tab(self)
        if snapshot:
            t.uri, t.title, t.session, t.zoom, t.muted = snapshot
        elif uri and not focus:
            t.uri, uri = uri, None  # Hintergrundlinks erst beim Auswählen laden.
        self.tabs.append(t)
        self.strip.pack_start(t.widget, False, False, 0)
        if index is not None:
            self.move(t, index)
        t.update()
        t.widget.show_all()
        self.layout_tabs()
        if focus:
            self.select(t)
        else:
            t.since = time.monotonic()
        if uri:
            t.open(uri)
        return t

    def select(self, tab):
        if self.active and self.active is not tab:
            self.active.widget.get_style_context().remove_class("selected")
            self.active.since = time.monotonic()
        self.active = tab
        tab.since = None
        style(tab.widget, "selected")
        if not tab.view and tab.uri:
            tab.wake()
        self.stack.set_visible_child(tab.view or self.blank)
        self.write_address(tab.draft or tab.uri)
        tab.update()
        if tab.view and not tab.draft:
            tab.view.grab_focus()
        else:
            self.address.grab_focus()
        GLib.idle_add(self.reveal)

    def close_tab(self, tab):
        if tab not in self.tabs:
            return
        if len(self.tabs) == 1:
            self.close()
            return
        i = self.tabs.index(tab)
        self.tabs.remove(tab)
        if tab.uri.startswith(("http://", "https://", "file://")):
            self.closed = self.closed[-14:] + [(i, self.snapshot(tab))]
        if tab is self.active:
            self.active = None
            self.select(self.tabs[min(i, len(self.tabs)-1)])
        tab.discard()
        tab.widget.destroy()
        self.layout_tabs()

    def snapshot(self, tab):
        state = tab.session
        if tab.view and tab.method == "GET" and not local_file(tab.uri):
            state = tab.view.get_session_state()
            if state.serialize().get_size() > 512 * 1024:
                state = None
        zoom = tab.view.get_zoom_level() if tab.view else tab.zoom
        return tab.uri, tab.title, state, zoom, tab.muted

    def reopen(self):
        if self.closed:
            index, state = self.closed.pop()
            return self.add_tab(index=index, snapshot=state)

    def duplicate(self, tab):
        return self.add_tab(index=self.tabs.index(tab)+1, snapshot=self.snapshot(tab))

    def move(self, tab, index):
        self.tabs.remove(tab)
        n = sum(t.pinned for t in self.tabs)
        index = max(0 if tab.pinned else n, min(index, n if tab.pinned else len(self.tabs)))
        self.tabs.insert(index, tab)
        self.strip.reorder_child(tab.widget, index)
        GLib.idle_add(self.reveal)

    def pin(self, tab):
        tab.pinned = not tab.pinned
        self.move(tab, 0)
        tab.update()

    def mute(self, tab):
        tab.muted = not tab.muted
        if tab.view:
            tab.view.set_is_muted(tab.muted)
        tab.update()

    def confirm(self, title, text, action):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True, destroy_with_parent=True,
                                message_type=Gtk.MessageType.QUESTION, text=title)
        dlg.format_secondary_text(text)
        dlg.add_button("Abbrechen", Gtk.ResponseType.CANCEL)
        dlg.add_button(action, Gtk.ResponseType.OK)
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        return ok

    def close_group(self, tab, right):
        items = self.tabs[self.tabs.index(tab)+1:] if right else self.tabs[:]
        items = [t for t in items if t != tab and not t.pinned]
        if items and self.confirm(f"{len(items)} Tab(s) schließen?",
                                  "Nicht gespeicherte Eingaben können dabei verloren gehen.", "Schließen"):
            self.select(tab)
            for t in reversed(items):
                self.close_tab(t)

    def plus_click(self, _, e):
        if e.button == 3:
            self.menu(self.active, e)
            return True
        return False

    def menu(self, t, event=None):
        root = Gtk.Menu()
        def add(text, fn=None, enabled=True, parent=root):
            item = Gtk.MenuItem(label=text) if text else Gtk.SeparatorMenuItem()
            if fn:
                item.connect("activate", lambda *_: fn())
            item.set_sensitive(bool(enabled))
            parent.append(item)
            return item

        i = self.tabs.index(t)
        add("Neuer Tab rechts", lambda: self.add_tab(index=i+1))
        add("Tab duplizieren", lambda: self.duplicate(t))
        add("Letzten Tab wieder öffnen", self.reopen, self.closed)
        add("")
        add("Neu laden", lambda: t.view.reload() if t.view else self.select(t), t.uri)
        add("Adresse kopieren", lambda: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(t.uri, -1), t.uri)
        add("Lesezeichen bearbeiten" if t.uri in read_json("bookmarks.json", {}) else "Lesezeichen setzen",
            lambda: self.bookmark(t), t.uri.startswith(("http://", "https://")))
        add("Ton einschalten" if t.muted else "Stummschalten", lambda: self.mute(t))
        add("Tab lösen" if t.pinned else "Tab anheften", lambda: self.pin(t))
        move = Gtk.Menu()
        add("Tab verschieben").set_submenu(move)
        add("Nach links", lambda: self.move(t, i-1), i > 0 and self.tabs[i-1].pinned == t.pinned, move)
        add("Nach rechts", lambda: self.move(t, i+1),
            i+1 < len(self.tabs) and self.tabs[i+1].pinned == t.pinned, move)
        add("Tab wieder automatisch entladen" if t.keep else "Tab wach halten",
            lambda: setattr(t, "keep", not t.keep))
        add("Inaktive Tabs entladen", self.sleep_now, len(self.tabs)>1)
        extras = Gtk.Menu()
        add("Werkzeuge").set_submenu(extras)
        add("Link als Markdown kopieren", lambda: self.copy_link(t), t.uri, extras)
        add("Alle Webadressen kopieren", self.copy_tabs, any(self.web_tabs()), extras)
        add("Alle Tabs als Lesezeichen speichern", self.bookmark_all,
            not self.private and any(self.web_tabs()), extras)
        add("Doppelte Tabs schließen …", self.deduplicate, len(self.tabs)>1, extras)
        add("Andere Tabs stummschalten", lambda: self.quiet(t), len(self.tabs)>1, extras)
        add("Alle Tabs hörbar machen", lambda: self.quiet(None), any(x.muted for x in self.tabs), extras)
        add("Tab umbenennen …", lambda: self.rename_tab(t), parent=extras)
        add("Tastenkürzel    F1", self.shortcuts, parent=extras)
        add("")
        tools = Gtk.Menu()
        add("Simple Browser").set_submenu(tools)
        for label, fn in [
                ("Dateien öffnen …    Strg+O", self.open_files),
                ("Neues Fenster    Strg+N", lambda: Browser(private=self.private)),
                ("Privates Fenster    Strg+Umschalt+N", lambda: Browser(private=True)),
                ("Tabs durchsuchen    Strg+Umschalt+A", lambda: self.library("Tabs")),
                ("Lesezeichen    Strg+Umschalt+O", lambda: self.library("Lesezeichen")),
                ("Sitzungsverlauf    Strg+H", lambda: self.library("Verlauf")),
                ("Downloads    Strg+J", self.download_list),
                ("Auf Seite suchen    Strg+F", self.find),
                ("Drucken / PDF    Strg+P", self.print_page),
                ("Einstellungen    Strg+,", self.settings),
                ("Browserdaten löschen …", self.clear_data)]:
            add(label, fn, parent=tools)
        add("")
        add("Andere Tabs schließen …", lambda: self.close_group(t, False),
            any(x != t and not x.pinned for x in self.tabs))
        add("Tabs rechts schließen …", lambda: self.close_group(t, True),
            any(not x.pinned for x in self.tabs[i+1:]))
        add("Tab schließen", lambda: self.close_tab(t))
        root.show_all()
        if event is not None:
            self.popup_menu_widget = root
            root.popup_at_pointer(event)
        return root

    def web_tabs(self):
        return [t for t in self.tabs if t.uri.startswith(("http://", "https://"))]

    def copy_link(self, t):
        title = (t.nickname or t.title or t.uri).replace("[", "\\[").replace("]", "\\]")
        link = t.uri.replace(">", "%3E").replace("<", "%3C")
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(f"[{title}](<{link}>)", -1)

    def copy_tabs(self):
        urls = dict.fromkeys(t.uri for t in self.web_tabs())
        if urls:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text("\n".join(urls), -1)

    def bookmark_all(self):
        if self.private:
            return
        items = read_json("bookmarks.json", {})
        for t in self.web_tabs():
            items.setdefault(t.uri, t.nickname or t.title or t.uri)
        store_json("bookmarks.json", items)

    def duplicates(self):
        seen = set()
        duplicates = []
        for t in sorted(self.web_tabs(), key=lambda x: (not x.pinned, x is not self.active)):
            if t.uri in seen and not (t.pinned or t.keep or t is self.active):
                duplicates.append(t)
            seen.add(t.uri)
        return duplicates

    def deduplicate(self):
        items = self.duplicates()
        if items and self.confirm(f"{len(items)} doppelte Tab(s) schließen?",
                                  "Gleiche URLs können unterschiedliche Eingaben enthalten.",
                                  "Schließen"):
            for t in items:
                self.close_tab(t)

    def quiet(self, except_tab):
        for t in self.tabs:
            if t is not except_tab and t.muted != (except_tab is not None):
                self.mute(t)

    def rename_tab(self, t):
        dlg, box = self.dialog("Tab umbenennen")
        field = Gtk.Entry(text=t.nickname, placeholder_text=t.title or "Automatischer Titel",
                          activates_default=True, max_length=80)
        box.add(field)
        dlg.add_button("Übernehmen", Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            t.nickname = field.get_text().strip()
            t.update()
        dlg.destroy()

    def shortcuts(self):
        dialog, box = self.dialog("Simple Browser · Tastenkürzel")
        for heading, lines in [
                ("Suchen", "!w Wikipedia   ·   !yt YouTube   ·   !gh GitHub\n!maps Karten   ·   !img Bilder   ·   z. B. !w Berlin"),
                ("Tabs", "Strg+T   Neu       Strg+W   Schließen\nStrg+Umschalt+T   Wiederherstellen\nStrg+Umschalt+A   Durchsuchen\nStrg+Umschalt+Bild ↑ / ↓   Verschieben"),
                ("Werkzeuge", "Strg+Umschalt+C   Link als Markdown\nStrg+Umschalt+D   Alle als Lesezeichen\nStrg+M   Stumm       Strg+F   Seitensuche\nStrg+H   Verlauf       Strg+J   Downloads\nStrg+O   Dateien       Strg+P   Drucken\nStrg+Umschalt+N   Privates Fenster\nStrg+,   Einstellungen       F11   Vollbild")]:
            label = Gtk.Label(xalign=0)
            label.set_markup("<b>" + heading + "</b>")
            box.add(label)
            box.add(Gtk.Label(label=lines, xalign=0, selectable=True))
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def open_files(self):
        picker = Gtk.FileChooserDialog(title="Dateien öffnen", transient_for=self,
                                       action=Gtk.FileChooserAction.OPEN, select_multiple=True)
        picker.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Öffnen", Gtk.ResponseType.ACCEPT)
        formats = Gtk.FileFilter()
        formats.set_name("Webseiten, PDFs, Texte, Bilder, Audio und Videos")
        for ext in TYPES:
            formats.add_pattern("*." + ext)
            formats.add_pattern("*." + ext.upper())
        picker.add_filter(formats)
        uris = picker.get_uris() if picker.run() == Gtk.ResponseType.ACCEPT else []
        picker.destroy()
        self.receive(uris)

    def receive(self, uris):
        for i, uri in enumerate(uris):
            if not i and not self.active.view and not self.active.uri and not self.active.draft:
                self.active.open(uri)
            else:
                self.add_tab(uri, focus=i == 0)
        self.present()

    def print_page(self):
        if self.active.view:
            W.PrintOperation.new(self.active.view).run_dialog(self)

    def sleep_now(self):
        for tab in self.tabs:
            tab.check_sleep(True)

    def dialog(self, title, width=440):
        dlg = Gtk.Dialog(title=title, transient_for=self, modal=True, destroy_with_parent=True)
        dlg.set_default_size(width, -1)
        box = dlg.get_content_area()
        box.set_border_width(16)
        box.set_spacing(12)
        dlg.add_button("Schließen", Gtk.ResponseType.CLOSE)
        return dlg, box

    def settings(self):
        dlg, box = self.dialog("Einstellungen")
        box.add(Gtk.Label(label="Inaktive Tabs automatisch entladen nach", xalign=0))
        choices = Gtk.ComboBoxText()
        for seconds, label in [(30,"30 Sekunden"), (60,"1 Minute"), (120,"2 Minuten"),
                               (300,"5 Minuten"), (600,"10 Minuten")]:
            choices.append(str(seconds), label)
        choices.set_active_id(str(self.idle))
        box.add(choices)
        box.add(Gtk.Label(label="Pausierte Videoseiten werden nach 20 Sekunden entladen. "
                          "Erkannte Eingaben und laufende Medien bleiben geschützt.",
                          wrap=True, max_width_chars=48, xalign=0))
        box.add(Gtk.Label(label="Simple Browser 0.5   ·   WebKitGTK", xalign=0))
        dlg.add_button("Speichern", Gtk.ResponseType.OK)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK and choices.get_active_id():
            value = int(choices.get_active_id())
            store_json("preferences.json", {"idle": value})
            for w in WINDOWS:
                w.idle = value
        dlg.destroy()

    def find(self):
        v = self.active.view
        if not v:
            return
        ctl = v.get_find_controller()
        popup = Gtk.Popover.new(self.address)
        popup.set_position(Gtk.PositionType.BOTTOM)
        row = Gtk.Box(spacing=6, margin=8)
        entry = Gtk.SearchEntry(placeholder_text="Auf dieser Seite suchen", width_chars=26)
        count = Gtk.Label(width_chars=4)
        row.add(entry)
        row.add(count)
        row.add(button("back", "Vorheriger Treffer", ctl.search_previous))
        row.add(button("forward", "Nächster Treffer", ctl.search_next))
        row.add(button("close", "Schließen", popup.popdown))
        def search(e):
            ctl.search_finish()
            count.set_text("")
            if e.get_text():
                ctl.search(e.get_text(), W.FindOptions.CASE_INSENSITIVE | W.FindOptions.WRAP_AROUND, 999)
        ids = [ctl.connect("found-text", lambda _, n: count.set_text(str(n) if n < 1000 else "999+")),
               ctl.connect("failed-to-find-text", lambda *_: count.set_text("0"))]
        def close(*_):
            for signal in ids:
                ctl.disconnect(signal)
            ctl.search_finish()
            popup.destroy()
        entry.connect("search-changed", search)
        entry.connect("activate", lambda *_: ctl.search_next())
        entry.connect("stop-search", lambda *_: popup.popdown())
        popup.add(row)
        popup.connect("closed", close)
        popup.show_all()
        popup.popup()
        entry.grab_focus()
        return popup

    def bookmark(self, t):
        if not t.uri.startswith(("http://", "https://")):
            return
        uri = t.uri
        items = read_json("bookmarks.json", {})
        dlg, box = self.dialog("Lesezeichen")
        field = Gtk.Entry(text=items.get(uri, t.title or uri), activates_default=True)
        box.add(field)
        box.add(Gtk.Label(label=uri, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=52))
        if uri in items:
            dlg.add_button("Entfernen", 2)
        dlg.add_button("Speichern", Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        dlg.show_all()
        response = dlg.run()
        if response == Gtk.ResponseType.OK or response == 2:
            if response == 2:
                items.pop(uri, None)
            else:
                items[uri] = field.get_text().strip() or uri
            store_json("bookmarks.json", items)
        dlg.destroy()

    def library(self, kind):
        dlg, box = self.dialog(kind, 560)
        query = Gtk.SearchEntry(placeholder_text="Titel oder Adresse filtern")
        box.add(query)
        scroll = Gtk.ScrolledWindow(min_content_height=310)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box.add(scroll)
        listing = Gtk.ListBox()
        listing.set_placeholder(Gtk.Label(label="Keine Einträge"))
        scroll.add(listing)
        if kind == "Tabs":
            entries = [(t.uri, t.nickname or t.title or t.uri or "Neuer Tab", t) for t in self.tabs]
        else:
            data = self.history if kind == "Verlauf" else read_json("bookmarks.json", {})
            entries = [(uri, title, None) for uri, title in reversed(list(data.items()))]
        for uri, title, tab in entries:
            row = Gtk.ListBoxRow()
            row.target = (uri, tab)
            row.key = (title+" "+uri).casefold()
            lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=8, spacing=3)
            for string in (title or uri, uri):
                lines.add(Gtk.Label(label=string, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                    max_width_chars=54))
            row.add(lines)
            listing.add(row)
        listing.set_filter_func(lambda row: query.get_text().casefold() in row.key)
        query.connect("search-changed", lambda *_: listing.invalidate_filter())
        def choose(_, row):
            if row:
                dlg.chosen = row.target
                dlg.response(Gtk.ResponseType.OK)
        listing.connect("row-activated", choose)
        query.connect("activate", lambda *_: choose(None, next((r for r in listing.get_children()
                                                            if r.get_child_visible()), None)))
        dlg.show_all()
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        if ok:
            uri, tab = dlg.chosen
            if tab in self.tabs:
                self.select(tab)
            elif uri.startswith(("http://", "https://")):
                self.add_tab(uri)

    def download_list(self):
        dlg, box = self.dialog("Downloads", 490)
        if not self.downloads:
            box.add(Gtk.Label(label="Noch keine Downloads in diesem Fenster"))
        scroller = Gtk.ScrolledWindow(min_content_height=220)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scroller.add(rows)
        box.add(scroller)
        labels = []
        for d in reversed(self.downloads):
            row = Gtk.Box(spacing=8)
            row.pack_start(Gtk.Label(label=d["name"], ellipsize=Pango.EllipsizeMode.MIDDLE,
                                     xalign=0, max_width_chars=24), True, True, 0)
            label = Gtk.Label()
            btn = Gtk.Button()
            def clicked(_, data=d):
                if data["active"]:
                    data["active"].cancel()
                else:
                    folder = Gio.File.new_for_uri(data["uri"]).get_parent()
                    if folder:
                        Gio.AppInfo.launch_default_for_uri(folder.get_uri(), None)
            btn.connect("clicked", clicked)
            labels.append((label, btn, d))
            row.add(label)
            row.add(btn)
            rows.add(row)
        def refresh():
            for label, btn, d in labels:
                active = d["active"]
                label.set_text(f"{active.get_estimated_progress():.0%}" if active else d["status"])
                btn.set_label("Abbrechen" if active else "Ordner")
            return True
        refresh()
        timer = GLib.timeout_add(500, refresh)
        dlg.show_all()
        dlg.run()
        GLib.source_remove(timer)
        dlg.destroy()

    def clear_data(self):
        if self.confirm("Browserdaten löschen?", "Cookies, Cache und Websitedaten dieses Profils sowie "
                        "dessen Sitzungsverlauf werden gelöscht. Du wirst von Websites abgemeldet. "
                        "Lesezeichen und heruntergeladene Dateien bleiben erhalten.", "Löschen"):
            self.start_engine()
            for win in WINDOWS:
                if win.context is self.context:
                    win.closed.clear()
                    win.history.clear()
            def finished(manager, result):
                try:
                    manager.clear_finish(result)
                except GLib.Error as exc:
                    dialog = Gtk.MessageDialog(transient_for=self, text=str(exc), buttons=Gtk.ButtonsType.OK)
                    dialog.run()
                    dialog.destroy()
            self.context.get_website_data_manager().clear(W.WebsiteDataTypes.ALL, 0, None, finished)

    def update_tools(self):
        v = self.active.view
        self.back.set_sensitive(bool(v and v.can_go_back()))
        self.forward.set_sensitive(bool(v and v.can_go_forward()))
        self.reload.set_sensitive(bool(v))
        if getattr(self, "stopping", None) != self.active.loading:
            self.stopping = self.active.loading
            self.reload.get_child().set_from_pixbuf(symbol("close" if self.stopping else "reload", 18))
            self.reload.set_tooltip_text("Laden abbrechen" if self.stopping else "Neu laden (Strg+R)")

    def write_address(self, text):
        if self.address.get_text() == text:
            return
        self.writing = True
        self.address.set_text(text)
        self.address.set_position(0)
        self.writing = False

    def show_uri(self, tab):
        if tab is self.active and not (self.address.is_focus() and tab.draft):
            self.write_address(tab.uri)

    def typed(self, entry):
        if self.active and not self.writing:
            self.active.draft = entry.get_text()
            if not self.context and not self.prepare_id and self.active.draft.strip():
                self.prepare_id = GLib.idle_add(self.prepare_engine)

    def prepare_engine(self):
        # Nur WebKit initialisieren. Keine Adresse auflösen oder vorab laden.
        self.prepare_id = 0
        if self.active and self.active.draft.strip() and not self.context:
            self.start_engine()
        return GLib.SOURCE_REMOVE

    def blur(self, *_):
        if self.active and self.active.view:
            self.active.draft = ""
            self.write_address(self.active.uri)
        return False

    def submit(self, entry):
        uri = target(entry.get_text())
        if uri:
            self.active.open(uri)

    def navigate(self, direction):
        v = self.active.view
        if v:
            v.grab_focus()
            (v.go_back if direction < 0 else v.go_forward)()

    def refresh(self):
        v = self.active.view
        if v:
            v.grab_focus()
            v.stop_loading() if v.is_loading() else v.reload()

    def drag(self, _, e):
        if e.button == 3:
            self.menu(self.active, e)
            return True
        if e.button != 1:
            return False
        if e.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            self.maximize_toggle()
        elif e.type == Gdk.EventType.BUTTON_PRESS:
            self.begin_move_drag(1, int(e.x_root), int(e.y_root), e.time)
        return True

    def maximize_toggle(self):
        self.unmaximize() if self.is_maximized() else self.maximize()

    def full(self, enabled):
        self.fullscreened = enabled
        self.top.set_visible(not enabled)
        self.fullscreen() if enabled else self.unfullscreen()
        return False

    def key(self, _, event):
        key = Gdk.keyval_to_lower(event.keyval)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        v = self.active.view
        if key == Gdk.KEY_F1:
            self.shortcuts()
        elif ctrl and shift and key == Gdk.KEY_c and self.active.uri:
            self.copy_link(self.active)
        elif ctrl and shift and key == Gdk.KEY_d:
            self.bookmark_all()
        elif ctrl and shift and key in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down):
            self.move(self.active, self.tabs.index(self.active) + (1 if key == Gdk.KEY_Page_Down else -1))
        elif key == Gdk.KEY_F11:
            self.full(not self.fullscreened)
        elif ctrl and key == Gdk.KEY_l:
            if self.fullscreened:
                self.full(False)
            self.address.grab_focus()
            self.address.select_region(0, -1)
        elif ctrl and key == Gdk.KEY_n:
            Browser(private=shift or self.private)
        elif ctrl and key == Gdk.KEY_f and v:
            self.find()
        elif ctrl and key == Gdk.KEY_d:
            self.bookmark(self.active)
        elif ctrl and shift and key == Gdk.KEY_o:
            self.library("Lesezeichen")
        elif ctrl and key == Gdk.KEY_o:
            self.open_files()
        elif ctrl and key == Gdk.KEY_h:
            self.library("Verlauf")
        elif ctrl and key == Gdk.KEY_j:
            self.download_list()
        elif ctrl and key == Gdk.KEY_p and v:
            W.PrintOperation.new(v).run_dialog(self)
        elif ctrl and key == Gdk.KEY_comma:
            self.settings()
        elif ctrl and shift and key == Gdk.KEY_Delete:
            self.clear_data()
        elif ctrl and key == Gdk.KEY_m:
            self.mute(self.active)
        elif ctrl and shift and key == Gdk.KEY_a:
            self.library("Tabs")
        elif ctrl and key == Gdk.KEY_t:
            if not shift:
                self.add_tab()
            elif self.closed:
                self.reopen()
        elif ctrl and key == Gdk.KEY_w:
            self.close_tab(self.active)
        elif ctrl and key in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            step = -1 if shift or key == Gdk.KEY_Page_Up else 1
            self.select(self.tabs[(self.tabs.index(self.active) + step) % len(self.tabs)])
        elif ctrl and Gdk.KEY_1 <= key <= Gdk.KEY_9:
            i = key - Gdk.KEY_1
            if i == 8 or i < len(self.tabs):
                self.select(self.tabs[-1 if i == 8 else i])
        elif v and ((ctrl and key == Gdk.KEY_r) or key == Gdk.KEY_F5):
            v.reload_bypass_cache() if shift else v.reload()
        elif event.state & Gdk.ModifierType.MOD1_MASK and key in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.navigate(-1 if key == Gdk.KEY_Left else 1)
        elif ctrl and v and key in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_minus, Gdk.KEY_0):
            zoom = v.get_zoom_level() + (-.1 if key == Gdk.KEY_minus else .1)
            v.set_zoom_level(1 if key == Gdk.KEY_0 else min(4, max(.3, zoom)))
        elif key == Gdk.KEY_Escape and self.address.is_focus():
            self.active.draft = ""
            self.write_address(self.active.uri)
            if v:
                v.grab_focus()
        elif key == Gdk.KEY_Escape and v and v.is_loading():
            v.stop_loading()
        else:
            return False
        return True

    def sweep(self):
        for t in self.tabs:
            t.check_sleep()
        return True

    def shutdown(self, *_):
        if self.prepare_id:
            GLib.source_remove(self.prepare_id)
            self.prepare_id = 0
        GLib.source_remove(self.timer)
        self.active = None
        WINDOWS.discard(self)
        if not WINDOWS and not APP:
            Gtk.main_quit()


def incoming(app, command):
    urls = []
    for arg in command.get_arguments()[1:]:
        if arg.startswith("-"):
            continue
        if arg.lower().startswith(("http://", "https://", "file:")):
            uri = target(arg)
        elif arg.startswith(("/", "./", "../", "~/")):
            uri = command.create_file_for_arg(arg).get_uri()
        elif "://" in arg or arg.startswith("about:"):
            continue
        else:
            f = command.create_file_for_arg(arg)
            uri = f.get_uri() if f.query_exists(None) else target(arg)
        if uri:
            urls.append(uri)
    normal = next((w for w in app.get_windows() if isinstance(w, Browser) and not w.private), None)
    if urls and normal:
        normal.receive(urls)
    else:
        Browser(urls).present()
    return 0


if __name__ == "__main__":
    GLib.set_prgname("de.lokal.Browser")
    GLib.set_application_name("Simple Browser")
    APP = Gtk.Application(application_id="de.lokal.Browser", flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
    APP.connect("command-line", incoming)
    sys.exit(APP.run(sys.argv))
