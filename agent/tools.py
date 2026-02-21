"""
Tool implementations for the PartSelect agent.
Each function corresponds to one Claude tool.
"""

import re
from typing import Optional
from agent.helpers import find_part_by_number, format_part_summary, keyword_search, part_url
from agent.scraper import fetch_part_from_partselect, fetch_model_parts_from_partselect
from db.supabase import sb, PARTS, TROUBLESHOOTING_ROWS
from db.chroma import chroma_parts, chroma_guides


async def get_part_details(part_number: str) -> dict:
    part = find_part_by_number(part_number)
    if not part:
        part = fetch_part_from_partselect(part_number)
    if not part:
        return {
            "found": False,
            "part_number": part_number,
            "message": (
                f"Part {part_number} could not be found on PartSelect. "
                f"Browse directly: https://www.partselect.com/Parts/?SearchTerm={part_number}"
            )
        }
    return {
        "found": True,
        **format_part_summary(part),
        "replaces_parts": part.get("replaces_parts", [])
    }


async def check_compatibility(part_number: str, model_number: str) -> dict:
    part = find_part_by_number(part_number)
    if not part:
        return {
            "found": False,
            "message": (
                f"Part {part_number} not found locally. "
                f"Check PartSelect: https://www.partselect.com/Parts/?SearchTerm={part_number}"
            )
        }

    model_upper = model_number.strip().upper()
    compatible = [m.upper() for m in part.get("compatible_models", [])]
    is_compatible = model_upper in compatible

    result = {
        "part_number": part["part_number"],
        "part_name": part["name"],
        "model_number": model_upper,
        "compatible": is_compatible,
        "price": f"${float(part.get('price', 0)):.2f}",
        "availability": part.get("availability", ""),
        "fits_brands": part.get("fits_brands", []),
        "part_works_with": part.get("works_with", []),
        "part_url": part_url(part),
        "model_url": f"https://www.partselect.com/Models/{model_upper}/",
    }

    if is_compatible:
        result["message"] = (
            f"✅ **{part['part_number']}** ({part['name']}) IS compatible with "
            f"model **{model_upper}**. Price: **${float(part.get('price', 0)):.2f}** — {part.get('availability', '')}."
        )
    else:
        result["message"] = (
            f"⚠️ Model **{model_upper}** is not in the confirmed compatibility list for "
            f"**{part['part_number']}** ({part['name']}). "
            f"This part fits: {', '.join(part.get('fits_brands', []))}. "
            f"Verify at {part.get('url', '')} or browse your model's parts at "
            f"https://www.partselect.com/Models/{model_upper}/"
        )

    return result


async def get_installation_guide(part_number: str) -> dict:
    part = find_part_by_number(part_number)
    if not part:
        return {
            "found": False,
            "message": f"Part {part_number} not found. Search: https://www.partselect.com/Parts/?SearchTerm={part_number}"
        }
    return {
        "found": True,
        "part_number": part["part_number"],
        "part_name": part["name"],
        "price": f"${float(part.get('price', 0)):.2f}",
        "availability": part.get("availability", ""),
        "installation_difficulty": part.get("installation_difficulty", "Moderate"),
        "installation_time": part.get("installation_time", "Varies"),
        "tools_required": part.get("tools_required", []),
        "installation_steps": part.get("installation_steps", []),
        "fixes_symptoms": part.get("fixes_symptoms", []),
        "replaces_parts": part.get("replaces_parts", []),
        "part_url": part_url(part),
        "safety_note": "Always unplug the appliance or turn off the circuit breaker before beginning any repair."
    }


