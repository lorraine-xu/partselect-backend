"""
Directly patches the repair_guide_url for troubleshooting rows in Supabase.
Run: python fix_repair_urls.py
"""
import os
from dotenv import load_dotenv
load_dotenv()
from supabase import create_client

sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])

fixes = [
    ("refrigerator", "ice maker not working", "https://www.partselect.com/Repair/Refrigerator/"),
    ("refrigerator", "not cooling",           "https://www.partselect.com/Repair/Refrigerator/"),
    ("dishwasher",   "dishes not clean",      "https://www.partselect.com/Repair/Dishwasher/"),
]

# Show current state
rows = sb.table("troubleshooting").select("appliance_type, symptom_key, repair_guide_url").execute()
print("Current repair_guide_urls:")
for r in rows.data:
    print(f"  {r['appliance_type']}/{r['symptom_key']}: {r['repair_guide_url']}")

print("\nApplying fixes...")
for appliance, symptom, url in fixes:
    result = sb.table("troubleshooting") \
        .update({"repair_guide_url": url}) \
        .eq("appliance_type", appliance) \
        .eq("symptom_key", symptom) \
        .execute()
    print(f"  ✅ {appliance}/{symptom} → {url}")

print("\nUpdated repair_guide_urls:")
rows = sb.table("troubleshooting").select("appliance_type, symptom_key, repair_guide_url").execute()
for r in rows.data:
    print(f"  {r['appliance_type']}/{r['symptom_key']}: {r['repair_guide_url']}")