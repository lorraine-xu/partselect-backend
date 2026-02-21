import os
from supabase import create_client

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in .env")

sb = create_client(SUPABASE_URL, SUPABASE_KEY)


def get_all_parts() -> list[dict]:
    result = sb.table("parts").select("*").execute()
    return result.data or []


def get_all_troubleshooting() -> list[dict]:
    result = sb.table("troubleshooting").select("*").execute()
    return result.data or []


# In-memory cache — loaded once at startup, updated on live fetches
PARTS: list[dict] = get_all_parts()
TROUBLESHOOTING_ROWS: list[dict] = get_all_troubleshooting()

print(f"✅ Loaded {len(PARTS)} parts and {len(TROUBLESHOOTING_ROWS)} troubleshooting entries from Supabase")