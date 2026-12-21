import os
import shutil
import uuid

from exctractors import extract_file
from chunker import chunk_document
from vector_store import add_chunks, delete_document

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLE_DIR = os.path.join(BASE_DIR, "Sample_docs")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", os.path.join(BASE_DIR, "uploaded_docs"))
os.makedirs(UPLOAD_DIR, exist_ok=True)

for filename in sorted(os.listdir(SAMPLE_DIR)):
    path = os.path.join(SAMPLE_DIR, filename)
    extracted = extract_file(path)
    document_id = uuid.uuid5(uuid.NAMESPACE_URL, f"epcmind-sample:{filename}").hex
    stored_filename = f"sample_{filename}"
    shutil.copy2(path, os.path.join(UPLOAD_DIR, stored_filename))
    delete_document(document_id)
    chunks = chunk_document(
        extracted,
        document_id=document_id,
        stored_filename=stored_filename,
    )
    add_chunks(chunks)
    print(f"Ingested {len(chunks)} chunks from {filename}")

print("Done. Vector DB ready at ./vector_store.sqlite3")