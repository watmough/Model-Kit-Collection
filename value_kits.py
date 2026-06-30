#!/usr/bin/env python3
"""
value_kits.py
-------------
Parse the model-kit listing (markdown) and produce a best-effort valuation
assuming FAIR-TO-GOOD condition (tired / crusty boxes), not mint.

IMPORTANT HONESTY NOTE
----------------------
The built-in numbers are a transparent heuristic model, NOT live eBay data.
They reflect typical realized prices for vintage 1/72-1/48 plastic aircraft
kits in fair/good shape. To replace them with REAL sold-listing medians, run
`ebay_sold_median()` locally with eBay API credentials (see that function).
True multi-year sold history is easiest via 130point.com or WorthPoint.

Usage:
    python3 value_kits.py listing.md
"""

import sys, re, csv, statistics
from pathlib import Path

# ---------------------------------------------------------------------------
# 1. PARSE THE MARKDOWN TABLES
# ---------------------------------------------------------------------------
def parse_listing(md_text):
    """Pull kit rows out of every | Manufacturer | Model | Scale | Era | Notes | table."""
    kits = []
    for line in md_text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 5:
            continue
        # skip header + separator rows
        if cells[0].lower() == "manufacturer" or set(cells[0]) <= set("-: "):
            continue
        mfr, model, scale, era, notes = cells
        kits.append({
            "manufacturer": clean(mfr),
            "model": clean(model),
            "scale": clean(scale),
            "era": clean(era),
            "notes": clean(notes),
        })
    return kits

def clean(s):
    s = re.sub(r"\*\*|\*", "", s)        # strip markdown bold/italic
    return s.strip()

# ---------------------------------------------------------------------------
# 2. DEDUPE (photos overlap, so the same kit appears multiple times)
# ---------------------------------------------------------------------------
def norm_key(kit):
    m = kit["model"].lower()
    m = re.sub(r"\(.*?\)", "", m)                 # drop parentheticals
    m = re.sub(r"[^a-z0-9 ]", " ", m)             # punctuation -> space
    m = re.sub(r"\b\d+/\d+\b", "", m)             # drop scale tokens
    m = re.sub(r"\s+", " ", m).strip()
    mfr = re.sub(r"[^a-z0-9]", "", kit["manufacturer"].lower())
    return (mfr, m)

def dedupe(kits):
    seen, unique = set(), []
    for k in kits:
        key = norm_key(k)
        if key in seen:
            continue
        seen.add(key)
        unique.append(k)
    return unique

# ---------------------------------------------------------------------------
# 3. PRICING MODEL  (fair/good, individual sold median, USD)
#    Edit these freely -- they are deliberately conservative and transparent.
# ---------------------------------------------------------------------------
# Specific marquee items checked first (keyword in model+notes -> price).
OVERRIDES = [
    (("return of the jedi", "star wars", "tie interceptor"), 45),
    (("thunderbird big",),                                   40),
    (("batwing", "batboat", "batmobile", "batman"),          25),
    (("seaquest",),                                          20),
    (("star trek",),                                         22),
    (("bv 222", "blohm & voss bv 222", "blohm voss bv 222"), 38),
    (("ju 290", "junkers ju 290"),                           32),
    (("me 323", "me 321", "gigant"),                         32),
    (("kiev", "russian carrier"),                            25),
    (("willy ley", "space taxi"),                            28),
    (("apollo-soyuz", "apollo soyuz"),                       18),
    (("titanic",),                                           15),
]

# Category base prices.
CAT_BASE = {
    "racer":            15,   # golden-age air racers (niche desirable)
    "rare_luftwaffe":   35,
    "czech_shortrun":   13,
    "space":            20,
    "glencoe_early":    18,
    "desert_storm_acc":  8,
    "modern":           17,
    "armor_artillery":  13,
    "ship_boat":        11,
    "helicopter":       11,
    "bomber_multi":     14,
    "common_148":       15,
    "common_172":       11,
    "unknown":          10,
}

def classify(kit):
    text = f"{kit['manufacturer']} {kit['model']} {kit['notes']} {kit['scale']}".lower()

    if any(w in text for w in ("racer", "gee bee", "wedell", "laird-turner", "pitts s")):
        return "racer"
    if any(w in text for w in ("desert storm", "patriot")):
        return "desert_storm_acc"
    if any(w in text for w in ("apollo", "redstone", "space", "willy ley")):
        return "space"
    if "glencoe" in text or any(w in text for w in ("blimp", "mb-2 bomber", "seabee", "navy blimp")):
        return "glencoe_early"
    if "trumpeter" in text or "f-117" in text or "b-2 stealth" in text or "comanche" in text or "v-22" in text:
        return "modern"
    if any(w in text for w in ("tank", "armor", "armour", "railway mortar", "railway gun",
                               "t-34", "chi-ha", "scout car", "honest john", "missile")):
        return "armor_artillery"
    if any(w in text for w in ("ship", "carrier", "battleship", "destroyer", "boat", "mtb",
                               "frigate", "buckley", "olympia", "arizona", "santa mar")):
        return "ship_boat"
    if any(w in text for w in ("helicopter", "apache", "comanche", "alouette", "mi-8", "mi-10",
                               "lama", "ecureuil", "gunship", "sea king", "jolly green",
                               "aeroscout", "hughes 500", "uh-1")):
        return "helicopter"
    if any(w in text for w in ("flying boat", "flying fortress", "lancaster", "halifax", "wellington",
                               "condor", "bv 222", "ju 290", "gigant", "stranraer", "mavis",
                               "catalina", "noratlas", "tradewind", "super guppy", "command post")):
        # large / multi-engine -> bump; rare luftwaffe handled by overrides
        return "bomber_multi"
    if any(w in text for w in ("smer", "kp ", "mpm", "kovozavody", "avia", "lublin", "lws",
                               "polikarpov r-5", "aero a.100", "aero c-3", "rwd-8")):
        return "czech_shortrun"
    if "1/48" in text or "1/35" in text or "1/32" in text:
        return "common_148"
    return "common_172"

