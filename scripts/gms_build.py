"""Catalogue grande distribution : fusionne les relevés des sites des enseignes (un fichier <enseigne>.jsonl par enseigne,
une ligne par produit ou composant : url, name, sous, rayon, prot, prot_txt, kcal, ing) et écrit data/produits-gms.json
(produits à 4 g de protéines ou moins pour 100 g) pour la page produits.html.
Usage : python3 scripts/gms_build.py [dossier des relevés, data/gms par défaut] [fichier.xlsx]"""
import json, re, sys, hashlib, unicodedata, datetime, pathlib
MAX = 4.0
SHOPS = {"picard":"Picard", "leclerc":"E.Leclerc", "auchan":"Auchan", "biocoop":"Biocoop", "carrefour":"Carrefour", "intermarche":"Intermarché",
         "u":"Système U", "lidl":"Lidl", "aldi":"Aldi", "monoprix":"Monoprix", "franprix":"Franprix", "casino":"Casino", "cora":"Cora", "netto":"Netto", "grandfrais":"Grand Frais"}
fold = lambda s: unicodedata.normalize("NFD", (s or "").replace("œ", "oe").replace("Œ", "Oe")).encode("ascii", "ignore").decode().lower()
# ingrédients sans protéines qui ne font pas un produit « avec lait ou céréales »
NOPROT = re.compile(r"farine de (graines? de )?caroube|lait de coco|creme de coco|(sirop de )?glucose(-fructose)?( de (ble|mais))?|dextrose( de (ble|mais))?|maltodextrine( de (ble|mais))?|amidon( modifie)?( de (ble|mais|riz|pomme de terre|tapioca))?|fibres? (de|d') ?\w+")
LAIT = re.compile(r"\blait|lactose|creme|fromage|beurre|yaourt|lactoserum|caseine|mascarpone|ricotta|mozzarella")
CER = re.compile(r"\bble\b|\briz\b|avoine|orge|seigle|epeautre|\bmais\b|semoule|farine|cereale|pates\b|biscuit|chapelure|pain\b|boulgour|quinoa")
PDT = re.compile(r"pommes? de terre")
FL = re.compile(r"fruits? et legumes|\blegumes\b|\bfruits\b")
TRANSFO = re.compile(r"cuisin|poel|gratin|puree|soupe|velout|compote|confiture|jus|nectar|sirop|sorbet|glace|chips|tarte|sauce|plat|biscuit|gateau|cake|pizza|quiche|nem|samoussa|beignet|frite|gnocchi|risotto|wok|tajine|curry|lasagne|parmentier|mousse|creme|dessert|smoothie|boisson|soda|eau")
ALCOOL = re.compile(r"\bvins?\b|champagne|\bbieres?\b|spiritueux|whisky|\brhum\b|vodka|\bgin\b|cidre|liqueur|prosecco|cremant|\baop\b.*(rouge|blanc|rose)|alcool|aperitifs? (anises|a base de vin)|pastis|porto")
# aspartame (E951) et sel d'aspartame-acésulfame (E962) : source de phénylalanine, produit exclu
ASP = re.compile(r"aspartame|\be ?-?951\b|\be ?-?962\b|phenylalanine")
# protéines animales interdites (hors lait) : viande, charcuterie, poisson, fruits de mer, œufs, gélatine
ANIMAL = re.compile(r"viandes?|volailles?|\bboeuf|\bveau\b|\bporc\b|poulet|\bdinde|canard|\boie\b|agneau|mouton|chevreau|\blapin|gibier|cheval|\bsteak|escalope|nuggets?|cordon bleu|"
    r"jambon|lardons?|bacon|pancetta|coppa|saucisses?|saucisson|chorizo|merguez|salami|bresaola|rillettes?|pate de campagne|foie gras|charcuterie|boucherie|"
    r"graisse de (canard|oie|porc)|saindoux|gelatine|bouillon de (volaille|boeuf|poulet|veau)|fond de (veau|volaille)|"
    r"poissons?|saumon|\bthon\b|cabillaud|\bcolin|merlu|lieu (noir|jaune)|truite|sardines?|maquereau|hareng|anchois|surimi|crevettes?|gambas|crabe|homard|langoustes?|langoustines?|"
    r"saint-jacques|st jacques|calmar|encornet|seiche|poulpe|huitres?|moules\b|fruits de mer|crustaces?|mollusques?|dorade|\bsole\b|tilapia|pangasius|eglefin|morue|brandade|tarama|caviar|"
    r"nuoc mam|bonite|\boeufs?\b|ovoproduits?|albumine|lysozyme|mayonnaise|aioli|meringue")
NOT_ANIMAL = re.compile(r"coeur de boeuf|citron caviar|caviar (de citron|d'aubergine|de lentilles)|(pleurotes?|champignons?) (en )?huitres?|mochis? lapins?|lapins? (glaces?|en chocolat)|oeil de boeuf")
ALLEGE = re.compile(r"\bzero\b|\blight\b|sans sucres?(?! ajoutes)|edulcor|\b0 ?%|allege|sugar ?free|diet\b")
def flags(ing, rayon, name):
    i = NOPROT.sub(" ", fold(re.split(r"Produit élaboré|Peut contenir|Traces? éventuelles?|peut contenir", ing or "")[0]))
    lait, cer, pdt = bool(LAIT.search(i)), bool(CER.search(i)), bool(PDT.search(i))
    nature = bool(FL.search(fold(rayon))) and not TRANSFO.search(fold(name)) and len([x for x in re.split(r"[,;]", i) if x.strip()]) <= 1
    return lait, cer, pdt, nature, bool(i.strip())
