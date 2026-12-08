"""A stand-in dev server for the web_prototype_server tests.

    serve.py PORT [--delay S] [--exit CODE] [--bind-race-once MARKER] [--pid-file FILE]
                  [--child-pid-file FILE] [--status CODE]

Answers every GET with 200 (or --status CODE) on 127.0.0.1:PORT. Options make it misbehave on cue:
--delay waits before it listens, --exit exits without listening, and
--bind-race-once fails once (the marker file records that it did) the way a
server that lost a port race does. --child-pid-file starts a child in the
same process group, as a dev server's worker processes are, and records its pid.
"""

import argparse
import http.server
import os
import subprocess
import sys
import time


class Handler(http.server.BaseHTTPRequestHandler):
    status = 200

    def do_GET(self):
        body = b"prototype fixture\n"
        self.send_response(self.status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("port", type=int)
    parser.add_argument("--delay", type=float, default=0)
    parser.add_argument("--exit", type=int, default=None)
    parser.add_argument("--bind-race-once", default=None)
    parser.add_argument("--pid-file", default=None)
    parser.add_argument("--child-pid-file", default=None)
    parser.add_argument("--status", type=int, default=200)
    args = parser.parse_args()
    Handler.status = args.status

    if args.pid_file:
        with open(args.pid_file, "w") as handle:
            handle.write(str(os.getpid()))
    if args.child_pid_file:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        with open(args.child_pid_file, "w") as handle:
            handle.write(str(child.pid))
    if args.exit is not None:
        print("fixture server: refusing to listen", flush=True)
        sys.exit(args.exit)
    if args.bind_race_once and not os.path.exists(args.bind_race_once):
        open(args.bind_race_once, "w").close()
        print("OSError: [Errno 98] Address already in use", flush=True)
        sys.exit(1)
    time.sleep(args.delay)
    server = http.server.HTTPServer(("127.0.0.1", args.port), Handler)
    print(f"fixture server listening on {args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