def estimate(kit):
    text = f"{kit['model']} {kit['notes']}".lower()
    for keywords, price in OVERRIDES:
        if any(k in text for k in keywords):
            return price, "marquee/licensed"
    cat = classify(kit)
    base = CAT_BASE[cat]
    # small bump for multi-engine bombers already in their category; nothing else fancy
    return base, cat

# ---------------------------------------------------------------------------
# 4. OPTIONAL: REAL eBAY SOLD DATA (run locally with credentials)
# ---------------------------------------------------------------------------
def ebay_sold_median(query, oauth_token=None):
    """
    Returns a median SOLD price for `query`, or None if unavailable.

    Reality check on data sources:
      * eBay Browse API (api.ebay.com/buy/browse) returns ACTIVE asking prices
        only -- useful as a rough ceiling, not a sold median.
      * eBay Marketplace Insights API (getItemSales) returns real SOLD data but
        covers only ~the last 90 days and needs approved production access.
      * For true 3-year sold history, scrape your own 130point.com / WorthPoint
        results and feed them in here.

    This stub is intentionally inert (returns None) so the script runs offline.
    Fill in ONE of the paths below on your own machine.
    """
    if oauth_token is None:
        return None
    import urllib.request, urllib.parse, json
    # --- Active-listing proxy via Browse API (asking prices, NOT sold) ---
    url = "https://api.ebay.com/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(
        {"q": query, "filter": "buyingOptions:{FIXED_PRICE}", "limit": "50"}
    )
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {oauth_token}"})
    try:
        data = json.load(urllib.request.urlopen(req, timeout=20))
        prices = [float(i["price"]["value"]) for i in data.get("itemSummaries", []) if "price" in i]
        return statistics.median(prices) if prices else None
    except Exception as e:
        print(f"  eBay lookup failed for '{query}': {e}")
        return None

# ---------------------------------------------------------------------------
# 5. MAIN
# ---------------------------------------------------------------------------
CONDITION_NOTE = "fair-to-good (tired/crusty boxes) -- bases already set at that level"
BULK_FACTOR = 0.55          # per-kit realization when dumped as one big lot
SELLER_ASK  = 20.00

def main(path):
    md = Path(path).read_text(encoding="utf-8")
    raw   = parse_listing(md)
    kits  = dedupe(raw)

    rows = []
    for k in kits:
        price, basis = estimate(k)
        # try live eBay (returns None unless you wire in credentials)
        live = ebay_sold_median(f"{k['manufacturer']} {k['model']} model kit")
        rows.append({**k, "est_fair_good_usd": price, "basis": basis,
                     "ebay_live_median": live if live is not None else ""})

    prices = [r["est_fair_good_usd"] for r in rows]
    n = len(rows)
    total_individual = sum(prices)
    bulk_total = total_individual * BULK_FACTOR

    # ---- write per-kit CSV ----
    out_csv = Path("/mnt/user-data/outputs/kit_valuation.csv")
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    # ---- console + summary ----
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["basis"], []).append(r["est_fair_good_usd"])

    lines = []
    lines.append("MODEL KIT COLLECTION -- BEST-EFFORT VALUATION")
    lines.append(f"Condition assumed: {CONDITION_NOTE}")
    lines.append("Source: transparent heuristic model (NOT live eBay sold data)\n")
    lines.append(f"Rows parsed (with photo overlap): {len(raw)}")
    lines.append(f"Unique kits after dedupe:         {n}\n")
    lines.append("Per-kit estimate (fair/good, sold individually):")
    lines.append(f"  median  : ${statistics.median(prices):,.2f}")
    lines.append(f"  mean    : ${statistics.mean(prices):,.2f}")
    lines.append(f"  range   : ${min(prices):,.0f} - ${max(prices):,.0f}\n")
    lines.append("Collection totals:")
    lines.append(f"  if sold individually & patiently : ${total_individual:,.0f}")
    lines.append(f"  realistic BULK-LOT realization   : ${bulk_total:,.0f}  "
                 f"(x{BULK_FACTOR} per-kit)\n")
    lines.append("Versus seller's ask:")
    lines.append(f"  seller wants ${SELLER_ASK:.0f}/kit  ->  ${SELLER_ASK*n:,.0f} total")
    lines.append(f"  individual-sale per-kit median    : ${statistics.median(prices):,.2f}")
    lines.append(f"  bulk-lot per-kit realization      : ${bulk_total/n:,.2f}")
    ratio = SELLER_ASK / (bulk_total/n)
    lines.append(f"  -> ask is ~{ratio:.1f}x a realistic bulk per-kit price\n")
    lines.append("By pricing basis (count, median $):")
    for cat, vals in sorted(by_cat.items(), key=lambda x: -statistics.median(x[1])):
        lines.append(f"  {cat:<18} n={len(vals):<3} median=${statistics.median(vals):,.0f}")

    summary = "\n".join(lines)
    print(summary)
    Path("/mnt/user-data/outputs/valuation_summary.txt").write_text(summary, encoding="utf-8")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/outputs/model-kit-collection-listing.md")
