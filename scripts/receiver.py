"""Demo receiver: forward an approved public HTTPS address to 127.0.0.1:8090."""

import hashlib
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError
            body = self.rfile.read(length)
            expected = (
                "sha256="
                + hmac.new(
                    os.environ["RECEIVER_SECRET"].encode(), body, hashlib.sha256
                ).hexdigest()
            )
            if not hmac.compare_digest(
                expected.encode(), self.headers.get("X-Webhook-Signature", "").encode()
            ):
                status, data = 401, {"error": "Invalid signature"}
            else:
                event = json.loads(body)
                print(event["id"], event["event"], flush=True)
                status, data = 200, {"received": event["id"]}
        except (ValueError, KeyError, TypeError):
            status, data = 400, {"error": "Invalid request or receiver configuration"}
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


if __name__ == "__main__":
    if not os.getenv("RECEIVER_SECRET"):
        raise SystemExit(
            "Set RECEIVER_SECRET in .env to the subscription signing secret."
        )
    HTTPServer(("127.0.0.1", 8090), Receiver).serve_forever()
