import json
import math
import os
import sqlite3
from contextlib import contextmanager

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VECTOR_DB_PATH = os.getenv(
    "VECTOR_DB_PATH",
    os.path.join(BASE_DIR, "vector_store.sqlite3"),
)
os.makedirs(os.path.dirname(os.path.abspath(VECTOR_DB_PATH)), exist_ok=True)


@contextmanager
def _connection():
    connection = sqlite3.connect(VECTOR_DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _initialize_db():
    with _connection() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chunks (
                id TEXT PRIMARY KEY,
                text TEXT NOT NULL,
                embedding TEXT NOT NULL,
                document_id TEXT NOT NULL,
                document_type TEXT NOT NULL,
                metadata TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON chunks(document_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_chunks_document_type ON chunks(document_type)"
        )


def _vector_to_json(vector):
    return json.dumps([float(value) for value in vector], separators=(",", ":"))


def _save_vectors(records):
    with _connection() as connection:
        connection.executemany(
            """
            INSERT INTO chunks (id, text, embedding, document_id, document_type, metadata)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                text = excluded.text,
                embedding = excluded.embedding,
                document_id = excluded.document_id,
                document_type = excluded.document_type,
                metadata = excluded.metadata
            """,
            [
                (
                    record["id"],
                    record["text"],
                    _vector_to_json(record["embedding"]),
                    record["metadata"]["document_id"],
                    record["metadata"]["document_type"],
                    json.dumps(record["metadata"], ensure_ascii=False),
                )
                for record in records
            ],
        )


def import_vectors(records):
    """Store existing embeddings during the one-time ChromaDB migration."""
    for record in records:
        if (
            "id" not in record
            or "text" not in record
            or record.get("embedding") is None
            or not record.get("metadata")
        ):
            raise ValueError("Every migrated chunk must include an embedding and metadata.")
        if not record["metadata"].get("document_id") or not record["metadata"].get("document_type"):
            raise ValueError("Every migrated chunk must include its document ID and type.")
    _save_vectors(records)


def add_chunks(chunks: list[dict]):
    if not chunks:
        return

    from llm_api_provider import embed_text_batch

    embeddings = embed_text_batch([chunk["text"] for chunk in chunks])
    if len(embeddings) != len(chunks):
        raise RuntimeError("Embedding provider returned a different number of vectors than chunks.")

    _save_vectors([
        {
            "id": chunk["chunk_id"],
            "text": chunk["text"],
            "embedding": embeddings[index],
            "metadata": {
                "filename": chunk["filename"],
                "document_id": chunk["document_id"],
                "stored_filename": chunk["stored_filename"],
                "filetype": chunk["filetype"],
                "doc_type": chunk["doc_type"],
                "document_type": chunk["document_type"],
            },
        }
        for index, chunk in enumerate(chunks)
    ])


def search(query: str, n_results: int = 8, filter_document_type: str = None):
    if n_results <= 0:
        return []

    from llm_api_provider import embed_text

    query_embedding = [float(value) for value in embed_text(query)]
    sql = "SELECT text, embedding, metadata FROM chunks"
    parameters = ()
    if filter_document_type:
        sql += " WHERE document_type = ?"
        parameters = (filter_document_type,)

    with _connection() as connection:
        rows = connection.execute(sql, parameters).fetchall()

    matches = []
    for row in rows:
        embedding = json.loads(row["embedding"])
        if len(embedding) != len(query_embedding):
            raise ValueError("Stored and query embeddings have different dimensions.")
        distance = math.fsum(
            (stored - query_value) ** 2
            for stored, query_value in zip(embedding, query_embedding)
        )
        matches.append({
            "text": row["text"],
            "metadata": json.loads(row["metadata"]),
            "distance": distance,
        })

    matches.sort(key=lambda result: result["distance"])
    return matches[:n_results]


def list_documents():
    with _connection() as connection:
        rows = connection.execute(
            """
            SELECT document_id, metadata, COUNT(*) AS chunk_count
            FROM chunks
            GROUP BY document_id
            ORDER BY document_id
            """
        ).fetchall()

    documents = []
    for row in rows:
        metadata = json.loads(row["metadata"])
        documents.append({
            "document_id": row["document_id"],
            "filename": metadata["filename"],
            "stored_filename": metadata.get("stored_filename"),
            "document_type": metadata["document_type"],
            "filetype": metadata["filetype"],
            "chunk_count": row["chunk_count"],
        })
    return documents


def get_stats():
    with _connection() as connection:
        row = connection.execute(
            "SELECT COUNT(DISTINCT document_id), COUNT(*) FROM chunks"
        ).fetchone()
    return {"total_documents": row[0], "total_chunks": row[1]}


def delete_document(document_id: str):
    with _connection() as connection:
        connection.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))


def get_document_chunks(document_id: str):
    with _connection() as connection:
        rows = connection.execute(
            """
            SELECT id, text, metadata
            FROM chunks
            WHERE document_id = ?
            """,
            (document_id,),
        ).fetchall()

    chunks = [
        {
            "id": row["id"],
            "text": row["text"],
            "metadata": json.loads(row["metadata"]),
        }
        for row in rows
    ]
    chunks.sort(key=lambda chunk: int(chunk["id"].rsplit("_", 1)[-1]))
    return [{"text": chunk["text"], "metadata": chunk["metadata"]} for chunk in chunks]


_initialize_db()
