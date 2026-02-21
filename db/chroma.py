from pathlib import Path

CHROMA_DIR = str(Path(__file__).parent.parent / "chroma_db")
chroma_parts = None
chroma_guides = None

try:
    import chromadb
    from chromadb.utils import embedding_functions

    _chroma_client = chromadb.PersistentClient(path=CHROMA_DIR)
    _embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="all-MiniLM-L6-v2"
    )
    chroma_parts = _chroma_client.get_collection(
        name="parts", embedding_function=_embedding_fn
    )
    chroma_guides = _chroma_client.get_collection(
        name="repair_guides", embedding_function=_embedding_fn
    )
    print(f"✅ Chroma loaded: {chroma_parts.count()} parts, {chroma_guides.count()} guides")
except Exception as e:
    print(f"⚠️  Chroma not available ({e}). Using keyword fallback only.")
    print("   Run scripts/setup_vectordb.py to enable semantic search.")