def clean_rayon(shop, rayon):
    """Leclerc classe ses produits par marque (« Nos produits Marque Repère > Alimentaire Marque Repère > Frais Marque Repère > … ») :
    on retire la marque pour garder le vrai rayon (« Frais > Charcuteries > … »)."""
    parts = [x.strip() for x in (rayon or "").split(">") if x.strip()]
    if shop != "leclerc" or not parts or not parts[0].startswith("Nos produits "): return rayon or ""
    brand = parts[0][len("Nos produits "):].strip()
    out = []
    for x in parts[1:]:
        if x == brand: continue
        if x.endswith(" " + brand): x = x[:-len(brand) - 1].strip()
        elif x.endswith(brand) and x != brand: x = x[:-len(brand)].strip(" -")
        if x and x.lower() not in ("alimentaire", "nos produits"): out.append(x)
    if brand.lower().startswith("bio") and out and not out[0].lower().startswith("bio"): out.insert(0, "Bio")
    return " > ".join(out)
def ean_img(url):
    m = re.search(r"-(\d{8,14})$", url)
    return f"https://media.e.leclerc/{m.group(1)}" if m and "e.leclerc" in url else ""
PRIO = ["picard", "leclerc", "auchan", "biocoop"]   # sites relevés directement, avant Open Food Facts
def ean_of(r):
    """Code-barres du produit : relevé sur la fiche, sinon déduit de l'adresse (Leclerc, Open Food Facts) ou de la photo (Biocoop)."""
    u, m = r.get("url") or "", None
    if r.get("ean"): m = re.match(r"(\d{8,14})$", str(r["ean"]))
    elif "openfoodfacts.org/produit/" in u: m = re.search(r"/produit/(\d{8,14})", u)
    elif "e.leclerc" in u: m = re.search(r"-(\d{8,14})$", u)
    elif "biocoop" in u: m = re.search(r"[-/](\d{13})-", r.get("img") or "")
    return m.group(1).lstrip("0").zfill(13) if m else ""
