"""
Claude tool definitions (schemas) and the dispatcher that routes tool calls
to their implementations in agent/tools.py.
"""

import json
from agent.tools import (
    get_part_details,
    check_compatibility,
    get_installation_guide,
    troubleshoot_appliance,
    search_parts,
    get_model_info,
)

TOOLS = [
    {
        "name": "get_part_details",
        "description": "Look up a refrigerator or dishwasher part by part number (PS number or manufacturer number). Returns name, price, availability, what symptoms it fixes, and a PartSelect link.",
        "input_schema": {
            "type": "object",
            "properties": {
                "part_number": {"type": "string", "description": "e.g. PS11752778 or WPW10321304"}
            },
            "required": ["part_number"]
        }
    },
    {
        "name": "check_compatibility",
        "description": "Check if a part is compatible with an appliance model number. Returns a clear yes/no with explanation.",
        "input_schema": {
            "type": "object",
            "properties": {
                "part_number": {"type": "string", "description": "Part number e.g. PS11752778"},
                "model_number": {"type": "string", "description": "Model number e.g. WDT780SAEM1"}
            },
            "required": ["part_number", "model_number"]
        }
    },
    {
        "name": "get_installation_guide",
        "description": "Get step-by-step installation instructions for a part. Returns difficulty, time, tools needed, and numbered steps.",
        "input_schema": {
            "type": "object",
            "properties": {
                "part_number": {"type": "string", "description": "Part number e.g. PS11752778"}
            },
            "required": ["part_number"]
        }
    },
    {
        "name": "troubleshoot_appliance",
        "description": "Diagnose a refrigerator or dishwasher problem. Returns likely causes by probability, quick checks to try first, and recommended parts with prices.",
        "input_schema": {
            "type": "object",
            "properties": {
                "symptom": {"type": "string", "description": "Problem description e.g. 'ice maker not working'"},
                "appliance_type": {"type": "string", "enum": ["refrigerator", "dishwasher"]},
                "brand": {"type": "string", "description": "Brand name (optional)"},
                "model_number": {"type": "string", "description": "Model number (optional — helps narrow results)"}
            },
            "required": ["symptom", "appliance_type"]
        }
    },
    {
        "name": "search_parts",
        "description": "Search for parts by keyword, description, or symptom using semantic search (Chroma) or keyword fallback. Optionally filter by appliance category.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search term e.g. 'water inlet valve' or 'dishwasher not draining'"},
                "category": {"type": "string", "enum": ["refrigerator", "dishwasher"], "description": "Optional filter"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "get_model_info",
        "description": "Look up all parts and repair guides for a specific appliance model number.",
        "input_schema": {
            "type": "object",
            "properties": {
                "model_number": {"type": "string", "description": "Model number e.g. WDT780SAEM1"}
            },
            "required": ["model_number"]
        }
    }
]

TOOL_HANDLERS = {
    "get_part_details": get_part_details,
    "check_compatibility": check_compatibility,
    "get_installation_guide": get_installation_guide,
    "troubleshoot_appliance": troubleshoot_appliance,
    "search_parts": search_parts,
    "get_model_info": get_model_info,
}


async def dispatch_tool(tool_name: str, tool_input: dict) -> str:
    handler = TOOL_HANDLERS.get(tool_name)
    if not handler:
        return json.dumps({"error": f"Unknown tool: {tool_name}"})
    result = await handler(**tool_input)
    if isinstance(result, dict):
        result.pop("instruction_to_agent", None)
    return json.dumps(result, default=str)