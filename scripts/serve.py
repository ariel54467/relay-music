"""Start one local Relay server on an available loopback port."""

import errno
import os
import socket
import sys
from pathlib import Path

import uvicorn

HOST = "127.0.0.1"


def bind_server(sock, requested):
    if requested and (not requested.isdecimal() or not 1 <= int(requested) <= 65535):
        raise SystemExit("Set RELAY_PORT to a port from 1 to 65535.")
    # Port zero asks Windows to allocate a free port if both stable choices fail.
    for port in (int(requested),) if requested else (8000, 8100, 0):
        try:
            sock.bind((HOST, port))
        except OSError as error:
            if requested or not port or error.errno not in (errno.EACCES, errno.EADDRINUSE):
                raise SystemExit(f"Cannot bind Relay to {HOST}:{port}. {error}") from error
            print(f"Port {port} is unavailable. Trying another local port.", flush=True)
        else:
            return sock.getsockname()[1]


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))
    with socket.socket() as sock:
        port = bind_server(sock, os.getenv("RELAY_PORT"))
        # relay.main reads the allowed browser origins at import time.
        os.environ["RELAY_PORT"] = str(port)
        config = uvicorn.Config(
            "relay.main:app", host=HOST, port=port, loop="asyncio:SelectorEventLoop"
        )
        server = uvicorn.Server(config)
        print(f"Open http://{HOST}:{port} once startup completes and press Play demo.", flush=True)
        server.run(sockets=[sock])
        if not server.started:
            raise SystemExit("Relay startup failed. See the server error above.")


if __name__ == "__main__":
    main()
