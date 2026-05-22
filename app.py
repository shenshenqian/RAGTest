from __future__ import annotations

import json
import os
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from rag_engine import RAGEngine


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
ENGINE = RAGEngine(DATA_DIR / "rag.sqlite3", DATA_DIR / "uploads")


class RAGRequestHandler(BaseHTTPRequestHandler):
    server_version = "LocalRAG/0.1"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_static(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            return
        if parsed.path == "/api/documents":
            self._send_json({"documents": ENGINE.list_documents()})
            return
        if parsed.path.startswith("/static/"):
            target = STATIC_DIR / parsed.path.removeprefix("/static/")
            content_type = self._content_type(target)
            self._send_static(target, content_type)
            return
        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/upload":
            self._handle_upload()
            return
        if parsed.path == "/api/ask":
            self._handle_ask()
            return
        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _handle_upload(self) -> None:
        uploaded = self._read_multipart_file("file")
        if not uploaded:
            self._send_json({"error": "请选择要上传的文件。"}, HTTPStatus.BAD_REQUEST)
            return
        filename, raw = uploaded
        try:
            result = ENGINE.add_document(filename, raw)
            self._send_json(result, HTTPStatus.CREATED)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def _handle_ask(self) -> None:
        body = self._read_json()
        query = str(body.get("query", "")).strip()
        if not query:
            self._send_json({"error": "请输入问题。"}, HTTPStatus.BAD_REQUEST)
            return
        model = os.environ.get("OLLAMA_MODEL", "").strip() or None
        self._send_json(ENGINE.answer(query, model=model))

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def _read_multipart_file(self, field_name: str) -> tuple[str, bytes] | None:
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            return None

        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length)
        message_bytes = (
            f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
            + body
        )
        message = BytesParser(policy=policy.default).parsebytes(message_bytes)
        if not message.is_multipart():
            return None

        for part in message.iter_parts():
            name = part.get_param("name", header="content-disposition")
            filename = part.get_filename()
            if name == field_name and filename:
                return filename, part.get_payload(decode=True) or b""
        return None

    def _send_static(self, path: Path, content_type: str) -> None:
        if not path.is_file() or STATIC_DIR not in path.resolve().parents:
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        payload = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _content_type(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix == ".css":
            return "text/css; charset=utf-8"
        if suffix == ".js":
            return "application/javascript; charset=utf-8"
        if suffix == ".html":
            return "text/html; charset=utf-8"
        return "application/octet-stream"

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")


def main() -> None:
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), RAGRequestHandler)
    print(f"Local RAG is running at http://{host}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Local RAG.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
