"""Produits des enseignes dont le site bloque les relevés automatiques, d'après Open Food Facts (base collaborative,
valeurs parfois anciennes : la date de mise à jour de la fiche est gardée). Une fiche par enseigne : data/gms/<enseigne>.jsonl.
Usage : python3 scripts/off_chains.py <dossier de sortie>"""
import json, sys, time, os, datetime, urllib.request
OUT = sys.argv[1]
# enseigne -> recherches Open Food Facts (magasins où le produit est signalé, marques propres de l'enseigne)
CHAINS = {
  "carrefour":   ["stores_tags=carrefour", "brands_tags=carrefour", "brands_tags=carrefour-bio", "brands_tags=reflets-de-france", "brands_tags=carrefour-classic", "brands_tags=carrefour-extra", "brands_tags=carrefour-sensation", "brands_tags=simpl"],
  "intermarche": ["stores_tags=intermarche", "brands_tags=paturages", "brands_tags=chabrior", "brands_tags=monique-ranou", "brands_tags=top-budget", "brands_tags=saint-eloi", "brands_tags=itineraire-des-saveurs", "brands_tags=fiorini", "brands_tags=capitaine-cook"],
  "u":           ["stores_tags=super-u", "stores_tags=hyper-u", "stores_tags=magasins-u", "stores_tags=u-express", "brands_tags=u", "brands_tags=u-bio", "brands_tags=u-saveurs", "brands_tags=bien-vu"],
  "lidl":        ["stores_tags=lidl", "brands_tags=milbona", "brands_tags=belbake", "brands_tags=crownfield", "brands_tags=freshona", "brands_tags=chef-select", "brands_tags=deluxe", "brands_tags=fin-carre", "brands_tags=alesto", "brands_tags=solevita", "brands_tags=vitasia", "brands_tags=italiamo", "brands_tags=gelatelli", "brands_tags=envia", "brands_tags=pilos", "brands_tags=snack-day", "brands_tags=combino", "brands_tags=sondey"],
  "aldi":        ["stores_tags=aldi", "brands_tags=moser-roth", "brands_tags=choceur", "brands_tags=cucina-nobile", "brands_tags=gourmet-finest-cuisine"],
  "monoprix":    ["stores_tags=monoprix", "brands_tags=monoprix", "brands_tags=monoprix-bio", "brands_tags=monoprix-gourmet"],
  "franprix":    ["stores_tags=franprix", "brands_tags=franprix"],
  "casino":      ["stores_tags=casino", "brands_tags=casino", "brands_tags=casino-bio", "brands_tags=casino-delices"],
  "netto":       ["stores_tags=netto"],
  "grandfrais":  ["stores_tags=grand-frais"],
}
F = "code,lang,product_name_fr,product_name,brands,quantity,nutriments,ingredients_text_fr,ingredients_text,categories_tags_fr,additives_tags,last_modified_t,image_front_small_url"
SINCE = time.time() - 6 * 365 * 86400   # fiches mises à jour depuis 6 ans
def get(url):
    for i in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "PheCompte-catalogue/1.0 (association de familles, usage non commercial)"}), timeout=90) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            print("réessai", i + 1, type(e).__name__, flush=True); time.sleep(15 * (i + 1))
    return None
os.makedirs(OUT, exist_ok=True)
ONLY = set(sys.argv[2:])   # facultatif : enseignes à relever (toutes par défaut)
for chain, qs in CHAINS.items():
    if ONLY and chain not in ONLY: continue
    rows, seen, fails = {}, set(), 0
    for q in qs:
        page = 1
        while True:
            d = get(f"https://world.openfoodfacts.org/api/v2/search?{q}&countries_tags_en=france&page_size=100&page={page}&fields={F}")
            time.sleep(7)
            if d is None: fails += 1; break
            ps = d.get("products") or []
            for p in ps:
                c = p.get("code")
                if not c or c in seen: continue
                seen.add(c); nu = p.get("nutriments") or {}; pr = nu.get("proteins_100g")
                if not isinstance(pr, (int, float)) or pr < 0 or pr > 4 or (p.get("last_modified_t") or 0) < SINCE: continue
                if p.get("lang") != "fr" and not p.get("product_name_fr"): continue   # fiche étrangère : noms et ingrédients illisibles pour le calcul
                name = (p.get("product_name_fr") or p.get("product_name") or "").strip()
                if not name: continue
                br = (p.get("brands") or "").split(",")[0].strip(); qty = (p.get("quantity") or "").strip()
                kc = nu.get("energy-kcal_100g")
                rows[c] = {"url": f"https://fr.openfoodfacts.org/produit/{c}", "name": name + (f" ({br})" if br and br.lower() not in name.lower() else "") + (f" - {qty}" if qty else ""),
                           "sous": "", "rayon": " > ".join((p.get("categories_tags_fr") or [])[-2:]), "prot": round(float(pr), 2), "prot_txt": f"{round(float(pr), 2)} g".replace(".", ","),
                           "kcal": round(float(kc)) if isinstance(kc, (int, float)) else None, "img": p.get("image_front_small_url") or "", "ing": ((p.get("ingredients_text_fr") or p.get("ingredients_text") or "")[:1500] + (" (additif E951 aspartame)" if {"en:e951", "en:e962"} & set(p.get("additives_tags") or []) else "")).strip(),
                           "src": "off", "maj": datetime.date.fromtimestamp(p.get("last_modified_t") or 0).isoformat()}
            print(chain, q, page, d.get("count"), len(rows), flush=True)
            if not ps or page * 100 >= (d.get("count") or 0) or page >= 60: break
            page += 1
    if not rows and fails: continue   # Open Food Facts indisponible : on garde l'ancien fichier
    with open(os.path.join(OUT, chain + ".jsonl"), "w", encoding="utf-8") as f:
        for r in sorted(rows.values(), key=lambda x: x["url"]): f.write(json.dumps(r, ensure_ascii=False) + "\n")
    json.dump({"src": "off", "date": datetime.date.today().isoformat(), "fiches": len(seen), "complet": True}, open(os.path.join(OUT, chain + ".meta.json"), "w"))
    print(chain, ":", len(rows), "produits à 4 g ou moins", flush=True)
