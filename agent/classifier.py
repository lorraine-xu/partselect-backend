"""
Pre-classifier that determines which tool(s) to force-call before Claude responds.
This reduces latency by pre-fetching data Claude will need.
"""

import re


def extract_context(messages: list, current_message: str = "") -> dict:
    """Scan full conversation history + current message for model/part numbers."""
    model_pattern = re.compile(r'\b([A-Z]{2,4}\d{3,}[A-Z0-9]*)\b')
    part_pattern = re.compile(r'\b(PS\d{6,})\b', re.IGNORECASE)

    model_numbers, part_numbers = [], []

    for msg in messages:
        text = msg.get("content", "") if isinstance(msg.get("content"), str) else ""
        model_numbers += model_pattern.findall(text)
        part_numbers += part_pattern.findall(text.upper())

    model_numbers += model_pattern.findall(current_message)
    part_numbers += part_pattern.findall(current_message.upper())

    return {
        "model_number": model_numbers[-1] if model_numbers else None,
        "part_number": part_numbers[-1] if part_numbers else None,
    }


def classify_intent(last_message: str, history_context: dict) -> list[tuple]:
    """
    Classify user intent and return list of (tool_name, tool_input) tuples to pre-call.
    """
    text = last_message.lower()
    model = history_context.get("model_number")
    part = history_context.get("part_number")

    symptom_keywords = [
        "not working", "broken", "stopped", "won't", "doesn't", "isn't",
        "leaking", "noisy", "warm", "cold", "freeze", "drain", "ice", "water",
        "loud", "won't start", "not cleaning", "not cooling", "not draining",
        "smell", "error", "blinking", "rattling", "humming", "clicking"
    ]
    install_keywords = [
        "install", "replace", "how hard", "how do i", "difficulty",
        "steps", "instructions", "diy", "never done", "first time", "beginner"
    ]
    price_keywords = [
        "price", "cost", "how much", "available", "availability", "buy",
        "order", "stock", "expensive"
    ]

    part_in_message = re.search(r'(PS\d{6,})', last_message, re.IGNORECASE)
    current_part = part_in_message.group(1).upper() if part_in_message else part

    model_in_message = re.search(r'([A-Z]{2,4}\d{3,}[A-Z0-9]*)', last_message)
    current_model = model_in_message.group(1) if model_in_message else model

    appliance = "dishwasher" if any(w in text for w in ["dishwasher", "dishes", "wash"]) else "refrigerator"

    is_symptom = any(kw in text for kw in symptom_keywords)
    is_install = any(kw in text for kw in install_keywords)
    is_price = any(kw in text for kw in price_keywords)

    forced_calls = []

    if is_symptom and not is_install and not is_price:
        forced_calls.append(("troubleshoot_appliance", {
            "symptom": last_message.strip(),
            "appliance_type": appliance,
            **({"model_number": current_model} if current_model else {})
        }))
        if current_model:
            forced_calls.append(("get_model_info", {"model_number": current_model}))

    elif is_install and current_part:
        forced_calls.append(("get_installation_guide", {"part_number": current_part}))

    elif is_price and current_part:
        forced_calls.append(("get_part_details", {"part_number": current_part}))

    elif current_part and not is_symptom:
        forced_calls.append(("get_part_details", {"part_number": current_part}))

    elif current_model and not is_symptom:
        forced_calls.append(("get_model_info", {"model_number": current_model}))

    return forced_calls