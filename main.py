"""
PartSelect Chat Agent — FastAPI Backend
=======================================
Entry point. All business logic lives in agent/ and db/.

Run with:
    uvicorn main:app --reload
"""

from dotenv import load_dotenv
load_dotenv()

import os
import json
import re
import base64
from typing import Optional

from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import anthropic

from agent.prompt import SYSTEM_PROMPT
from agent.classifier import classify_intent, extract_context
from agent.tool_definitions import TOOLS, dispatch_tool
from db.supabase import PARTS, TROUBLESHOOTING_ROWS

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = FastAPI(title="PartSelect Chat Agent", version="5.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: list[Message]
    session_id: Optional[str] = None

class ChatResponse(BaseModel):
    role: str
    content: str

class FollowupRequest(BaseModel):
    messages: list[Message]

class FollowupResponse(BaseModel):
    suggestions: list[str]

# ---------------------------------------------------------------------------
# Message sanitizer
# ---------------------------------------------------------------------------

def sanitize_messages(raw_messages: list) -> list:
    """
    Prepare messages for the Anthropic API:
    - Strip leading assistant messages (API requires user message first)
    - Merge consecutive same-role messages
    """
    messages = [{"role": m.role, "content": m.content} for m in raw_messages]

    while messages and messages[0]["role"] == "assistant":
        messages = messages[1:]

    merged = []
    for msg in messages:
        if merged and merged[-1]["role"] == msg["role"]:
            merged[-1]["content"] += "\n" + msg["content"]
        else:
            merged.append(msg)

    return merged

# ---------------------------------------------------------------------------
# Chat endpoint
# ---------------------------------------------------------------------------

@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    messages = sanitize_messages(request.messages)

    last_user_msg = next(
        (m["content"] for m in reversed(messages) if m["role"] == "user" and isinstance(m.get("content"), str)),
        ""
    )

    history_context = extract_context(messages, current_message=last_user_msg)
    forced_calls = classify_intent(last_user_msg, history_context)
    pre_tool_results = []

    for tool_name, tool_input in forced_calls:
        print(f"⚡ PRE-CALL {tool_name}({json.dumps(tool_input)})")
        result = await dispatch_tool(tool_name, tool_input)
        print(f"   → {result[:200]}")
        pre_tool_results.append(f"[{tool_name} result]: {result}")

    runtime_system = SYSTEM_PROMPT
    if pre_tool_results:
        runtime_system += (
            "\n\n== TOOL RESULTS FOR THIS QUERY (already fetched) ==\n"
            + "\n".join(pre_tool_results)
            + "\n\nUse the above data to answer the user. "
            "Do not call these same tools again — the data is already here. "
            "You may call additional tools if you need more specific info."
        )

    for iteration in range(10):
        tool_choice = {"type": "any"} if (iteration == 0 and not pre_tool_results) else {"type": "auto"}

        response = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=4096,
            system=runtime_system,
            tools=TOOLS,
            tool_choice=tool_choice,
            messages=messages
        )

        if response.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    print(f"🔧 {block.name}({json.dumps(block.input)})")
                    result_content = await dispatch_tool(block.name, block.input)
                    print(f"   → {result_content[:200]}")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result_content
                    })
            messages.append({"role": "user", "content": tool_results})

        elif response.stop_reason == "end_turn":
            text = "".join(b.text for b in response.content if hasattr(b, "text"))
            return ChatResponse(role="assistant", content=text)

        else:
            raise HTTPException(status_code=500, detail=f"Unexpected stop reason: {response.stop_reason}")

    raise HTTPException(status_code=500, detail="Max tool iterations reached")

# ---------------------------------------------------------------------------
# Follow-up suggestions endpoint
# ---------------------------------------------------------------------------

@app.post("/followups", response_model=FollowupResponse)
async def get_followups(request: FollowupRequest):
    try:
        msgs = [{"role": m.role, "content": m.content} for m in request.messages]
        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=200,
            system=(
                "You generate short follow-up question suggestions for a parts assistant chatbot. "
                "Return ONLY a valid JSON array of exactly 3 short strings (under 8 words each). "
                "Make them specific to what was just discussed. No explanation, no markdown."
            ),
            messages=msgs + [{"role": "user", "content": "Suggest 3 follow-up questions the user might ask next."}]
        )
        text = response.content[0].text.strip()
        clean = text.replace("```json", "").replace("```", "").strip()
        suggestions = json.loads(clean)
        if isinstance(suggestions, list):
            return FollowupResponse(suggestions=suggestions[:3])
    except Exception as e:
        print(f"Followup error: {e}")
    return FollowupResponse(suggestions=[])

# ---------------------------------------------------------------------------
# File/image upload endpoint
# ---------------------------------------------------------------------------

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}

@app.post("/chat-with-file", response_model=ChatResponse)
async def chat_with_file(
    message: str = Form(...),
    file: UploadFile = File(...),
    history: str = Form(default="[]"),
):
    try:
        file_bytes = await file.read()
        content_type = file.content_type or ""
        b64 = base64.standard_b64encode(file_bytes).decode("utf-8")

        if content_type in ALLOWED_IMAGE_TYPES:
            file_block = {
                "type": "image",
                "source": {"type": "base64", "media_type": content_type, "data": b64}
            }
        elif content_type == "application/pdf":
            file_block = {
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": b64}
            }
        elif content_type == "text/plain":
            text_content = file_bytes.decode("utf-8", errors="replace")
            file_block = {"type": "text", "text": f"[Attached file: {file.filename}]\n{text_content}"}
        else:
            return ChatResponse(
                role="assistant",
                content=f"Sorry, I can't process `{content_type}` files. Please upload an image (JPEG, PNG, WebP), PDF, or text file."
            )

        try:
            prev_messages = json.loads(history)
        except:
            prev_messages = []

        msgs = prev_messages + [{"role": "user", "content": [
            file_block,
            {"type": "text", "text": message or "What do you see in this file?"}
        ]}]

        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            messages=msgs
        )
        return ChatResponse(role="assistant", content=response.content[0].text)

    except Exception as e:
        print(f"File upload error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    from db.chroma import chroma_parts
    return {
        "status": "ok",
        "database": "supabase",
        "parts_loaded": len(PARTS),
        "troubleshooting_entries": len(TROUBLESHOOTING_ROWS),
        "chroma": "enabled" if chroma_parts else "disabled (run scripts/setup_vectordb.py)",
        "version": "5.0"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)