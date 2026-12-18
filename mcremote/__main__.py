"""
Command line entry point.

  python -m mcremote start [--port N]

Creates a new session token, prints one QR code per reachable address
(local network, Tailscale) in the terminal and serves until Ctrl+C.
"""

import argparse
import asyncio
import sys

import qrcode

from .net import addresses
from .server import RemoteServer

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
Start a session: show the QR codes, then run the server.
"""
def cmd_start(port):
    server = RemoteServer(port)
    found = addresses()
    if not found:
        print("No network found. Join a Wi-Fi network or turn on Tailscale.")
        sys.exit(1)
    for label, ip in found:
        url = f"http://{ip}:{port}/?t={server.token}"
        print(f"\n{label}: http://{ip}:{port}")
        print_qr(url)
    print("Scan a code with the phone camera. Ctrl+C stops the server.\n")
    try:
        asyncio.run(server.run())
    except KeyboardInterrupt:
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