async def troubleshoot_appliance(
    symptom: str,
    appliance_type: str,
    brand: str = None,
    model_number: str = None
) -> dict:
    appliance_key = appliance_type.lower()

    # Chroma semantic search for repair guides
    if chroma_guides:
        query = f"{appliance_type} {symptom}"
        results = chroma_guides.query(query_texts=[query], n_results=3)
        semantic_guides = [
            {
                "title": meta.get("title", ""),
                "url": part_url(meta),
                "appliance_type": meta.get("appliance_type", ""),
                "symptom": meta.get("symptom", ""),
                "excerpt": doc[:300]
            }
            for doc, meta in zip(results["documents"][0], results["metadatas"][0])
        ]
    else:
        semantic_guides = []

    # Supabase troubleshooting lookup — best keyword match
    symptom_lower = symptom.lower()
    best_row, best_score = None, 0
    for row in TROUBLESHOOTING_ROWS:
        if row.get("appliance_type", "").lower() != appliance_key:
            continue
        key = row.get("symptom_key", "")
        score = sum(1 for word in key.split() if word in symptom_lower)
        if score > best_score:
            best_score, best_row = score, row

    causes_with_parts = []
    quick_checks = []
    repair_guide_url = f"https://www.partselect.com/Repair/{appliance_type.capitalize()}/"

    if best_row and best_score > 0:
        quick_checks = best_row.get("quick_checks", [])
        repair_guide_url = best_row.get("repair_guide_url", repair_guide_url)

        for cause in (best_row.get("causes") or []):
            entry = {
                "cause": cause["cause"],
                "probability": cause["probability"],
                "quick_fix": cause.get("quick_fix", False)
            }
            if cause.get("part_number"):
                part = find_part_by_number(cause["part_number"])
                if part:
                    entry.update({
                        "part_number": part["part_number"],
                        "part_name": part["name"],
                        "price": f"${float(part.get('price', 0)):.2f}",
                        "availability": part.get("availability", ""),
                        "part_url": part_url(part)
                    })
            causes_with_parts.append(entry)

    # Cross-reference confirmed compatibility with user's model
    if model_number:
        model_upper = model_number.strip().upper()
        for cause in causes_with_parts:
            pn = cause.get("part_number")
            if pn:
                part = find_part_by_number(pn)
                if part:
                    compatible_models = [m.upper() for m in part.get("compatible_models", [])]
                    cause["confirmed_compatible_with_model"] = model_upper in compatible_models

    return {
        "symptom": symptom,
        "appliance_type": appliance_type,
        "brand": brand,
        "model_number": model_number,
        "likely_causes": causes_with_parts,
        "quick_checks": quick_checks,
        "repair_guide_url": repair_guide_url,
        "semantic_repair_guides": semantic_guides,
        "model_parts_url": (
            f"https://www.partselect.com/Models/{model_number.upper()}/"
            if model_number else None
        ),
        "instruction_to_agent": (
            f"Cross-reference these causes with get_model_info('{model_number}') to find "
            f"which parts are confirmed compatible with the user's exact model."
            if model_number else None
        )
    }


async def search_parts(query: str, category: str = None) -> dict:
    if chroma_parts:
        chroma_query = query if not category else f"{category} {query}"
        where_filter = {"category": category} if category else None
        results = chroma_parts.query(
            query_texts=[chroma_query],
            n_results=5,
            where=where_filter
        )
        parts_found = []
        for metadata in results["metadatas"][0]:
            pn = metadata.get("part_number", "")
            part = find_part_by_number(pn)
            if part:
                parts_found.append(format_part_summary(part))
            else:
                parts_found.append({
                    "part_number": pn,
                    "name": metadata.get("name", ""),
                    "price": metadata.get("price", ""),
                    "availability": metadata.get("availability", ""),
                    "url": part_url(metadata),
                    "category": metadata.get("category", "")
                })
        return {
            "query": query,
            "search_type": "semantic (Chroma)",
            "result_count": len(parts_found),
            "results": parts_found
        }
    else:
        results = keyword_search(query, category)
        if not results:
            return {
                "query": query,
                "search_type": "keyword",
                "results": [],
                "message": (
                    f"No parts found for '{query}'. "
                    f"Try PartSelect directly: "
                    f"https://www.partselect.com/Parts/?SearchTerm={query.replace(' ', '+')}"
                )
            }
        return {
            "query": query,
            "search_type": "keyword",
            "result_count": len(results),
            "results": [format_part_summary(p) for p in results]
        }


async def get_model_info(model_number: str) -> dict:
    model_upper = model_number.strip().upper()
    compatible = [
        p for p in PARTS
        if model_upper in [m.upper() for m in p.get("compatible_models", [])]
    ]

    if not compatible:
        print(f"🌐 Model {model_upper} not in Supabase — fetching from PartSelect...")
        fetched_pns = fetch_model_parts_from_partselect(model_upper)
        for pn in fetched_pns:
            part = find_part_by_number(pn)
            if not part:
                part = fetch_part_from_partselect(pn)
            if part:
                models = part.get("compatible_models", [])
                if model_upper not in [m.upper() for m in models]:
                    models.append(model_upper)
                    part["compatible_models"] = models
                    try:
                        sb.table("parts").update({"compatible_models": models}).eq("part_number", part["part_number"]).execute()
                    except:
                        pass
                compatible.append(part)

    if not compatible:
        return {
            "model_number": model_upper,
            "found": False,
            "message": (
                f"Model {model_upper} is not in our database and could not be fetched from PartSelect. "
                f"Do not invent parts or data. Direct the user to: "
                f"https://www.partselect.com/Models/{model_upper}/ to browse real parts."
            ),
            "model_url": f"https://www.partselect.com/Models/{model_upper}/",
        }

    return {
        "model_number": model_upper,
        "found": True,
        "model_url": f"https://www.partselect.com/Models/{model_upper}/",
        "compatible_parts_in_database": [format_part_summary(p) for p in compatible],
        "compatible_part_count": len(compatible),
        "all_parts_url": f"https://www.partselect.com/Models/{model_upper}/",
        "repair_guide_url": "https://www.partselect.com/Repair/"
    }