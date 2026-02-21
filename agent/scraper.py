"""
On-demand PartSelect scraper.
Fetches and caches any part or model not already in Supabase.
"""

import os
import re
from typing import Optional


def fetch_part_from_partselect(part_number: str) -> Optional[dict]:
    """
    Fetch a part page from PartSelect via ScraperAPI when it's not in Supabase.
    Discovers the canonical URL via search, scrapes the part page, caches in Supabase.
    """
    from db.supabase import sb, PARTS

    SCRAPERAPI_KEY = os.environ.get("SCRAPERAPI_KEY")
    if not SCRAPERAPI_KEY:
        return None

    import requests
    from bs4 import BeautifulSoup

    print(f"🌐 Fetching {part_number} from PartSelect...")

    # Step 1: Search page to discover canonical URL
    search_url = f"https://www.partselect.com/Search.aspx?SearchTerm={part_number}"
    proxy = f"http://api.scraperapi.com?api_key={SCRAPERAPI_KEY}&url={search_url}"
    try:
        resp = requests.get(proxy, timeout=45)
        if resp.status_code != 200:
            print(f"    Search page HTTP {resp.status_code}")
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        link = soup.find("a", href=re.compile(rf"{part_number}.*\.htm", re.I))
        if not link:
            print(f"    Part not found on PartSelect")
            return None
        href = link["href"]
        if not href.startswith("http"):
            href = "https://www.partselect.com" + href
    except Exception as e:
        print(f"    Search error: {e}")
        return None

    # Step 2: Scrape the part page with JS rendering
    proxy = f"http://api.scraperapi.com?api_key={SCRAPERAPI_KEY}&url={href}&render=true"
    try:
        resp = requests.get(proxy, timeout=60)
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")

        # Name
        h1 = soup.find("h1")
        name = h1.get_text(strip=True) if h1 else part_number

        # Manufacturer part number
        mfr_part = ""
        for label in soup.find_all(string=re.compile(r"Manufacturer.*(Part|#)", re.I)):
            parent = label.find_parent()
            if parent:
                nxt = parent.find_next_sibling()
                if nxt:
                    mfr_part = nxt.get_text(strip=True)
                    break
        if not mfr_part:
            meta = soup.find("meta", {"itemprop": "mpn"})
            if meta:
                mfr_part = meta.get("content", "")

        # Price — multi-strategy extraction
        price = None
        price_tag = soup.find(attrs={"itemprop": "price"})
        if price_tag:
            val = price_tag.get("content") or price_tag.get_text(strip=True)
            m = re.search(r"[\d]+\.[\d]{2}", val)
            if m:
                try: price = float(m.group())
                except: pass
        if not price:
            dp = soup.find(attrs={"data-price": True})
            if dp:
                try: price = float(dp["data-price"])
                except: pass
        if not price:
            for el in soup.find_all(class_=re.compile(r"price", re.I)):
                m = re.search(r"\$([\d]+\.[\d]{2})", el.get_text())
                if m:
                    try:
                        p = float(m.group(1))
                        if 1 < p < 1000:
                            price = p
                            break
                    except: pass
        if not price:
            amounts = re.findall(r"\$(\d{1,3}\.\d{2})", resp.text)
            valid = [float(a) for a in amounts if 5 <= float(a) <= 800]
            if valid:
                price = valid[0]

        # Availability
        availability = "In Stock"
        avail = soup.find(class_=re.compile(r"stock|availab", re.I))
        if avail:
            availability = avail.get_text(strip=True)

        # Brand
        brand = "Whirlpool"
        brand_el = soup.find(string=re.compile(r"Manufactured by", re.I))
        if brand_el:
            parent = brand_el.find_parent()
            if parent:
                a = parent.find("a")
                if a:
                    brand = a.get_text(strip=True)

        # Rating / reviews
        rating, review_count = None, None
        r_el = soup.find(itemprop="ratingValue")
        if r_el:
            try: rating = float(r_el.get("content") or r_el.get_text())
            except: pass
        rc_el = soup.find(itemprop="reviewCount")
        if rc_el:
            try: review_count = int(re.sub(r"[^\d]", "", rc_el.get("content") or rc_el.get_text()))
            except: pass

        # Symptoms
        symptoms = []
        s_label = soup.find(string=re.compile(r"fixes these symptoms", re.I))
        if s_label:
            ul = s_label.find_parent().find_next("ul")
            if ul:
                symptoms = [li.get_text(strip=True) for li in ul.find_all("li")]

        # Canonical URL
        canonical = soup.find("link", {"rel": "canonical"})
        final_url = canonical["href"] if canonical else href

        category = "dishwasher" if "dishwasher" in (name + final_url).lower() else "refrigerator"

        part = {
            "part_number": part_number,
            "manufacturer_part_number": mfr_part,
            "name": name,
            "brand": brand,
            "price": price,
            "availability": availability,
            "category": category,
            "rating": rating,
            "review_count": review_count,
            "fixes_symptoms": symptoms,
            "url": final_url,
            "compatible_models": [],
        }

        # Cache in Supabase and update in-memory list
        try:
            sb.table("parts").upsert(part).execute()
            PARTS.append(part)
            print(f"    ✅ Fetched and cached: {name} | ${price}")
        except Exception as e:
            print(f"    Cache error: {e}")

        return part

    except Exception as e:
        print(f"    Scrape error: {e}")
        return None


def fetch_model_parts_from_partselect(model_number: str) -> list[str]:
    """
    Scrape PartSelect model page and return a list of PS part numbers.
    Each part is subsequently fetched individually and cached.
    """
    SCRAPERAPI_KEY = os.environ.get("SCRAPERAPI_KEY")
    if not SCRAPERAPI_KEY:
        return []

    import requests
    from bs4 import BeautifulSoup

    print(f"🌐 Fetching model {model_number} from PartSelect...")

    model_url = f"https://www.partselect.com/Models/{model_number}/"
    proxy = f"http://api.scraperapi.com?api_key={SCRAPERAPI_KEY}&url={model_url}&render=true"

    try:
        resp = requests.get(proxy, timeout=60)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "html.parser")

        part_links = soup.find_all("a", href=re.compile(r"/PS\d+.*\.htm", re.I))
        part_numbers = list({
            re.search(r"(PS\d+)", a["href"], re.I).group(1).upper()
            for a in part_links
            if re.search(r"(PS\d+)", a["href"], re.I)
        })[:20]

        print(f"    Found {len(part_numbers)} parts for {model_number}")
        return part_numbers

    except Exception as e:
        print(f"    Model fetch error: {e}")
        return []