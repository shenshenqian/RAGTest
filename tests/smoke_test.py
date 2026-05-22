from __future__ import annotations

import json
import tempfile
import threading
import urllib.request
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app
from rag_engine import RAGEngine


def main() -> None:
    temp_dir = Path(tempfile.mkdtemp())
    app.ENGINE = RAGEngine(temp_dir / "rag.sqlite3", temp_dir / "uploads")

    server = ThreadingHTTPServer(("127.0.0.1", 0), app.RAGRequestHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{server.server_port}"
        boundary = "----CodexBoundary"
        content = "RAG 会先检索相关资料，再结合上下文回答问题。".encode("utf-8")
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="demo.txt"\r\n'
            "Content-Type: text/plain\r\n\r\n"
        ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")

        upload_request = urllib.request.Request(
            f"{base_url}/api/upload",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        upload = json.loads(urllib.request.urlopen(upload_request, timeout=5).read().decode("utf-8"))

        ask_request = urllib.request.Request(
            f"{base_url}/api/ask",
            data=json.dumps({"query": "RAG 如何回答？"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        answer = json.loads(urllib.request.urlopen(ask_request, timeout=5).read().decode("utf-8"))

        assert upload["chunks"] >= 1
        assert answer["sources"]
        print(f"OK: uploaded {upload['chunks']} chunk(s), got {len(answer['sources'])} source(s).")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
