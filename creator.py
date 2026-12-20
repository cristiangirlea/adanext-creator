"""AdaNext Creator CLI and line-delimited MCP stdio endpoint."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import analysis
import media
import youtube
from schema import check

LIMIT = 1024 * 1024
VERSION = "2025-06-18"


def tools(root):
    if isinstance(root, youtube.Client):
        return youtube.TOOLS
    return analysis.TOOLS if root is None else media.TOOLS


def invoke(name, arguments, root=None):
    if not isinstance(name, str) or name not in tools(root):
        raise ValueError("Unavailable tool")
    fn, _, schema = tools(root)[name]
    check(arguments, schema)
    try:
        return fn(**arguments) if root is None else fn(root, **arguments)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        if isinstance(root, youtube.Client):
            raise ValueError("Unexpected YouTube response") from exc
        raise
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Check media workspace permissions, space and FFmpeg availability") from exc


def catalog(root):
    return [dict(name=name, description=desc, inputSchema=schema)
            for name, (_, desc, schema) in tools(root).items()]


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def invalid_number(_):
    raise ValueError("Expected finite JSON numbers")


def decode(raw):
    if len(raw) > LIMIT:
        raise ValueError("Input exceeds 1 MiB")
    return json.loads(raw.decode("utf-8-sig"), parse_constant=invalid_number, object_pairs_hook=unique)


def serve(src, dst, root):
    phase = "new"

    def send(ident, **body):
        dst.write(json.dumps(dict(jsonrpc="2.0", id=ident, **body)).encode() + b"\n")
        dst.flush()

    while raw := src.readline(LIMIT+1):
        try:
            if len(raw) > LIMIT:
                while raw and not raw.endswith(b"\n"):
                    raw = src.readline(LIMIT+1)
                raise ValueError("Frame too large")
            req = decode(raw)
        except (ValueError, RecursionError):
            send(None, error=dict(code=-32700, message="Invalid JSON frame"))
            continue
        if isinstance(req, dict) and "method" not in req and ("result" in req or "error" in req):
            continue
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
            send(None, error=dict(code=-32600, message="Expected a JSON-RPC request"))
            continue
        ident, method, params = req.get("id"), req["method"], req.get("params", {})
        if "id" not in req:
            if method == "notifications/initialized" and phase == "waiting" and isinstance(params, dict):
                phase = "ready"
            continue
        if type(ident) not in (int, str):
            send(None, error=dict(code=-32600, message="Invalid request ID"))
        elif not isinstance(params, dict):
            send(ident, error=dict(code=-32602, message="Expected object parameters"))
        elif method == "ping":
            send(ident, result={})
        elif method == "initialize" and phase == "new":
            info = params.get("clientInfo")
            if (not isinstance(params.get("protocolVersion"), str)
                    or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(info, dict)
                    or not all(isinstance(info.get(k), str) for k in ("name", "version"))):
                send(ident, error=dict(code=-32602, message="Invalid initialization parameters"))
                continue
            phase = "waiting"
            send(ident, result=dict(protocolVersion=VERSION, capabilities={"tools": {}},
                                    serverInfo={"name": "adanext-creator", "version": "dev"}))
        elif phase != "ready":
            send(ident, error=dict(code=-32600, message="Complete initialization first"))
        elif method == "tools/list":
            send(ident, result=dict(tools=catalog(root)))
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in tools(root):
                send(ident, error=dict(code=-32602, message="Unavailable tool"))
                continue
            try:
                result = invoke(name, params.get("arguments", {}), root)
                content, failed = json.dumps(result, ensure_ascii=False), False
            except (ValueError, OverflowError) as exc:
                content, failed = str(exc), True
            send(ident, result=dict(content=[dict(type="text", text=content)], isError=failed))
        else:
            send(ident, error=dict(code=-32601, message="Unknown method"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["serve", "list", *analysis.TOOLS, *media.TOOLS, *youtube.TOOLS, "reply"])
    parser.add_argument("--media", type=Path, help="Enable only rendering inside this existing directory")
    parser.add_argument("--token-file", type=Path, help="Enable only YouTube API reads")
    parser.add_argument("--parent", help="Top-level comment ID for interactive reply")
    args = parser.parse_args()
    root = args.media
    if root is not None:
        if not root.is_dir():
            parser.error("Choose an existing media directory")
        root = root.resolve()
    if args.action == "reply" and not args.token_file:
        parser.error("Provide --token-file for interactive replies")
    if args.token_file:
        if root is not None:
            parser.error("Choose either media or YouTube access")
        try:
            if args.action == "reply":
                if not args.parent:
                    parser.error("Provide --parent")
                print(json.dumps(youtube.publish(args.token_file, args.parent)))
                return
            root = youtube.Client.load(args.token_file)
        except (ValueError, EOFError, KeyError, TypeError) as exc:
            parser.error(str(exc))
    if args.action == "serve":
        serve(sys.stdin.buffer, sys.stdout.buffer, root)
        return
    try:
        result = catalog(root) if args.action == "list" else invoke(
            args.action, decode(sys.stdin.buffer.read(LIMIT+1)), root)
        sys.stdout.buffer.write(json.dumps(result, indent=2, ensure_ascii=False).encode() + b"\n")
    except (ValueError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
