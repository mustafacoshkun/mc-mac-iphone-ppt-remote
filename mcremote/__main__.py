"""
Command line entry point.

  mcremote start [--port N]   start a session in this terminal
  mcremote stop               stop a running session from any terminal
  mcremote status             tell whether a session is running
  mcremote help               show this help (also with no command)

"start" creates a new session token, prints one QR code per reachable
address (local network, Tailscale) in the terminal and serves until Ctrl+C
or "mcremote stop". The process id is kept in a small file so "stop" and
"status" can find it.
The main thread runs the Cocoa run loop (AppleScript and the pointer
overlay live there); the HTTP/WebSocket server runs on a background thread.
"""

import argparse
import asyncio
import os
import pathlib
import signal
import sys
import threading
import time

import qrcode
from PyObjCTools import AppHelper

from .net import addresses
from .overlay import Overlay
from .server import RemoteServer, log

DEFAULT_PORT = 8765
PID_FILE = pathlib.Path.home() / "Library" / "Caches" / "mc-ppt-remote" / "server.pid"


"""
Return the pid of a running session, or None (a stale file is removed).
"""
def running_pid():
    try:
        pid = int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        PID_FILE.unlink(missing_ok=True)
        return None
    except PermissionError:
        pass
    return pid


"""
Print a QR code for a URL using terminal block characters.
"""
def print_qr(url):
    qr = qrcode.QRCode(border=2)
    qr.add_data(url)
    qr.make(fit=True)
    qr.print_ascii(invert=True)


"""
Run the asyncio server on this (background) thread; if it fails, report
the error and stop the main run loop so the process exits.
"""
def serve_in_background(server):
    try:
        asyncio.run(server.run())
    except BaseException as err:
        log(f"server stopped: {err}")
        AppHelper.callAfter(AppHelper.stopEventLoop)


"""
Start a session: show the QR codes, start the server thread, then run the
Cocoa run loop on the main thread until Ctrl+C.
"""
def cmd_start(port):
    pid = running_pid()
    if pid:
        print(f"A session is already running (pid {pid}). Use: mcremote stop")
        sys.exit(1)
    found = addresses()
    if not found:
        print("No network found. Join a Wi-Fi network or turn on Tailscale.")
        sys.exit(1)
    server = RemoteServer(port, Overlay())
    for label, ip in found:
        url = f"http://{ip}:{port}/?t={server.token}"
        print(f"\n{label}: http://{ip}:{port}")
        print_qr(url)
    print("Scan a code with the phone camera. Ctrl+C stops the server.\n")
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()))
    try:
        threading.Thread(target=serve_in_background, args=(server,), daemon=True).start()
        AppHelper.runConsoleEventLoop(installInterrupt=True)
    finally:
        if running_pid() == os.getpid():
            PID_FILE.unlink(missing_ok=True)
    print("\nStopped.")


"""
Stop a running session by sending it Ctrl+C (SIGINT) and waiting briefly.
"""
def cmd_stop():
    pid = running_pid()
    if not pid:
        print("No session is running.")
        return
    os.kill(pid, signal.SIGINT)
    for _ in range(30):
        time.sleep(0.1)
        if running_pid() is None:
            print("Stopped.")
            return
    print(f"Session (pid {pid}) did not stop; try again or close its terminal.")
    sys.exit(1)


"""
Print whether a session is running.
"""
def cmd_status():
    pid = running_pid()
    print(f"Running (pid {pid})." if pid else "Not running.")


"""
Parse arguments and dispatch.
"""
def main():
    parser = argparse.ArgumentParser(
        prog="mcremote",
        description="Control a PowerPoint slide show on this Mac from an iPhone browser.",
        epilog="Example: mcremote start   (then scan the QR code with the phone camera)",
    )
    sub = parser.add_subparsers(dest="command", metavar="command")
    start = sub.add_parser("start", help="start a session and show the QR code")
    start.add_argument("--port", type=int, default=DEFAULT_PORT)
    sub.add_parser("stop", help="stop the running session")
    sub.add_parser("status", help="tell whether a session is running")
    sub.add_parser("help", help="show this help")
    args = parser.parse_args()
    if args.command in (None, "help"):
        parser.print_help()
    elif args.command == "start":
        cmd_start(args.port)
    elif args.command == "stop":
        cmd_stop()
    elif args.command == "status":
        cmd_status()


if __name__ == "__main__":
    main()
