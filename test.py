"""
Easiest-possible Michelin Key hotel scraper.

Source: https://www.awardtravel.co/blog/michelin-key-list
Zero bot protection, pre-parsed by country and key tier. One HTTP GET.

Output: michelin_keys.json — list of {name, city, country, tier}
"""

import json
import re
import requests
from bs4 import BeautifulSoup

URL = "https://www.awardtravel.co/blog/michelin-key-list"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; travel-agent-research/1.0)"}


def scrape():
    html = requests.get(URL, headers=HEADERS, timeout=30).text
    soup = BeautifulSoup(html, "html.parser")

    hotels = []
    current_tier = None
    current_country = None

    # The page is structured as:
    #   <h3>Three Key Hotels (...)</h3>   ← tier
    #   <h4>United States (16 Three-Key Hotels)</h4>   ← country + tier confirmation
    #   <ul><li>Hotel Name - City</li>...</ul>
    # Walk the DOM in order, tracking context.
    for el in soup.find_all(["h3", "h4", "li"]):
        text = el.get_text(strip=True)

        if el.name == "h3":
            m = re.match(r"(One|Two|Three) Key Hotels", text, re.I)
            if m:
                current_tier = {"one": 1, "two": 2, "three": 3}[m.group(1).lower()]

        elif el.name == "h4":
            # e.g. "United States (16 Three-Key Hotels)"
            m = re.match(r"(.+?)\s*\(\d+\s+(One|Two|Three)-Key", text, re.I)
            if m:
                current_country = m.group(1).strip()
                current_tier = {"one": 1, "two": 2, "three": 3}[m.group(2).lower()]

        elif el.name == "li" and current_tier and current_country:
            # Skip nav/footer list items by requiring " - " separator (hotel - city)
            if " - " not in text:
                continue
            # Only accept items inside the main article, not nav menus
            if not el.find_parent(["article", "main", "div"]):
                continue

            name, _, city = text.rpartition(" - ")
            name = name.strip()
            city = city.strip()

            # Filter out obvious non-hotel list items (nav, share links, etc.)
            if len(name) < 2 or len(city) < 2 or len(city) > 80:
                continue
            if any(kw in name.lower() for kw in ["http", "sign up", "log in", "dashboard"]):
                continue

            hotels.append({
                "name": name,
                "city": city,
                "country": current_country,
                "keys": current_tier,
            })

    # Dedupe on (name, city, country)
    seen = set()
    unique = []
    for h in hotels:
        key = (h["name"], h["city"], h["country"])
        if key not in seen:
            seen.add(key)
            unique.append(h)

    return unique


if __name__ == "__main__":
    hotels = scrape()

    # Summary
    by_tier = {1: 0, 2: 0, 3: 0}
    by_country = {}
    for h in hotels:
        by_tier[h["keys"]] += 1
        by_country[h["country"]] = by_country.get(h["country"], 0) + 1

    print(f"Total hotels scraped: {len(hotels)}")
    print(f"  Three Keys: {by_tier[3]}")
    print(f"  Two Keys:   {by_tier[2]}")
    print(f"  One Key:    {by_tier[1]}")
    print(f"\nBy country:")
    for country, count in sorted(by_country.items(), key=lambda x: -x[1]):
        print(f"  {country:20s} {count}")

    with open("michelin_keys.json", "w", encoding="utf-8") as f:
        json.dump(hotels, f, indent=2, ensure_ascii=False)

    print(f"\nSaved to michelin_keys.json")