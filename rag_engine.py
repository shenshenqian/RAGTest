from __future__ import annotations

import json
import math
import re
import sqlite3
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


TOKEN_PATTERN = re.compile(r"[\w\u4e00-\u9fff]+", re.UNICODE)
SENTENCE_PATTERN = re.compile(r"(?<=[。！？.!?])\s+|\n{2,}")


@dataclass
class SearchResult:
    chunk_id: int
    document_name: str
    chunk_index: int
    text: str
    score: float


class RAGEngine:
    def __init__(self, db_path: Path, upload_dir: Path, chunk_size: int = 900, chunk_overlap: int = 140):
        self.db_path = db_path
        self.upload_dir = upload_dir
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    token_count INTEGER NOT NULL,
                    FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS terms (
                    chunk_id INTEGER NOT NULL,
                    term TEXT NOT NULL,
                    frequency INTEGER NOT NULL,
                    PRIMARY KEY (chunk_id, term),
                    FOREIGN KEY (chunk_id) REFERENCES chunks(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_terms_term ON terms(term);
                CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);
                """
            )

    def add_document(self, filename: str, raw_bytes: bytes) -> dict:
        safe_name = self._safe_filename(filename)
        text = self._decode_text(raw_bytes)
        if not text.strip():
            raise ValueError("文件内容为空，或当前只能解析纯文本类文件。")

        stored_path = self.upload_dir / f"{int(time.time())}_{safe_name}"
        stored_path.write_bytes(raw_bytes)
        chunks = self._chunk_text(text)
        if not chunks:
            raise ValueError("没有生成可检索的文本块。")

        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO documents (name, path, created_at) VALUES (?, ?, ?)",
                (safe_name, str(stored_path), time.time()),
            )
            document_id = int(cursor.lastrowid)

            for index, chunk in enumerate(chunks):
                tokens = self._tokenize(chunk)
                chunk_cursor = conn.execute(
                    """
                    INSERT INTO chunks (document_id, chunk_index, text, token_count)
                    VALUES (?, ?, ?, ?)
                    """,
                    (document_id, index, chunk, max(len(tokens), 1)),
                )
                chunk_id = int(chunk_cursor.lastrowid)
                frequencies = self._frequencies(tokens)
                conn.executemany(
                    "INSERT INTO terms (chunk_id, term, frequency) VALUES (?, ?, ?)",
                    [(chunk_id, term, freq) for term, freq in frequencies.items()],
                )

        return {"document_id": document_id, "name": safe_name, "chunks": len(chunks)}

    def list_documents(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT d.id, d.name, d.created_at, COUNT(c.id) AS chunks
                FROM documents d
                LEFT JOIN chunks c ON c.document_id = d.id
                GROUP BY d.id
                ORDER BY d.created_at DESC
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "chunks": row["chunks"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        with self._connect() as conn:
            total_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            if total_chunks == 0:
                return []

            avg_len = conn.execute("SELECT AVG(token_count) FROM chunks").fetchone()[0] or 1
            placeholders = ",".join("?" for _ in set(query_terms))
            doc_freq_rows = conn.execute(
                f"SELECT term, COUNT(*) AS df FROM terms WHERE term IN ({placeholders}) GROUP BY term",
                tuple(set(query_terms)),
            ).fetchall()
            doc_freq = {row["term"]: row["df"] for row in doc_freq_rows}

            term_rows = conn.execute(
                f"""
                SELECT t.chunk_id, t.term, t.frequency, c.token_count
                FROM terms t
                JOIN chunks c ON c.id = t.chunk_id
                WHERE t.term IN ({placeholders})
                """,
                tuple(set(query_terms)),
            ).fetchall()

            scores: dict[int, float] = {}
            k1 = 1.5
            b = 0.75
            for row in term_rows:
                term = row["term"]
                tf = row["frequency"]
                df = doc_freq.get(term, 0)
                idf = math.log(1 + (total_chunks - df + 0.5) / (df + 0.5))
                norm = tf + k1 * (1 - b + b * row["token_count"] / avg_len)
                scores[row["chunk_id"]] = scores.get(row["chunk_id"], 0.0) + idf * ((tf * (k1 + 1)) / norm)

            if not scores:
                return []

            ranked_ids = sorted(scores, key=scores.get, reverse=True)[:limit]
            id_placeholders = ",".join("?" for _ in ranked_ids)
            chunk_rows = conn.execute(
                f"""
                SELECT c.id, c.chunk_index, c.text, d.name AS document_name
                FROM chunks c
                JOIN documents d ON d.id = c.document_id
                WHERE c.id IN ({id_placeholders})
                """,
                tuple(ranked_ids),
            ).fetchall()

        chunks_by_id = {row["id"]: row for row in chunk_rows}
        return [
            SearchResult(
                chunk_id=chunk_id,
                document_name=chunks_by_id[chunk_id]["document_name"],
                chunk_index=chunks_by_id[chunk_id]["chunk_index"],
                text=chunks_by_id[chunk_id]["text"],
                score=round(scores[chunk_id], 4),
            )
            for chunk_id in ranked_ids
            if chunk_id in chunks_by_id
        ]

    def answer(self, query: str, model: str | None = None) -> dict:
        results = self.search(query, limit=5)
        if not results:
            return {
                "answer": "还没有找到相关内容。请先上传文档，或换一个更具体的问题。",
                "sources": [],
                "used_model": None,
            }

        context = "\n\n".join(
            f"[{i + 1}] {item.document_name} / chunk {item.chunk_index}\n{item.text}"
            for i, item in enumerate(results)
        )
        generated = self._ask_ollama(query, context, model) if model else None
        if generated:
            answer = generated
            used_model = model
        else:
            answer = self._fallback_answer(query, results)
            used_model = None

        return {
            "answer": answer,
            "sources": [
                {
                    "document": item.document_name,
                    "chunk_index": item.chunk_index,
                    "score": item.score,
                    "text": item.text,
                }
                for item in results
            ],
            "used_model": used_model,
        }

    def _ask_ollama(self, query: str, context: str, model: str | None) -> str | None:
        if not model:
            return None
        prompt = (
            "你是一个严谨的本地 RAG 助手。只根据给定资料回答；资料不足时直接说明。\n\n"
            f"资料：\n{context}\n\n"
            f"问题：{query}\n\n"
            "请用中文回答，并在关键句后标注引用编号，例如 [1]。"
        )
        payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
        request = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                body = json.loads(response.read().decode("utf-8"))
                return body.get("response", "").strip() or None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return None

    def _fallback_answer(self, query: str, results: list[SearchResult]) -> str:
        best = results[0]
        excerpt = self._trim(best.text, 520)
        return (
            f"根据最相关的资料，问题“{query}”可能与以下内容有关：\n\n"
            f"{excerpt}\n\n"
            "当前未连接本地大模型，因此我返回检索到的核心片段。启动 Ollama 并设置 OLLAMA_MODEL 后，可以生成更自然的综合回答。"
        )

    def _chunk_text(self, text: str) -> list[str]:
        normalized = re.sub(r"\r\n?", "\n", text).strip()
        paragraphs = [part.strip() for part in SENTENCE_PATTERN.split(normalized) if part.strip()]
        chunks: list[str] = []
        current = ""

        for paragraph in paragraphs:
            if len(current) + len(paragraph) + 1 <= self.chunk_size:
                current = f"{current}\n{paragraph}".strip()
                continue
            if current:
                chunks.append(current)
            if len(paragraph) <= self.chunk_size:
                current = paragraph
            else:
                chunks.extend(self._split_long_text(paragraph))
                current = ""

        if current:
            chunks.append(current)
        return [chunk.strip() for chunk in chunks if chunk.strip()]

    def _split_long_text(self, text: str) -> list[str]:
        chunks = []
        start = 0
        while start < len(text):
            end = min(start + self.chunk_size, len(text))
            chunks.append(text[start:end].strip())
            if end == len(text):
                break
            start = max(end - self.chunk_overlap, start + 1)
        return chunks

    def _decode_text(self, raw_bytes: bytes) -> str:
        for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
            try:
                return raw_bytes.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw_bytes.decode("utf-8", errors="ignore")

    def _tokenize(self, text: str) -> list[str]:
        return [token.lower() for token in TOKEN_PATTERN.findall(text) if len(token.strip()) > 0]

    def _frequencies(self, tokens: list[str]) -> dict[str, int]:
        frequencies: dict[str, int] = {}
        for token in tokens:
            frequencies[token] = frequencies.get(token, 0) + 1
        return frequencies

    def _safe_filename(self, filename: str) -> str:
        name = Path(filename or "document.txt").name
        return re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", name).strip("._") or "document.txt"

    def _trim(self, text: str, max_chars: int) -> str:
        compact = re.sub(r"\s+", " ", text).strip()
        if len(compact) <= max_chars:
            return compact
        return compact[: max_chars - 1].rstrip() + "..."
