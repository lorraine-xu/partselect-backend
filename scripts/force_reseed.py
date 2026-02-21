"""
Force clears and reseeds Supabase with verified parts only.
Run this instead of setup_supabase.py if old data persists.
"""
import os, json
from dotenv import load_dotenv
load_dotenv()
from supabase import create_client

sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])

# Step 1: Delete ALL existing parts and troubleshooting rows
print("🗑️  Deleting all existing parts...")
# Delete by fetching all part numbers first, then deleting each
existing = sb.table("parts").select("part_number").execute()
old_pns = [r["part_number"] for r in existing.data]
print(f"   Found {len(old_pns)} existing parts: {old_pns}")
for pn in old_pns:
    sb.table("parts").delete().eq("part_number", pn).execute()
    print(f"   🗑️  Deleted {pn}")

print("\n🗑️  Deleting all troubleshooting rows...")
existing_t = sb.table("troubleshooting").select("id").execute()
for row in existing_t.data:
    sb.table("troubleshooting").delete().eq("id", row["id"]).execute()
print(f"   Deleted {len(existing_t.data)} troubleshooting rows")

# Step 2: Load verified data from setup_supabase.py
print("\n📦 Loading verified parts from setup_supabase.py...")
import importlib.util, sys
spec = importlib.util.spec_from_file_location("setup", "setup_supabase.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)

# Step 3: Reseed
print(f"\n✅ Inserting {len(setup.PARTS)} verified parts...")
for part in setup.PARTS:
    part["url"] = setup.build_partselect_url(
        part["part_number"], part["brand"],
        part["manufacturer_part_number"], part["name"]
    )
    sb.table("parts").insert(part).execute()
    print(f"   ✅ {part['part_number']} | ${part['price']} | {part['name']}")

print(f"\n✅ Inserting {len(setup.TROUBLESHOOTING)} troubleshooting entries...")
for entry in setup.TROUBLESHOOTING:
    sb.table("troubleshooting").insert(entry).execute()
    print(f"   ✅ {entry['appliance_type']} / {entry['symptom_key']}")

# Step 4: Verify
result = sb.table("parts").select("part_number, name, price").execute()
print(f"\n🎯 Final state — {len(result.data)} parts in Supabase:")
for p in result.data:
    print(f"   {p['part_number']} | ${p['price']} | {p['name']}")