"""
start_live.py — Launch the MSNR live web terminal (FastAPI + TradingView dashboard).

Usage:
    python start_live.py                 # http://127.0.0.1:8000
    python start_live.py --port 8080     # custom port
    python start_live.py --host 0.0.0.0 --port 8000  # LAN access

Requires: fastapi, uvicorn  (pip install -r requirements.txt fastapi "uvicorn[standard]")
MT5 terminal should be installed + logged in; without it the API still runs
but candle/strategy endpoints will error instead of serving live data.
"""

import argparse
import os
import subprocess
import sys
import threading
import time

LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
GOOD_PYTHON = os.path.join(LOCALAPPDATA, "Programs", "Python", "Python314", "python.exe")
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
DEPS_DIR = os.path.join(BOT_DIR, ".deps314")
if DEPS_DIR not in sys.path:
    sys.path.insert(0, DEPS_DIR)


def _ensure_interpreter(argv):
    if sys.version_info[:2] == (3, 14):
        return
    if not os.path.isfile(GOOD_PYTHON):
        raise SystemExit(f"ERROR: MSNR requires Python 3.14. Install it at {GOOD_PYTHON}.")
    result = subprocess.run(
        [GOOD_PYTHON, os.path.abspath(__file__), *argv[1:]],
        check=False,
    )
    raise SystemExit(result.returncode)

# Always run from this script's directory so `server`, `config`, etc. import.
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BOT_DIR)
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)


def check_deps():
    missing = []
    for pkg in ("MetaTrader5", "pandas", "numpy", "fastapi", "uvicorn"):
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"ERROR: missing packages: {', '.join(missing)}")
        print(f"Fix with:  \"{sys.executable}\" -m pip install --target \"{DEPS_DIR}\" -r \"{os.path.join(BOT_DIR, 'requirements.txt')}\"")
        sys.exit(1)


def _silence_accept_noise():
    """Windows IOCP proactor noise: when a client aborts its connection
    during the TCP accept (typical on browser refresh / keep-alive churn),
    asyncio's accept coroutine raises WinError 64 ("The specified network
    name is no longer available") and logs it from inside stdlib's asyncio
    and proactor-event machinery — uvicorn keeps accepting, nothing is
    broken. Filter ONLY that one error; everything else still logs."""
    import logging

    class _WinErr64Filter(logging.Filter):
        def filter(self, record):
            # Fast path: the accept-failure tracebacks print their context
            # inside the message text itself.
            text = record.getMessage()
            if ("The specified network name is no longer available" in text
                    or "WinError 64" in text
                    or "Accept failed on a socket" in text):
                return False
            # Slow path: records logged with exc_info carry the OSError
            # there; walk the chain, only WinError 64 is silenced.
            exc = record.exc_info[1] if record.exc_info else None
            while exc is not None:
                if isinstance(exc, OSError) and getattr(exc, "winerror", None) == 64:
                    return False
                exc = exc.__cause__ or exc.__context__
            return True

    noise = _WinErr64Filter()
    for name in ("asyncio", "uvicorn.error", "uvicorn"):
        logging.getLogger(name).addFilter(noise)


def _launch_mt5_terminal():
    from config.settings import MT5_PATH
    from data.mt5_loader import _terminal_process_running

    if not os.path.isfile(MT5_PATH):
        raise FileNotFoundError(f"MetaTrader 5 terminal not found: {MT5_PATH}")
    if not _terminal_process_running():
        subprocess.Popen([MT5_PATH], cwd=os.path.dirname(MT5_PATH))


def _open_browser_when_ready(server, url):
    while not server.started and not server.should_exit:
        time.sleep(0.1)
    if server.started:
        import webbrowser

        webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(description="MSNR live web terminal")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--no-browser", action="store_true", help="Don't auto-open the browser")
    args = parser.parse_args()

    _ensure_interpreter(sys.argv)
    check_deps()
    _silence_accept_noise()
    import uvicorn

    _launch_mt5_terminal()
    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}"
    print(f"Starting MSNR live web terminal -> {url}")
    print("Press Ctrl+C to stop.")

    server = uvicorn.Server(uvicorn.Config(
        "server:app", host=args.host, port=args.port, log_level="info"
    ))
    if not args.no_browser:
        threading.Thread(
            target=_open_browser_when_ready,
            args=(server, url),
            daemon=True,
        ).start()

    server.run()


if __name__ == "__main__":
    main()
