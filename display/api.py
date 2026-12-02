import argparse
import json
from pathlib import Path

from display.server import ShowHandler, open_runtime


class ApiHandler(ShowHandler):
    def do_GET(self) -> None:
        if self.path == "/ready":
            self._send(200, {"status": "ready"})
        else:
            super().do_GET()


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the exhibition API on loopback")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", type=Path, default=Path("show.sqlite3"))
    args = parser.parse_args()
    with open_runtime(args.db, args.port) as server:
        server.RequestHandlerClass = ApiHandler
        print(json.dumps({"host": server.server_address[0], "port": server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
