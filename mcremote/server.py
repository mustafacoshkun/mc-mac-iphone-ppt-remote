"""
HTTP + WebSocket server for the phone.

One process serves the single-page phone UI over HTTP and talks to the
phone over a WebSocket on the same port. Every request must carry the
session token from the QR code. The first phone that connects receives a
device key; after that only a connection presenting that key is accepted,
and a new connection from the same phone replaces the old one.

Messages are JSON objects with a "type":
  phone -> Mac: hello {device}, start {index, mode: first|selected},
                next, prev, goto {slide}, screen {mode: running|black|white}, end,
                pointer {on}, move {dx, dy}, displays,
                laser_display {name | null for automatic}
  Mac -> phone: welcome {device}, presentations {items}, state {show},
                displays {items, selected}, error {message}
"""

import asyncio
import hmac
import json
import pathlib
import secrets
import sys
import time
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

from .mainthread import on_main, post
from .overlay import list_screens
from .ppt import PowerPoint, PowerPointError

"""
Print a timestamped line to the terminal so problems are visible there.
"""
def log(text):
    print(f"{time.strftime('%H:%M:%S')}  {text}", file=sys.stderr, flush=True)


WEB_DIR = pathlib.Path(__file__).resolve().parent / "web"
POLL_S = 0.2
LIST_EVERY_S = 2.0
HIDE_AFTER_S = 2.0
MAX_MOVE = 2.0


