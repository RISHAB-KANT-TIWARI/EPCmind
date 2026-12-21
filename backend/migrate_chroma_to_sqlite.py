import os

from vector_store import import_vectors


CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma_db")
COLLECTION_NAME = "epc_documents"
BATCH_SIZE = 500


def migrate_collection(collection, batch_size=BATCH_SIZE):
    total = collection.count()
    migrated = 0

    for offset in range(0, total, batch_size):
        batch = collection.get(
            offset=offset,
            limit=min(batch_size, total - offset),
            include=["documents", "metadatas", "embeddings"],
        )
        records = []
        for index, chunk_id in enumerate(batch["ids"]):
            embedding = batch["embeddings"][index]
            if embedding is None:
                raise ValueError(f"ChromaDB chunk {chunk_id} has no embedding; migration stopped.")
            records.append({
                "id": chunk_id,
                "text": batch["documents"][index],
                "embedding": [float(value) for value in embedding],
                "metadata": batch["metadatas"][index],
            })

        import_vectors(records)
        migrated += len(records)

    return migrated, total


def main():
    import chromadb

    client = chromadb.PersistentClient(path=CHROMA_PATH)
    collection_names = [
        collection if isinstance(collection, str) else collection.name
        for collection in client.list_collections()
    ]
    if COLLECTION_NAME not in collection_names:
        print(f"No {COLLECTION_NAME} collection found at {CHROMA_PATH}; nothing to migrate.")
        return

    collection = client.get_collection(name=COLLECTION_NAME)
    migrated, total = migrate_collection(collection)
    print(f"Migrated {migrated} of {total} chunks from {CHROMA_PATH}.")
    print("The original ChromaDB files were not changed.")


if __name__ == "__main__":
    main()
