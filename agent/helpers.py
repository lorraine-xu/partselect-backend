"""
Shared helper functions for part lookups, formatting, and search.
"""

import re
from typing import Optional


def build_partselect_url(part_number: str, brand: str, mfr_part_number: str, name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9 ]", "", name or "")
    hyphenated = "-".join(clean.split())
    return f"https://www.partselect.com/{part_number}-{brand}-{mfr_part_number}-{hyphenated}.htm"


def part_url(part: dict) -> str:
    return build_partselect_url(
        part.get("part_number", ""),
        part.get("brand", "Whirlpool"),
        part.get("manufacturer_part_number", ""),
        part.get("name", "")
    )


def find_part_by_number(part_number: str) -> Optional[dict]:
    from db.supabase import PARTS
    pn = part_number.strip().upper()
    for part in PARTS:
        if part["part_number"].upper() == pn:
            return part
        if part.get("manufacturer_part_number", "").upper() == pn:
            return part
        if pn in [r.upper() for r in part.get("replaces_parts", [])]:
            return part
    return None


def format_part_summary(part: dict) -> dict:
    return {
        "part_number": part["part_number"],
        "manufacturer_part_number": part.get("manufacturer_part_number", ""),
        "name": part["name"],
        "brand": part.get("brand", ""),
        "fits_brands": part.get("fits_brands", []),
        "price": f"${float(part.get('price', 0)):.2f}",
        "availability": part.get("availability", ""),
        "category": part.get("category", ""),
        "description": part.get("description", ""),
        "fixes_symptoms": part.get("fixes_symptoms", []),
        "rating": part.get("rating"),
        "review_count": part.get("review_count"),
        "installation_difficulty": part.get("installation_difficulty", ""),
        "installation_time": part.get("installation_time", ""),
        "url": part_url(part),
    }


def keyword_search(query: str, category: str = None) -> list[dict]:
    from db.supabase import PARTS
    keywords = [w for w in re.split(r"\W+", query.lower()) if len(w) > 2]
    scored = []
    for part in PARTS:
        if category and part.get("category") != category:
            continue
        blob = " ".join([
            part.get("name", ""),
            part.get("description", ""),
            part.get("part_number", ""),
            " ".join(part.get("fixes_symptoms", [])),
            part.get("part_type", "")
        ]).lower()
        score = sum(2 if kw in part.get("name", "").lower() else 1
                    for kw in keywords if kw in blob)
        if score > 0:
            scored.append((score, part))
    scored.sort(key=lambda x: -x[0])
    return [p for _, p in scored[:5]]