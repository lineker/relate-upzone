#!/usr/bin/env python3
"""Tiny proxy server: serves docs/ as static files and proxies /cypher
POST requests to the Relate MCP server, adding CORS headers so the
browser page can query the graph directly.

Usage:
    python scripts/serve_demo.py          # default port 8742
    python scripts/serve_demo.py 9000
"""

import http.server
import json
import sys
import urllib.request
from pathlib import Path

REPO     = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO / "docs"
MCP_URL  = "http://127.0.0.1:7475/mcp"

def _auth_token() -> str:
    import base64
    tok_file = REPO / "upzone.rl.auth-token"
    if tok_file.exists():
        raw = tok_file.read_text().strip()
        return "Basic " + base64.b64encode(raw.encode()).decode()
    return ""


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(DOCS_DIR), **kw)

    def log_message(self, fmt, *args):
        pass  # silence access log

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin",  "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def do_POST(self):
        if self.path != "/cypher":
            self.send_error(404)
            return

        length = int(self.headers.get("Content-Length", 0))
        body   = self.rfile.read(length)

        try:
            payload = json.loads(body)
        except Exception:
            self.send_error(400, "bad JSON")
            return

        # Build an MCP read_cypher call
        mcp_body = json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {
                "name": "read_cypher",
                "arguments": {
                    "statement":  payload.get("statement", ""),
                    "parameters": payload.get("parameters", {}),
                },
            },
        }).encode()

        req = urllib.request.Request(
            MCP_URL,
            data=mcp_body,
            headers={"Content-Type": "application/json", "Authorization": _auth_token()},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                mcp_resp = json.loads(r.read())
        except Exception as e:
            self.send_response(502)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())
            return

        # Unwrap the MCP envelope
        try:
            inner = json.loads(mcp_resp["result"]["content"][0]["text"])
        except Exception:
            inner = mcp_resp

        out = json.dumps(inner).encode()
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8742
    print(f"Upzone demo  →  http://localhost:{port}/")
    print(f"Proxying MCP →  {MCP_URL}")
    print("Ctrl-C to stop.")
    with http.server.HTTPServer(("", port), Handler) as srv:
        srv.serve_forever()


if __name__ == "__main__":
    main()
