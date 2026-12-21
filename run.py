"""Run the local portal; enable source reloading only when requested."""

import argparse
import os
from pathlib import Path

import uvicorn


PROJECT_DIR = Path(__file__).resolve().parent


def server_options(*, port: int = 8001, reload: bool = False) -> dict:
    options = {"host": "127.0.0.1", "port": port, "reload": reload}
    if reload:
        options.update(
            reload_dirs=[str(PROJECT_DIR)],
            # Absolute paths are important: the watcher receives absolute paths.
            reload_excludes=[
                str(PROJECT_DIR / name)
                for name in (".venv", "venv", ".git", "__pycache__")
            ],
        )
    return options


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the local QONYS.kz server")
    parser.add_argument(
        "--port", type=int, default=8001,
        help="Local server port (default: 8001; use another free port if occupied)",
    )
    reload_options = parser.add_mutually_exclusive_group()
    reload_options.add_argument(
        "--reload", dest="reload", action="store_true",
        help="Restart on source changes (virtual environments are excluded)",
    )
    reload_options.add_argument(
        "--no-reload", dest="reload", action="store_false",
        help="Disable automatic restarts (the default)",
    )
    parser.set_defaults(reload=False)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    os.chdir(PROJECT_DIR)
    uvicorn.run("main:app", **server_options(port=args.port, reload=args.reload))


if __name__ == "__main__":
    main()
