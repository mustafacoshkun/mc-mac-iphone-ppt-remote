"""
Find the addresses the phone can use to reach this Mac right now.

The local network address is the source address of the default route.
The Tailscale address is read from the Tailscale CLI and is only returned
when Tailscale is running.
"""

import os
import shutil
import socket
import subprocess

TAILSCALE_PATHS = (
    "/usr/local/bin/tailscale",
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
)


"""
Return the local network IPv4 address, or None when there is no network.
No packet is sent: connecting a UDP socket only selects a route.
"""
def local_address():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ip = s.getsockname()[0]
    except OSError:
        return None
    if ip.startswith("127.") or ip.startswith("100."):
        return None
    return ip


"""
Return the Tailscale IPv4 address, or None when Tailscale is not running.
"""
def tailscale_address():
    exe = shutil.which("tailscale") or next((p for p in TAILSCALE_PATHS if os.path.exists(p)), None)
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    lines = out.stdout.split()
    return lines[0] if lines else None


"""
Return a list of (label, address) pairs that are reachable now.
"""
def addresses():
    found = []
    local = local_address()
    if local:
        found.append(("Local network", local))
    ts = tailscale_address()
    if ts:
        found.append(("Tailscale", ts))
    return found
