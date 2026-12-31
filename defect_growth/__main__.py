import argparse
import threading
import webbrowser
from pathlib import Path


def main():
    p = argparse.ArgumentParser(prog="defect_growth", description="Compares saved rail recordings and lists spots to re-check by hand.")
    p.add_argument("--port", type=int, default=8177)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--data", default="data", help="folder for the register of checked spots")
    p.add_argument("--write-samples", metavar="FOLDER", help="save the simulated recordings as CSV files and stop")
    a = p.parse_args()
    if a.write_samples:
        from .recording import dump
        from .simulate import World, make
        out = Path(a.write_samples); out.mkdir(parents=True, exist_ok=True)
        for r in make(World(km=20.0), 3)[0]:
            (out / f"{r.name}-{r.date}.csv").write_text(dump(r), "utf-8")
        print(f"Saved 4 recordings in {out.resolve()}")
        return
    from .server import start
    s, _ = start(a.port, a.data)
    url = f"http://127.0.0.1:{s.server_address[1]}/"
    print(f"The software is running at {url}\nLeave this window open. Press Ctrl+C to stop.", flush=True)
    if not a.no_browser:
        threading.Timer(.5, webbrowser.open, [url]).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
