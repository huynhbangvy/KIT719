# rag_pipeline.py
from sentence_transformers import SentenceTransformer
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
import chromadb
from PyPDF2 import PdfReader
import os

DB_DIR = "data/vector_db"
PDF_PATH = "data/sources/OSCA_27_ICT.pdf"
COLLECTION = "osca_ict"

def load_pages(pdf_path):
    reader = PdfReader(pdf_path)
    pages = [p.extract_text() or "" for p in reader.pages]
    pages = [p.strip() for p in pages if p.strip()]
    print(f"Loaded {len(pages)} pages from PDF.")
    return pages

def build_collection(pages):
    os.makedirs(DB_DIR, exist_ok=True)
    emb_fn = SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
    client = chromadb.PersistentClient(path=DB_DIR)
    try:
        client.delete_collection(COLLECTION)
    except:
        pass
    col = client.create_collection(name=COLLECTION, embedding_function=emb_fn)

    ids = [f"page_{i+1}" for i in range(len(pages))]
    col.add(documents=pages, ids=ids, metadatas=[{"page": i+1} for i in range(len(pages))])
    print(f"Stored {len(pages)} chunks in '{COLLECTION}' at {DB_DIR}")
    return col

if __name__ == "__main__":
    if not os.path.exists(PDF_PATH):
        print("PDF not found. Please place it in data/sources/OSCA_27_ICT.pdf")
    else:
        pages = load_pages(PDF_PATH)
        build_collection(pages)
        print("Embedding complete! Your RAG database is ready.")

