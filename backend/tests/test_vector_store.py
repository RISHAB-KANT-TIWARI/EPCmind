import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

_DATABASE_DIR = tempfile.TemporaryDirectory(prefix="epcmind-vector-store-")
os.environ["VECTOR_DB_PATH"] = os.path.join(_DATABASE_DIR.name, "test.sqlite3")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import vector_store
from migrate_chroma_to_sqlite import migrate_collection


def embedding_module():
    module = types.ModuleType("llm_api_provider")
    vectors = {
        "far": [2.0, 0.0],
        "near": [0.1, 0.0],
        "email": [0.2, 0.0],
    }
    module.embed_text = lambda _text: [0.0, 0.0]
    module.embed_text_batch = lambda texts: [vectors[text] for text in texts]
    return module


def make_chunk(chunk_id, document_id, text, document_type="PDF"):
    return {
        "chunk_id": chunk_id,
        "text": text,
        "filename": f"{document_id}.pdf",
        "document_id": document_id,
        "stored_filename": f"{document_id}.pdf",
        "filetype": ".pdf",
        "doc_type": "unstructured",
        "document_type": document_type,
    }


class VectorStoreTests(unittest.TestCase):
    def setUp(self):
        with vector_store._connection() as connection:
            connection.execute("DELETE FROM chunks")

    def test_add_search_filter_document_listing_and_delete(self):
        with patch.dict(sys.modules, {"llm_api_provider": embedding_module()}):
            vector_store.add_chunks([
                make_chunk("doc-a_1", "doc-a", "far"),
                make_chunk("doc-a_0", "doc-a", "near"),
                make_chunk("email_0", "email", "email", "Email"),
            ])
            results = vector_store.search("query", n_results=2)
            email_results = vector_store.search(
                "query",
                filter_document_type="Email",
            )

        self.assertEqual([result["text"] for result in results], ["near", "email"])
        self.assertEqual(email_results[0]["metadata"]["document_type"], "Email")
        self.assertEqual(
            [chunk["text"] for chunk in vector_store.get_document_chunks("doc-a")],
            ["near", "far"],
        )
        self.assertEqual(vector_store.get_stats(), {"total_documents": 2, "total_chunks": 3})

        vector_store.delete_document("doc-a")
        self.assertEqual(vector_store.get_stats(), {"total_documents": 1, "total_chunks": 1})
        self.assertEqual([doc["document_id"] for doc in vector_store.list_documents()], ["email"])

    def test_import_vectors_preserves_existing_embeddings(self):
        vector_store.import_vectors([{
            "id": "migrated_0",
            "text": "old chunk",
            "embedding": [0.5, 0.0],
            "metadata": {
                "filename": "old.pdf",
                "document_id": "migrated",
                "stored_filename": "old.pdf",
                "filetype": ".pdf",
                "doc_type": "unstructured",
                "document_type": "PDF",
            },
        }])

        with patch.dict(sys.modules, {"llm_api_provider": embedding_module()}):
            results = vector_store.search("query")

        self.assertEqual(results[0]["text"], "old chunk")
        self.assertEqual(results[0]["distance"], 0.25)

    def test_chroma_migration_imports_all_batches(self):
        class FakeCollection:
            records = [
                {
                    "id": "migrated_0",
                    "text": "first",
                    "embedding": [0.0, 0.0],
                    "metadata": {
                        "filename": "old.pdf",
                        "document_id": "migrated",
                        "stored_filename": "old.pdf",
                        "filetype": ".pdf",
                        "doc_type": "unstructured",
                        "document_type": "PDF",
                    },
                },
                {
                    "id": "migrated_1",
                    "text": "second",
                    "embedding": [0.5, 0.0],
                    "metadata": {
                        "filename": "old.pdf",
                        "document_id": "migrated",
                        "stored_filename": "old.pdf",
                        "filetype": ".pdf",
                        "doc_type": "unstructured",
                        "document_type": "PDF",
                    },
                },
            ]

            def count(self):
                return len(self.records)

            def get(self, offset, limit, include):
                page = self.records[offset:offset + limit]
                return {
                    "ids": [record["id"] for record in page],
                    "documents": [record["text"] for record in page],
                    "metadatas": [record["metadata"] for record in page],
                    "embeddings": [record["embedding"] for record in page],
                }

        migrated, total = migrate_collection(FakeCollection(), batch_size=1)

        self.assertEqual((migrated, total), (2, 2))
        self.assertEqual(
            [chunk["text"] for chunk in vector_store.get_document_chunks("migrated")],
            ["first", "second"],
        )


if __name__ == "__main__":
    unittest.main()
