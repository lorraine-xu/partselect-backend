"""
Chroma Vector Database Setup
=============================
Embeds parts and repair guides into a local Chroma vector DB
for semantic search. Run this after scraper.py.

Usage:
    pip install chromadb anthropic python-dotenv
    python setup_vectordb.py

This creates a local ./chroma_db folder that the main API uses.
"""

import os
import json
import re
from pathlib import Path
from dotenv import load_dotenv
import chromadb
from chromadb.utils import embedding_functions
import anthropic

load_dotenv()

DATA_FILE = Path(__file__).parent / "parts_data.json"
CHROMA_DIR = str(Path(__file__).parent / "chroma_db")

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))


def get_embedding(text: str) -> list[float]:
    """Get an embedding vector using Anthropic's voyage-3 model via the embeddings API."""
    # Anthropic uses the voyage embeddings endpoint
    response = client.post(
        "/v1/embeddings",
        body={"model": "voyage-3", "input": [text]},
        cast_to=object
    )
    return response["data"][0]["embedding"]


def part_to_document(part: dict) -> tuple[str, dict]:
    """Convert a part dict into a searchable text document + metadata."""
    text = f"""
Part: {part.get('name', '')}
Part Number: {part.get('part_number', '')}
Manufacturer Part: {part.get('manufacturer_part_number', '')}
Brand: {part.get('brand', '')}
Type: {part.get('part_type', '')}
Category: {part.get('category', '')}
Price: ${part.get('price', 0):.2f}
Availability: {part.get('availability', '')}
Description: {part.get('description', '')}
Fixes: {', '.join(part.get('fixes_symptoms', []))}
Works with: {', '.join(part.get('works_with', []))}
Installation difficulty: {part.get('installation_difficulty', '')}
Installation time: {part.get('installation_time', '')}
""".strip()

    metadata = {
        "part_number": part.get("part_number", ""),
        "name": part.get("name", ""),
        "category": part.get("category", ""),
        "price": str(part.get("price", 0)),
        "availability": part.get("availability", ""),
        "url": part.get("url", ""),
        "type": "part"
    }

    return text, metadata


def repair_guide_to_document(guide: dict) -> tuple[str, dict]:
    """Convert a repair guide into a searchable document."""
    text = f"""
Repair Guide: {guide.get('title', '')}
Appliance: {guide.get('appliance_type', '')}
Problem: {guide.get('symptom_slug', '')}
Content: {guide.get('content', '')[:1000]}
Related parts: {', '.join(p.get('part_number', '') for p in guide.get('mentioned_parts', []))}
""".strip()

    metadata = {
        "title": guide.get("title", ""),
        "appliance_type": guide.get("appliance_type", ""),
        "symptom": guide.get("symptom_slug", ""),
        "url": guide.get("url", ""),
        "type": "repair_guide"
    }

    return text, metadata


def setup_chroma():
    print("=" * 60)
    print("Setting up Chroma Vector Database")
    print("=" * 60)

    # Load scraped data
    if not DATA_FILE.exists():
        print(f"❌ {DATA_FILE} not found. Run scraper.py first.")
        return

    with open(DATA_FILE) as f:
        data = json.load(f)

    parts = data.get("parts", [])
    guides = data.get("repair_guides", [])
    print(f"\nLoaded {len(parts)} parts and {len(guides)} repair guides")

    # Initialize Chroma with persistent storage
    chroma_client = chromadb.PersistentClient(path=CHROMA_DIR)

    # Use a sentence-transformer model for embeddings (runs locally, no API cost)
    # This is the recommended approach for a case study — fast and free
    embedding_fn = embedding_functions.DefaultEmbeddingFunction()

    # Create or get collections
    parts_collection = chroma_client.get_or_create_collection(
        name="parts",
        embedding_function=embedding_fn,
        metadata={"hnsw:space": "cosine"}
    )

    guides_collection = chroma_client.get_or_create_collection(
        name="repair_guides",
        embedding_function=embedding_fn,
        metadata={"hnsw:space": "cosine"}
    )

    # Index parts
    print(f"\n📦 Indexing {len(parts)} parts into Chroma...")
    for part in parts:
        pn = part.get("part_number", "")
        if not pn:
            continue

        text, metadata = part_to_document(part)

        # Check if already indexed
        existing = parts_collection.get(ids=[pn])
        if existing["ids"]:
            print(f"  ⏭ Already indexed: {pn}")
            continue

        parts_collection.add(
            ids=[pn],
            documents=[text],
            metadatas=[metadata]
        )
        print(f"  ✅ Indexed: {pn} — {part.get('name', '')}")

    # Index repair guides
    print(f"\n🔧 Indexing {len(guides)} repair guides...")
    for i, guide in enumerate(guides):
        guide_id = f"guide_{i}_{guide.get('appliance_type', '')}_{guide.get('symptom_slug', '').replace(' ', '_')}"
        text, metadata = repair_guide_to_document(guide)

        existing = guides_collection.get(ids=[guide_id])
        if existing["ids"]:
            print(f"  ⏭ Already indexed: {guide.get('title', '')}")
            continue

        guides_collection.add(
            ids=[guide_id],
            documents=[text],
            metadatas=[metadata]
        )
        print(f"  ✅ Indexed guide: {guide.get('title', '')}")

    print(f"\n✅ Chroma DB ready at {CHROMA_DIR}")
    print(f"   Parts collection: {parts_collection.count()} documents")
    print(f"   Guides collection: {guides_collection.count()} documents")
    print("\nNext step: run `uvicorn main:app --reload`")


if __name__ == "__main__":
    setup_chroma()