def main(src=None, xlsx=None):
    imgf = pathlib.Path(__file__).resolve().parent.parent / "data/gms/images.json"
    imgs = json.loads(imgf.read_text(encoding="utf-8")) if imgf.exists() else {}
    src = src or pathlib.Path(__file__).resolve().parent.parent / "data/gms"
    shops, ents, banned = {}, [], set()
    for f in sorted(pathlib.Path(src).glob("*.jsonl")):
        shop = f.stem; seen = set(); n_animal = 0
        for l in f.open(encoding="utf-8"):
            r = json.loads(l); p = r.get("prot")
            if p is None or p > MAX or not r.get("name"): continue
            ean = ean_of(r)
            ing0 = re.split(r"Produit élaboré|Peut contenir|Traces? éventuelles?|peut contenir|Fabriqué dans un atelier", r.get("ing") or "")[0]
            if ALCOOL.search(fold((r.get("rayon") or "") + " " + r["name"])) or ASP.search(fold(r.get("ing"))):
                if ean: banned.add(ean)
                continue
            if ANIMAL.search(NOT_ANIMAL.sub(" ", fold(r["name"] + " | " + ing0))) or re.search(r"viande|poisson|boucherie|charcuterie|de la mer|volaille", fold(r.get("rayon"))):
                n_animal += 1
                if ean: banned.add(ean)
                continue
            key = (r["url"], r.get("sous") or "")
            if key in seen: continue
            seen.add(key)
            r["rayon"] = clean_rayon(shop, r.get("rayon"))
            img = r.get("img") or imgs.get(r["url"]) or ean_img(r["url"])
            if img and r.get("src") != "off": imgs[r["url"]] = img
            lait, cer, pdt, nature, known = flags(r.get("ing"), r.get("rayon") or "", r["name"])
            ents.append({"shop": shop, "r": r, "ean": ean, "img": img or "", "off": r.get("src") == "off", "fl": (lait, cer, pdt, nature, known)})
        mp = f.with_suffix(".meta.json"); meta = json.loads(mp.read_text()) if mp.exists() else {}
        shops[shop] = {"nom": SHOPS.get(shop, shop.capitalize()), "n": 0, "date": meta.get("date") or datetime.date.fromtimestamp(f.stat().st_mtime).isoformat(), "src": meta.get("src", "site"), "complet": meta.get("complet", True), "animal": n_animal}
    # un même produit (même code-barres) vendu dans plusieurs enseignes : une seule ligne, avec où le trouver
    groups = {}
    for e in ents:
        if e["ean"] in banned: continue
        k = (e["ean"], e["r"].get("sous") or "") if e["ean"] else ("u", e["shop"], e["r"]["url"], e["r"].get("sous") or "")
        groups.setdefault(k, []).append(e)
    rows = []
    for g in groups.values():
        g.sort(key=lambda e: (e["off"], PRIO.index(e["shop"]) if e["shop"] in PRIO else 99, not e["fl"][4]))
        m = g[0]; r = m["r"]; shop = m["shop"]; p = r["prot"]
        lait, cer, pdt, nature, known = m["fl"]
        if not known:   # ingrédients connus ailleurs (autre enseigne, Open Food Facts) : on s'en sert
            k2 = next((e for e in g if e["fl"][4]), None)
            if k2: lait, cer, pdt, _, known = k2["fl"]
        offers, done = [], set()
        for e in g:
            if e["shop"] in done: continue
            done.add(e["shop"]); offers.append([e["shop"], e["r"]["url"], 1 if e["off"] else 0]); shops[e["shop"]]["n"] += 1
        img = m["img"] or next((e["img"] for e in g if e["img"]), "")
        pid = shop + "-" + hashlib.sha1((r["url"] + "#" + (r.get("sous") or "")).encode()).hexdigest()[:10]
        nm = r["name"].strip() + (" — " + r["sous"].strip() if r.get("sous") else "")
        asp_risk = not known and bool(ALLEGE.search(fold(r["name"])))   # ingrédients inconnus et produit allégé : vérifier l'aspartame
        fl = lait * 1 | cer * 2 | pdt * 4 | nature * 8 | bool(r.get("sous")) * 16 | known * 32 | asp_risk * 64
        rows.append([pid, shop, nm, (r.get("rayon") or "").strip(), round(p, 2), r.get("prot_txt") or "", r.get("kcal"), fl, r["url"], r.get("maj") or "", img, offers, m["ean"] or ""])
    rows.sort(key=lambda x: (x[1], x[3], x[4], x[2]))
    out = {"maj": datetime.date.today().isoformat(), "max": MAX, "magasins": shops,
           "colonnes": ["id", "magasin", "nom", "rayon", "prot", "prot_txt", "kcal", "flags (1 lait, 2 céréales, 4 pomme de terre, 8 fruit/légume nature, 16 composant, 32 ingrédients connus, 64 aspartame à vérifier)", "url", "date de la fiche Open Food Facts", "photo", "où le trouver [enseigne, fiche, 1 si Open Food Facts]", "code-barres"], "p": rows}
    dst = pathlib.Path(__file__).resolve().parent.parent / "data/produits-gms.json"
    dst.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    imgf.write_text(json.dumps(imgs, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    print(len(rows), "produits ;", {k: v["n"] for k, v in shops.items()}, "; exclus (viande, poisson, œufs) :", {k: v["animal"] for k, v in shops.items()})
    if xlsx: write_xlsx(out, xlsx)


def write_xlsx(out, xlsx):
    """Tableau Excel du catalogue à partir du contenu de data/produits-gms.json (sert aussi à build.py pour le site)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    rows, shops = out["p"], out["magasins"]
    wb = Workbook(); ws = wb.active; ws.title = "Produits ≤ 4 g"
    ws.append(["Enseigne", "Source", "Produit", "Rayon", "Protéines (g/100 g)", "Protéines (étiquette)", "kcal/100 g", "Calcul", "1 part de Phé = (g)", "Lait", "Céréales", "Pomme de terre", "Fruit/légume nature (liste SFEIM)", "Composant d'un produit", "Aspartame à vérifier (ingrédients inconnus)", "Lien vers la fiche", "Photo", "Où le trouver", "Code-barres"])
    for c in ws[1]: c.font = Font(bold=True)
    for pid, shop, nm, ray, p, pt, k, fl, url, maj, im, offers, ean in rows:
        avec = bool(fl & 3); mg = 50 if avec else (32 if p < 0.8 else 38)
        ws.append([shops[shop]["nom"], f"Open Food Facts ({maj})" if maj else "Site de l'enseigne", nm, ray, p, pt, k, "avec lait/céréales" if avec else "sans lait ni céréales", round(2000 / (p * mg)) if p else None,
                   "oui" if fl & 1 else "", "oui" if fl & 2 else "", "oui" if fl & 4 else "", "oui" if fl & 8 else "", "oui" if fl & 16 else "", "oui" if fl & 64 else "", url, im, ", ".join(shops[o[0]]["nom"] + (" (selon Open Food Facts)" if o[2] else "") for o in offers), ean])
    for row in ws.iter_rows(min_row=2):
        for c in row[-4:-2]:
            if c.value: c.hyperlink = c.value; c.style = "Hyperlink"
    ws.auto_filter.ref = ws.dimensions; ws.freeze_panes = "D2"
    for col, w in zip("ABCDEFGHIJKLMNOPQRS", [12, 22, 48, 34, 12, 12, 10, 20, 12, 7, 9, 9, 12, 12, 14, 60, 40, 40, 15]): ws.column_dimensions[col].width = w
    wb.save(xlsx)


if __name__ == "__main__": main(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] != "-" else None, sys.argv[2] if len(sys.argv) > 2 else None)
