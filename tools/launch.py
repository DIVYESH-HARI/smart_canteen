"""Start the dashboard and print links that actually work.

    python tools/launch.py            # this computer + same Wi-Fi links, opens the browser
    python tools/launch.py --public   # also a temporary public internet link
                                      # (Cloudflare quick tunnel; retries every 5 min if refused)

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


def public_ready(url: str, timeout: float = 300) -> bool:
    """Wait until the public link answers. Cloudflare can take a few minutes to switch a new link on;
    opening it earlier shows 'site can't be reached'."""
    print("  Waiting for Cloudflare to switch the public link on (often 1-3 minutes)...", flush=True)
    start = time.time()
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(f"{url}/_stcore/health", timeout=8) as r:
                if r.status == 200:
                    print(f"  PUBLIC link is live after {time.time() - start:.0f} s: {url}\n", flush=True)
                    return True
        except OSError:
            time.sleep(5)
    print("  The public link is not reachable yet. Keep this window open and try it again in a few minutes.\n",
          flush=True)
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


_JOB = None


def tie_to_this_window(proc: subprocess.Popen) -> None:
    """Windows: put a child in a job object that is killed when this launcher exits or its window closes,
    so no tunnel is left running towards a dashboard that is gone."""
    global _JOB
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        if _JOB is None:
            job = k32.CreateJobObjectW(None, None)

            class BASIC(ctypes.Structure):
                _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                            ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                            ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

            class IO(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in "abcdef"]

            class EXT(ctypes.Structure):
                _fields_ = [("Basic", BASIC), ("Io", IO), ("p1", ctypes.c_size_t), ("p2", ctypes.c_size_t),
                            ("p3", ctypes.c_size_t), ("p4", ctypes.c_size_t)]

            info = EXT()
            info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info))
            _JOB = job
        h = k32.OpenProcess(0x1F0FFF, False, proc.pid)
        k32.AssignProcessToJobObject(wintypes.HANDLE(_JOB), wintypes.HANDLE(h))
        k32.CloseHandle(wintypes.HANDLE(h))
    except Exception:
        pass  # best effort: Ctrl+C still stops everything


def stop_leftover_tunnels(port: int) -> None:
    """Stop cloudflared tunnels to this port left behind by an earlier launcher whose window was closed."""
    if sys.platform != "win32":
        return
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='cloudflared.exe'\" | "
          f"Where-Object {{ $_.CommandLine -match 'localhost:{port}(\\s|$|\")' -and "
          "-not (Get-Process -Id $_.ParentProcessId -ErrorAction SilentlyContinue) } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force; $_.ProcessId }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=30).stdout.split()
        if out:
            print(f"  Closed {len(out)} old public link(s) left over from an earlier run.", flush=True)
    except Exception:
        pass


def _run_tunnel(cmd: list[str], pattern: re.Pattern, wait: float = 45):
    """Start a tunnel program, return (process, url, last_output_line)."""
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", bufsize=1)
    tie_to_this_window(proc)
    found: dict[str, str] = {}

    def reader():
        for line in proc.stdout:  # keep draining so the tunnel never blocks
            if line.strip():
                found["last"] = line.strip()
            m = pattern.search(line)
            if m and "url" not in found:
                found["url"] = m.group(0)

    threading.Thread(target=reader, daemon=True).start()
    end = time.time() + wait
    while time.time() < end and "url" not in found and proc.poll() is None:
        time.sleep(0.5)
    time.sleep(0.3)
    if "url" not in found:
        if proc.poll() is None:
            proc.terminate()
        return None, None, found.get("last", "")
    return proc, found["url"], ""


def _cloudflare(port: int, quiet: bool = False):
    exe = find_cloudflared()
    if not exe:
        print("  [public link] The free tool 'cloudflared' is not installed. Install it once with:\n"
              "      winget install --id Cloudflare.cloudflared\n", flush=True)
        return None, None
    for attempt in (1, 2):
        proc, url, last = _run_tunnel([exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{port}"],
                                      TUNNEL_RE)
        if url:
            return proc, url
        if "429" in last:
            if not quiet:
                print("  [public link] Cloudflare is refusing new free links from this internet connection for now\n"
                      "  (error 429: too many links were requested recently). This usually clears within an hour.",
                      flush=True)
            return None, None
        if not quiet:
            print(f"  [public link] Attempt {attempt} failed: {last[-120:] or 'no answer (internet or firewall?)'}",
                  flush=True)
        time.sleep(3)
    return None, None


RETRY_EVERY = 300  # seconds between background retries when Cloudflare refuses


def start_tunnel(port: int, quiet: bool = False):
    """Public link through a Cloudflare quick tunnel."""
    proc, url = _cloudflare(port, quiet)
    if not url and not quiet:
        print("  The app still works on the links below. This window will keep trying every 5 minutes\n"
              "  and print the public link here as soon as Cloudflare allows it.\n", flush=True)
    return proc, url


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
        tie_to_this_window(app)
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
        stop_leftover_tunnels(port)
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

    next_try = time.time() + RETRY_EVERY
    try:
        while True:
            if app and app.poll() is not None:
                print("  The dashboard stopped.")
                break
            if tunnel and tunnel.poll() is not None:   # tunnel dropped: retry right away
                tunnel, url, next_try = None, None, time.time()
            if a.public and not tunnel and time.time() >= next_try:
                tunnel, url = start_tunnel(port, quiet=True)
                next_try = time.time() + RETRY_EVERY
                if url:
                    box([f"PUBLIC link is ready: {url}", "Anyone with this link can open the app."])
                    if not a.no_browser:
                        public_ready(url)
                        webbrowser.open(url)
                else:
                    print(f"  [{time.strftime('%H:%M')}] Public link still refused; trying again in 5 minutes.",
                          flush=True)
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
