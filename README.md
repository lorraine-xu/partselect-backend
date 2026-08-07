# PartSelect Chat Agent — Backend

A conversational AI agent for diagnosing refrigerator and dishwasher problems and recommending genuine OEM parts from PartSelect.com. Built with FastAPI + Claude (Anthropic) + Supabase.

### Project Links

[🎥 Video Demo](https://www.loom.com/share/152bfad507e3480bb68376954f37a959) · [💻 Frontend Repository](https://github.com/lorraine-xu/partselect-frontend)

---

## Architecture Overview

```
case-study-backend/
├── main.py                   ← FastAPI app + HTTP endpoints
├── agent/
│   ├── classifier.py         ← Pre-classifier: intent detection + context extraction
│   ├── helpers.py            ← Part lookup, formatting, keyword search
│   ├── prompt.py             ← Claude system prompt
│   ├── scraper.py            ← On-demand PartSelect live fetcher
│   ├── tool_definitions.py   ← Claude tool schemas + dispatcher
│   └── tools.py              ← Tool implementations
├── db/
│   ├── supabase.py           ← Supabase client + in-memory PARTS/TROUBLESHOOTING cache
│   └── chroma.py             ← Chroma vector DB (semantic search)
├── scripts/                  ← One-off setup scripts (not part of the running app)
│   ├── setup_supabase.py     ← Creates tables + seeds verified parts data
│   ├── setup_vectordb.py     ← Populates Chroma with embeddings
│   ├── force_reseed.py       ← Hard-resets Supabase and reseeds from scratch
│   └── fix_repair_urls.py    ← Patches repair guide URLs in Supabase
└── chroma_db/                ← Persisted Chroma vector index
```

---

## Key Design Decisions

### 1. Pre-classifier for Zero-Latency Tool Routing

Rather than letting Claude decide which tool to call (which adds a full LLM round-trip before any data is fetched), a lightweight rule-based pre-classifier (`agent/classifier.py`) runs synchronously before the Claude call. It extracts model/part numbers from the message and history, classifies intent (troubleshoot / install / price lookup / compatibility), and pre-fetches the relevant data. The results are injected into the system prompt as context, so Claude's first response is already data-backed.

This cuts response time significantly for the common case where intent is unambiguous.

### 2. On-Demand PartSelect Fetching + Supabase Caching

The agent is not limited to pre-seeded models. When a user mentions a model number not in the database, `agent/scraper.py` automatically:
1. Scrapes the PartSelect model page (via ScraperAPI with `render=true` for JS-rendered content)
2. Discovers compatible PS part numbers
3. Fetches each part page individually for name, price, availability, rating, and symptoms
4. Caches everything in Supabase so subsequent requests for the same model are instant

This means the agent handles any Whirlpool refrigerator or dishwasher model on PartSelect, not just the two demo models — and gets smarter with use.

### 3. Verified Seed Data

The 7 parts in the initial Supabase seed are not invented. Each PS number was verified by running `discover_parts.py` against real PartSelect model pages and cross-referencing part types. Prices were scraped with `render=true` (required because PartSelect loads prices via JavaScript). The seed gives the demo instant, high-quality responses for the two showcase models (WRS325SDHZ, WDT780SAEM1) without live scraping latency.

### 4. Anti-Hallucination by Design

Several layers prevent the agent from inventing data:
- `get_model_info()` returns `"found": false` with an explicit instruction not to invent parts when a model cannot be fetched
- The system prompt has a dedicated CRITICAL section that explicitly forbids recommending parts when `found: false` is returned
- The pre-classifier injects `instruction_to_agent` fields into tool results directing Claude to cross-reference model compatibility before presenting any part
- URL construction is always derived from part data fields — never stored or hardcoded — preventing stale/wrong links
- The tool dispatcher strips internal `instruction_to_agent` fields before returning results to Claude's context

### 5. Hybrid Search

Two search layers work in tandem:
- **Chroma (semantic)**: Embedding-based similarity search over part descriptions and repair guides. Handles natural language queries like "my fridge sounds like it's grinding" even without exact keyword matches.
- **Keyword fallback**: Scored keyword search over the in-memory PARTS cache. Used when Chroma is unavailable or returns no results.

### 6. Layered Troubleshooting

`troubleshoot_appliance()` combines three sources: a structured Supabase troubleshooting table (curated symptom → causes → parts mappings), the Chroma semantic index (repair guide excerpts), and live model compatibility cross-referencing. Causes are ranked by probability, free quick-checks are always presented first, and each part recommendation includes a verified PartSelect URL.

### 7. Multi-Modal File Handling

The `/chat-with-file` endpoint accepts images (JPEG, PNG, WebP, GIF), PDFs, and text files. Images are sent to Claude as base64 image blocks with an explicit instruction to scan for model numbers, part numbers, and error codes before doing anything else. Images are stored as base64 data URLs (not blob URLs) in the frontend so they survive page reloads.

---

## Data Workflow

```
PartSelect.com model pages
        ↓  discover_parts.py (ScraperAPI)
  Verified PS numbers
        ↓  scrape_real_prices.py (ScraperAPI + render=true)
  Real prices + names
        ↓  scripts/setup_supabase.py
  Supabase: parts table (7 verified rows)
  Supabase: troubleshooting table (6 symptom rows)
        ↓  main.py startup
  In-memory PARTS + TROUBLESHOOTING_ROWS cache
        ↓  Any unknown model at runtime
  agent/scraper.py → PartSelect live → Supabase (auto-cached)
        ↓
  Claude tool calls → formatted response
```

---

## Quick Start

### Prerequisites
- Python 3.10+
- Supabase project (free tier works)
- Anthropic API key
- ScraperAPI key (for live part fetching)

### Setup

```bash
cd case-study-backend
pip install -r requirements.txt
```

Create `.env`:
```
ANTHROPIC_API_KEY=sk-ant-...
SUPABASE_URL=https://xxxx.supabase.co
SUPABASE_KEY=your_service_role_key
SCRAPERAPI_KEY=your_scraperapi_key
```

Run the Supabase schema + seed (first time only):
```bash
# 1. Create tables — paste scripts/setup_supabase.py SQL block into Supabase SQL editor
# 2. Seed verified parts data
python scripts/setup_supabase.py
```

Optionally set up semantic search:
```bash
python scripts/setup_vectordb.py
```

Start the server:
```bash
uvicorn main:app --reload
```

The API runs at `http://localhost:8000`. Test with:
```bash
curl http://localhost:8000/health
```

### Re-seeding from Scratch

If Supabase has stale data:
```bash
python scripts/force_reseed.py
```

Then restart uvicorn to reload the in-memory cache.

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/chat` | Main chat endpoint — full agentic loop |
| POST | `/chat-with-file` | Chat with image/PDF/text attachment |
| POST | `/followups` | Generate 3 contextual follow-up suggestions |
| GET | `/health` | DB status, parts count, Chroma status |

---

## Supported Appliances

Refrigerators and dishwashers only (per PartSelect's scope for this case study). The agent politely redirects other appliance types to PartSelect.com directly.

Any Whirlpool refrigerator or dishwasher model listed on PartSelect is supported via live fetching. The two demo models (WRS325SDHZ, WDT780SAEM1) have pre-seeded verified data for instant responses.
