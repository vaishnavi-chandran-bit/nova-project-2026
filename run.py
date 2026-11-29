#!/usr/bin/env python3
"""NOVA launcher: starts the API + dashboard with one command.

    python run.py                 start, load demo data if empty, open the browser
    python run.py --port 9000     use another port
    python run.py --no-browser    do not open a browser tab
    python run.py --no-seed       start with an empty system
    python run.py --fresh         delete the old database first
    python run.py --ml            use the ML severity model (trains it on first use;
                                  needs: pip install -r requirements-ml.txt)
    python run.py --test          run the automated tests (needs requirements-dev.txt)
"""
import argparse
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def check_dependencies():
    missing = []
    for module, package in (("fastapi", "fastapi"), ("uvicorn", "uvicorn"),
                            ("numpy", "numpy"), ("scipy", "scipy")):
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    if missing:
        print(f"Missing Python packages: {', '.join(missing)}")
        print("Install them with:  pip install -r requirements.txt")
        print("(run.bat on Windows, or run.sh on macOS/Linux, does this for you.)")
        sys.exit(1)


def port_is_free(port, host="127.0.0.1"):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def http(url, method="GET"):
    req = urllib.request.Request(url, method=method, data=b"" if method == "POST" else None)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.read().decode()


def after_start(base, seed, open_browser):
    """Runs in a background thread: wait for the server, load demo data, open the browser."""
    for _ in range(100):
        try:
            http(base + "/emergencies")
            break
        except Exception:
            time.sleep(0.2)
    else:
        return
    if seed:
        try:
            if http(base + "/emergencies") == "[]" and http(base + "/resources") == "[]":
                http(base + "/demo/scenario?seed=1&emergencies=5&units=10", "POST")
                print("Loaded a demo scenario (5 emergencies, 10 units).")
        except Exception as exc:
            print(f"Could not load demo data: {exc}")
    if open_browser:
        webbrowser.open(base + "/")


def prepare_ml():
    model_path = ROOT / "models" / "severity.joblib"
    try:
        import sklearn  # noqa: F401
    except ImportError:
        print("--ml needs scikit-learn:  pip install -r requirements-ml.txt  (continuing with rule-based severity)")
        return
    if not model_path.exists():
        print("Training the severity model on synthetic data (a few seconds)...")
        import io
        from contextlib import redirect_stdout
        from simulation.train_severity import main as train
        with redirect_stdout(io.StringIO()):
            train(out=str(model_path))
    os.environ["NOVA_SEVERITY_MODEL"] = str(model_path)
    print("ML severity model enabled.")


def main():
    ap = argparse.ArgumentParser(description="Start the NOVA emergency resource allocation system.")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1",
                    help="default is local only; the demo endpoints can delete data")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-seed", action="store_true")
    ap.add_argument("--fresh", action="store_true", help="delete the existing database first")
    ap.add_argument("--ml", action="store_true")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args()

    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))

    if args.test:
        try:
            import pytest
        except ImportError:
            print("Install test tools first:  pip install -r requirements-dev.txt")
            sys.exit(1)
        sys.exit(pytest.main(["-q"]))

    check_dependencies()
    if not port_is_free(args.port, args.host):
        print(f"Port {args.port} is already in use. Try:  python run.py --port {args.port + 1}")
        sys.exit(1)
    if args.fresh and (ROOT / "nova.db").exists():
        (ROOT / "nova.db").unlink()
        print("Deleted the old database.")
    if args.ml:
        prepare_ml()

    import uvicorn

    base = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}"
    print("=" * 56)
    print(f"  NOVA is starting at {base}/")
    print(f"  Dashboard : {base}/dashboard/")
    print(f"  API docs  : {base}/docs")
    print("  Press Ctrl+C to stop.")
    print("=" * 56)
    threading.Thread(target=after_start, args=(base, not args.no_seed, not args.no_browser),
                     daemon=True).start()
    uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
