"""Start the dashboard and print links that actually work.

    python tools/launch.py            # this computer + same Wi-Fi links, opens the browser
    python tools/launch.py --public   # also a temporary public internet link (Cloudflare quick tunnel)

Press Ctrl+C to stop everything.
"""
from __future__ import annotations

import argparse
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TUNNEL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def lan_ip() -> str | None:
    """IP of this PC on the local network (no data is sent anywhere)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


def port_busy(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait_until_up(port: int, timeout: float = 90) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://localhost:{port}/_stcore/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(1)
    return False


def public_ready(url: str, timeout: float = 40) -> bool:
    """Wait until the public link answers, so the browser doesn't open on an error page."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"{url}/_stcore/health", timeout=5) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(2)
    return False


def box(lines: list[str]) -> None:
    w = max(len(l) for l in lines) + 4
    print("\n  +" + "-" * w + "+")
    for l in lines:
        print("  |  " + l.ljust(w - 4) + "  |")
    print("  +" + "-" * w + "+\n", flush=True)


def find_cloudflared() -> str | None:
    exe = shutil.which("cloudflared")
    if exe:
        return exe
    # a fresh winget install is not on PATH until a new window is opened
    import os
    candidates = [Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe"),
                  Path(r"C:\Program Files\cloudflared\cloudflared.exe")]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Microsoft" / "WinGet" / "Links" / "cloudflared.exe")
        candidates += sorted((Path(local) / "Microsoft" / "WinGet" / "Packages").glob("Cloudflare.cloudflared*/cloudflared*.exe"))
    for p in candidates:
        if p.exists():
            return str(p)
    return None


def start_tunnel(port: int):
    exe = find_cloudflared()
    if not exe:
        print("  [public link] The free tool 'cloudflared' is not installed.")
        print("  Install it once with this command, then choose this option again:")
        print("      winget install --id Cloudflare.cloudflared\n")
        print("  Or give people the permanent link from Streamlit Community Cloud (see README).\n", flush=True)
        return None, None
    proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{port}"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    found: dict[str, str] = {}

    def reader():
        for line in proc.stdout:  # keep draining so the tunnel never blocks
            m = TUNNEL_RE.search(line)
            if m and "url" not in found:
                found["url"] = m.group(0)

    threading.Thread(target=reader, daemon=True).start()
    end = time.time() + 45
    while time.time() < end and "url" not in found and proc.poll() is None:
        time.sleep(0.5)
    if "url" not in found:
        print("  [public link] Could not create a public link (no internet, or blocked by a firewall).\n")
        proc.terminate()
        return None, None
    return proc, found["url"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--public", action="store_true", help="also create a temporary public internet link")
    ap.add_argument("--port", type=int, default=8501)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    port = a.port
    app = None
    if port_busy(port):
        print(f"  The dashboard is already running on port {port}; using it.")
    else:
        print("  Starting the dashboard... (first start can take up to a minute)", flush=True)
        app = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
                                "--server.port", str(port), "--server.headless", "true"],
                               cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        if not wait_until_up(port):
            print("  [error] The dashboard did not start. Run 'python -m streamlit run app.py' to see why.")
            if app:
                app.terminate()
            return 1

    local = f"http://localhost:{port}"
    lines = ["Smart Canteen dashboard is running", "",
             f"This computer : {local}"]
    ip = lan_ip()
    if ip:
        lines.append(f"Same Wi-Fi    : http://{ip}:{port}")
    tunnel, url = None, None
    if a.public:
        print("  Creating a public link...", flush=True)
        tunnel, url = start_tunnel(port)
        if url:
            lines += [f"PUBLIC link   : {url}", "",
                      "Anyone with the public link can open the app.",
                      "It stops working when you close this window."]
    lines += ["", "Press Ctrl+C to stop."]
    box(lines)
    if not a.no_browser:
        if url:
            # a brand-new public address takes a few seconds to become reachable worldwide
            print("  Opening the public link in your browser...", flush=True)
            public_ready(url)
            webbrowser.open(url)
        else:
            webbrowser.open(local)

    try:
        while True:
            if app and app.poll() is not None:
                print("  The dashboard stopped.")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n  Stopping...")
    finally:
        for p in (tunnel, app):
            if p and p.poll() is None:
                p.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
