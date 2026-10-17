from __future__ import annotations

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(prog="researchpilot")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Start the local ResearchPilot API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn

        uvicorn.run("researchpilot.api:app", host=args.host, port=args.port)
