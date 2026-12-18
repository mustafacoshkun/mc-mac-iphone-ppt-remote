"""
Command line entry point.

  python -m mcremote start [--port N]

Creates a new session token, prints one QR code per reachable address
(local network, Tailscale) in the terminal and serves until Ctrl+C.
The main thread runs the Cocoa run loop (AppleScript and the pointer
overlay live there); the HTTP/WebSocket server runs on a background thread.
"""

import argparse
import asyncio
import sys
import threading

import qrcode
from PyObjCTools import AppHelper

from .net import addresses
from .overlay import Overlay
from .server import RemoteServer, log

DEFAULT_PORT = 8765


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
    threading.Thread(target=serve_in_background, args=(server,), daemon=True).start()
    AppHelper.runConsoleEventLoop(installInterrupt=True)
    print("\nStopped.")


"""
Parse arguments and dispatch.
"""
def main():
    parser = argparse.ArgumentParser(prog="mcremote")
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start", help="start a session and show the QR code")
    start.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    if args.command == "start":
        cmd_start(args.port)


if __name__ == "__main__":
    main()