"""
Holds the session (token, paired device, current connection) and the
PowerPoint state last sent to the phone.
"""
class RemoteServer:

    """
    Create a session with a fresh random token. The overlay is driven on
    the main thread through post().
    """
    def __init__(self, port, overlay):
        self.port = port
        self.overlay = overlay
        self.in_show = False
        self.hide_handle = None
        self.laser_display = None
        self.token = secrets.token_urlsafe(16)
        self.device = None
        self.client = None
        self.ppt = PowerPoint()
        self.items = []
        self.last_state = object()
        self.last_items = None

    """
    True when the query string of a request path carries the session token.
    """
    def _has_token(self, path):
        values = parse_qs(urlsplit(path).query).get("t", [""])
        return hmac.compare_digest(values[0], self.token)

    """
    Answer plain HTTP requests (the phone page) and gate WebSocket
    upgrades; returning None lets the WebSocket handshake continue.
    """
    def process_request(self, connection, request):
        route = urlsplit(request.path).path
        if not self._has_token(request.path):
            return connection.respond(403, "Forbidden\n")
        if route == "/ws":
            return None
        if route in ("/", "/index.html"):
            body = (WEB_DIR / "index.html").read_bytes()
            headers = Headers({
                "Content-Type": "text/html; charset=utf-8",
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
            })
            return Response(200, "OK", headers, body)
        return connection.respond(404, "Not Found\n")

    """
    Send one JSON message to the current phone, ignoring a closed socket.
    """
    async def send(self, message, connection=None):
        target = connection or self.client
        if target is None:
            return
        try:
            await target.send(json.dumps(message, ensure_ascii=False))
        except ConnectionClosed:
            pass

    """
    Read and send the presentation list when it changed (or when forced).
    """
    async def push_list(self, force=False):
        items = await self.ppt.presentations() if self.ppt.is_running() else []
        self.items = items
        public = [
            {"index": i, "name": it["name"], "slides": it["slides"], "selected": it["selected"]}
            for i, it in enumerate(items)
        ]
        if force or public != self.last_items:
            log(f"presentations: {len(public)} (PowerPoint running: {self.ppt.is_running()})")
            self.last_items = public
            await self.send({"type": "presentations", "items": public})

    """
    Read and send the slide show state when it changed (or when forced).
    """
    async def push_state(self, force=False):
        state = await self.ppt.state() if self.ppt.is_running() else None
        await self.track_show(state is not None)
        if force or state != self.last_state:
            self.last_state = state
            await self.send({"type": "state", "show": state})
        return state

    """
    Follow show start and end: place the overlay on the show window when a
    show starts, hide it when the show ends.
    """
    async def track_show(self, running):
        if running and not self.in_show:
            self.in_show = True
            await self.place_overlay()
        elif not running and self.in_show:
            self.in_show = False
            post(self.overlay.hide)

    """
    Put the overlay on the chosen display, or automatically on the slide
    show window when no display is chosen (or the chosen one is gone).
    """
    async def place_overlay(self):
        frame = None
        if self.laser_display:
            screens = dict(await on_main(list_screens))
            frame = screens.get(self.laser_display)
        if frame is None:
            frame = await self.ppt.show_frame()
        if frame:
            log(f"laser on {self.laser_display or 'show window'} at {tuple(round(v) for v in frame)}")
            post(self.overlay.place, frame)

    """
    Send the list of displays and the current laser display choice.
    """
    async def push_displays(self):
        screens = await on_main(list_screens)
        items = [{"name": n, "width": round(f[2]), "height": round(f[3])} for n, f in screens]
        await self.send({"type": "displays", "items": items, "selected": self.laser_display})

    """
    Laser pointer: show the dot while the finger is on the pad, hide it
    HIDE_AFTER_S seconds after the finger is lifted; moves are relative.
    """
    def pointer(self, message):
        kind = message.get("type")
        if not self.in_show:
            return
        if kind == "pointer":
            if self.hide_handle is not None:
                self.hide_handle.cancel()
                self.hide_handle = None
            if message.get("on"):
                post(self.overlay.show)
            else:
                loop = asyncio.get_running_loop()
                self.hide_handle = loop.call_later(HIDE_AFTER_S, post, self.overlay.hide)
        elif kind == "move":
            dx, dy = message.get("dx"), message.get("dy")
            if not all(isinstance(v, (int, float)) for v in (dx, dy)):
                return
            dx = max(-MAX_MOVE, min(MAX_MOVE, float(dx)))
            dy = max(-MAX_MOVE, min(MAX_MOVE, float(dy)))
            post(self.overlay.move, dx, dy)

    """
    Background loop: while a phone is connected, poll the show state every
    POLL_S seconds and the presentation list every LIST_EVERY_S seconds
    when no show is running.
    """
    async def poll(self):
        next_list = 0.0
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(POLL_S)
            if self.client is None:
                continue
            try:
                state = await self.push_state()
                if state is None and loop.time() >= next_list:
                    await self.push_list()
                    next_list = loop.time() + LIST_EVERY_S
            except PowerPointError as err:
                log(f"poll error: {err}")
                await self.send({"type": "error", "message": str(err)})
                await asyncio.sleep(1)

    """
    Check the hello message: pair the first phone, accept only that phone
    afterwards. Returns True when the connection may continue.
    """
    async def pair(self, connection):
        try:
            raw = await asyncio.wait_for(connection.recv(), timeout=5)
            hello = json.loads(raw)
        except (asyncio.TimeoutError, ValueError, ConnectionClosed):
            return False
        if hello.get("type") != "hello":
            return False
        offered = hello.get("device") or ""
        if self.device is None:
            self.device = secrets.token_urlsafe(16)
            log("phone paired")
        elif not hmac.compare_digest(str(offered), self.device):
            log("rejected a second device")
            await connection.close(4003, "another device is paired")
            return False
        await self.send({"type": "welcome", "device": self.device}, connection)
        return True

    """
    Carry out one command from the phone, then push fresh state.
    """
    async def command(self, message):
        kind = message.get("type")
        if kind in ("pointer", "move"):
            self.pointer(message)
            return
        if kind in ("next", "prev"):
            await self.ppt.step(kind == "next")
        elif kind == "goto":
            k = message.get("slide")
            if not isinstance(k, int) or k < 1:
                raise PowerPointError("bad slide number")
            if isinstance(self.last_state, dict):
                k = min(k, self.last_state["total"])
            await self.ppt.goto(k)
        elif kind == "screen":
            await self.ppt.set_screen(str(message.get("mode")))
        elif kind == "end":
            await self.ppt.end_show()
        elif kind == "start":
            index = message.get("index")
            if not isinstance(index, int) or not 0 <= index < len(self.items):
                raise PowerPointError("unknown presentation, refresh the list")
            await self.ppt.start(self.items[index]["full_name"], message.get("mode") == "selected")
        elif kind == "list":
            await self.push_list(force=True)
            return
        elif kind == "displays":
            await self.push_displays()
            return
        elif kind == "laser_display":
            name = message.get("name")
            self.laser_display = name if isinstance(name, str) and name else None
            if self.in_show:
                await self.place_overlay()
            await self.push_displays()
            return
        await self.push_state(force=True)

    """
    One WebSocket connection: pair, replace any older connection, send the
    current state, then handle commands until the socket closes.
    """
    async def handler(self, connection):
        if not await self.pair(connection):
            return
        old, self.client = self.client, connection
        if old is not None and old is not connection:
            await old.close(4000, "replaced by a new connection")
        log("phone connected")
        try:
            try:
                await self.push_list(force=True)
                await self.push_state(force=True)
            except PowerPointError as err:
                log(f"first read error: {err}")
                await self.send({"type": "error", "message": str(err)})
            async for raw in connection:
                try:
                    await self.command(json.loads(raw))
                except (ValueError, AttributeError):
                    await self.send({"type": "error", "message": "bad message"})
                except PowerPointError as err:
                    log(f"command error: {err}")
                    await self.send({"type": "error", "message": str(err)})
        except ConnectionClosed:
            pass
        finally:
            log("phone disconnected")
            if self.client is connection:
                self.client = None

    """
    Serve forever on all interfaces (local network and Tailscale).
    """
    async def run(self):
        poller = asyncio.create_task(self.poll())
        async with serve(
            self.handler,
            "0.0.0.0",
            self.port,
            process_request=self.process_request,
            ping_interval=5,
            ping_timeout=5,
            max_size=4096,
        ) as server:
            try:
                await server.serve_forever()
            finally:
                poller.cancel()
