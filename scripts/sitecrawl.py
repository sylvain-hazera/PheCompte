#!/usr/bin/env python3
"""Relevé des fiches produits d'une enseigne (un processus par site), poli et reprenable.
usage : sitecrawl.py <enseigne> <dossier> [minutes max] [jours avant nouveau relevé]   (enseigne : auchan | leclerc | biocoop | picard)
Écrit <dossier>/<enseigne>/urls.txt (liste des fiches) et <dossier>/<enseigne>/pages.jsonl (une ligne par fiche).
Respecte robots.txt (Crawl-delay de Biocoop : 30 s) et s'arrête si le site présente une protection anti-robot.
Quand un relevé complet a plus de N jours, il est mis de côté (pages.old.jsonl) et un nouveau relevé commence."""
import sys, os, re, json, time, html, random, urllib.request, urllib.error

SHOP, OUT = sys.argv[1], sys.argv[2]
DEADLINE = time.time() + 60 * float(sys.argv[3]) if len(sys.argv) > 3 else None
REFRESH_DAYS = float(sys.argv[4]) if len(sys.argv) > 4 else 30
D = os.path.join(OUT, SHOP); os.makedirs(D, exist_ok=True)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
DELAY = {"biocoop": 30.0}.get(SHOP, 1.6)   # biocoop robots.txt: Crawl-delay 30
_last = [0.0]

def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)

def get(url):
    for i in range(6):
        w = _last[0] + DELAY - time.time()
        if w > 0: time.sleep(w)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr-FR,fr;q=0.9", "Accept": "text/html,application/xhtml+xml"})
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    import gzip; b = gzip.decompress(b)
                return r.status, b.decode("utf-8", errors="replace"), r.geturl()
        except urllib.error.HTTPError as e:
            if e.code in (404, 410): return e.code, "", url
            if e.code == 403:
                body = e.read().decode("utf-8", "replace")
                if "captcha-delivery" in body or "challenge" in body:
                    log("BLOCKED (bot protection)", url); raise SystemExit(3)
            log("http", e.code, url); time.sleep(20 * (i + 1))
        except Exception as e:
            log("err", type(e).__name__, url); time.sleep(20 * (i + 1))
    return 0, "", url

def text(s):
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"<[^>]+>", " | ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s)

def num(x):
    x = x.replace(",", ".").replace(" ", "").replace("\u202f", "").replace("\xa0", "")
    lt = x.startswith(("<", "≤"))
    try: v = float(x.lstrip("<≤"))
    except ValueError: return None
    return v / 2 if lt else v

def nutr(t):
    m = re.search(r"Protéines(?: \([^)]*\))?\s*(?:\|\s*)+((?:<|≤|inf\.?\s*à)?\s*\d[\d.,]*)\s*g\b", t)
    if not m: return None, None, None
    ptxt = m.group(1).replace("inf. à", "<").replace("inf à", "<").strip()
    win = t[max(0, m.start() - 2500):m.start()]
    k = re.findall(r"(\d[\d.,\u202f\xa0]*)\s*kcal\b", win, re.I)
    kcal = num(k[-1]) if k else None
    return ptxt + " g", num(ptxt), kcal

def ing_after(t, label_re):
    m = re.search(label_re, t)
    if not m: return ""
    rest = t[m.end():m.end() + 4000]
    rest = re.split(r"\|\s*\|", re.sub(r"^[\s|:]+", "", rest))[0]
    return re.sub(r"\s*\|\s*", " ", rest).strip(" :|")

def h1(s):
    m = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", s)
    return text(m.group(1)).strip(" |") if m else ""

def og(s):
    m = re.search(r'<meta property="og:title" content="([^"]*)"', s)
    return html.unescape(m.group(1)).strip() if m else ""

def image(s):
    m = re.search(r'<meta property="og:image" content="([^"]+)"', s)
    if m: return html.unescape(m.group(1))
    m = re.search(r'"image"\s*:\s*\[?\s*"(https://[^"]+)"', s)
    return json.loads('"' + m.group(1) + '"') if m else ""

def ean(url, s):
    """Code-barres : Picard (gtin13), Auchan (data-flix-ean), Leclerc (fin de l'adresse), Biocoop (nom de la photo)."""
    for pat in (r'itemprop="gtin13" content="(\d{8,14})"', r'data-flix-ean="(\d{8,14})"', r'"gtin13"\s*:\s*"(\d{8,14})"'):
        m = re.search(pat, s)
        if m: return m.group(1)
    m = re.search(r"-(\d{13})$", url) if "e.leclerc" in url else re.search(r"[-/](\d{13})-[^\"]*\.(?:jpe?g|png|webp)", image(s))
    return m.group(1) if m else ""

def picard(url, s):
    """Picard : fil d'Ariane, ingrédients et un tableau nutritionnel par composant (plat + sauce…)."""
    bc = [html.unescape(x) for x in re.findall(r'"@type":"ListItem","position":\d+,"item":"[^"]*","name":"([^"]*)"', s)]
    t2 = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", s)
    t = html.unescape(re.sub(r"<[^>]+>", "\n", t2)); t = "\n".join(l.strip() for l in t.splitlines() if l.strip())
    i1, i2 = t.find("Liste des ingrédients"), t.find("Valeurs Nutritionnelles")
    ing = t[i1:i2][:3000].replace("Liste des ingrédients\n", "") if i1 >= 0 else ""
    nut = t[i2:i2 + 6000] if i2 >= 0 else ""
    parts = re.split(r"\nValeurs nutritionnelles moyennes - ", nut); segs = parts[1:] if len(parts) > 1 else [nut]
    subs = []
    for sg in segs:
        p = re.search(r"\nProtéines\n([<]?\s*[\d,.]+\s*g)", sg); k = re.search(r"\nEnergie\n[\d\s,.]+kJ\n([\d\s,.]+)kcal", sg)
        subs.append({"sous": sg.split("\n", 1)[0] if len(parts) > 1 else "", "prot_txt": p.group(1).strip() if p else None, "prot": num(p.group(1).replace("g", "")) if p else None, "kcal": num(k.group(1)) if k else None})
    first = next((x for x in subs if x["prot"] is not None), {"prot_txt": None, "prot": None, "kcal": None})
    return {"url": url, "name": bc[-1] if bc else "", "rayon": " > ".join(bc[2:4]), "prot_txt": first["prot_txt"], "prot": first["prot"], "kcal": first["kcal"], "ing": ing, "img": image(s), "ean": ean(url, s), "subs": subs if len(subs) > 1 else []}

def parse(url, s):
    if SHOP == "picard": return picard(url, s)
    t = text(s)
    ptxt, prot, kcal = nutr(t)
    if SHOP == "auchan":
        i = s.find("BreadcrumbList")
        crumbs = re.findall(r'class="breadcrumbLabel" itemprop="name" content="([^"]*)"', s[i:i + 8000]) if i >= 0 else []
        rayon = " > ".join(html.unescape(c) for c in crumbs[:-1] if c != "Accueil")
        name = h1(s)
        br = re.search(r'"brand"\s*:\s*\{[^}]*"name"\s*:\s*"([^"]+)"', s)
        if br and br.group(1).lower() not in name.lower(): name = f"{name} ({html.unescape(br.group(1))})"
        ing = ing_after(t, r"Ingrédients\s*(?:\|\s*)*Ingrédients\s*:|Ingrédients\s*:") or ing_after(t, r"\|\s*Ingrédients\s*(?:\|\s*)+")
    elif SHOP == "leclerc":
        m = re.search(r'BreadcrumbList","itemListElement":(\[.*?\])\}', s)
        try: rayon = " > ".join(x["name"] for x in json.loads(m.group(1)) if x["name"] not in ("Accueil", "Univers non marchand")) if m else ""
        except Exception: rayon = ""
        name = h1(s)
        ing = ing_after(t, r"Ingrédients\s*:")
    else:  # biocoop
        m = re.search(r'"brand":"([^"]*)","category":"([^"]*)"', s)
        rayon = json.loads('"' + m.group(2) + '"').replace("/", " > ") if m else ""
        name = h1(s)
        if m:
            b = json.loads('"' + m.group(1) + '"')
            if b and b.lower() not in name.lower(): name = f"{name} ({b})"
        ing = ing_after(t, r"Composition et allergènes\s*(?:\|\s*)+Composition") or ing_after(t, r"Ingrédients\s*:")
    return {"url": url, "name": name, "rayon": rayon, "prot_txt": ptxt, "prot": prot, "kcal": kcal, "ing": ing[:3000], "img": image(s), "ean": ean(url, s)}

def discover():
    p = os.path.join(D, "urls.txt")
    if os.path.exists(p) and os.path.getsize(p):
        return [l.strip() for l in open(p, encoding="utf-8") if l.strip()]
    urls, seen = [], set()
    if SHOP == "picard":
        st, s, _ = get("https://www.picard.fr/sitemap_0.xml")
        urls = list(dict.fromkeys(u for u in re.findall(r"<loc>([^<]+)</loc>", s) if "/produits/" in u and re.search(r"-\d+\.html$", u)))
        if not urls: raise SystemExit("picard : plan du site vide")
        with open(p, "w", encoding="utf-8") as f: f.write("\n".join(urls) + "\n")
        return urls
    if SHOP == "biocoop":
        st, s, _ = get("https://www.biocoop.fr/sitemap.xml")
        urls = list(dict.fromkeys(u for u in re.findall(r"<loc>([^<]+)</loc>", s) if re.match(r"^https://www\.biocoop\.fr/[^/]+-[a-z]{2}\d{4}-000\.html$", u)))
        if not urls: raise SystemExit("biocoop : plan du site vide")
        with open(p, "w", encoding="utf-8") as f: f.write("\n".join(urls) + "\n")
        return urls
    if SHOP == "auchan":
        cats = ["oeufs-produits-laitiers/ca-n01", "boucherie-volaille-poissonnerie/ca-n02", "fruits-legumes/ca-n03", "surgeles/ca-n04",
                "epicerie-sucree/ca-n05", "epicerie-salee/ca-n06", "charcuterie-traiteur-pain/ca-n12", "boissons-sans-alcool/ca-n13"]
        base, pat = "https://www.auchan.fr/", r'href="(/[^"?#]+/pr-C[0-9A-Za-z-]+)"'
    else:
        cats = ["cat/alimentaire-marque-repere", "cat/alimentaire-bio-village", "cat/alimentaire-origine-du-gout", "cat/alimentaire-tradizioni-italia",
                "cat/alimentaire-eco-plus", "cat/alimentaire-nos-regions-ont-du-talent", "cat/alimentaire-chaque-jour-sans-gluten", "cat/alimentaire-natetvie"]
        base, pat = "https://www.e.leclerc/", r'href="(/fp/[a-z0-9-]+)"'
    for c in cats:
        page, empty = 1, 0
        while page <= 400:
            st, s, _ = get(base + c + (f"?page={page}" if page > 1 else ""))
            new = [u for u in dict.fromkeys(re.findall(pat, s)) if u not in seen]
            for u in new: seen.add(u); urls.append(base.rstrip("/") + u)
            log("discover", c, page, len(new), len(urls))
            if not new:
                empty += 1
                if empty >= 2 or st != 200: break
            else: empty = 0
            page += 1
    with open(p, "w", encoding="utf-8") as f: f.write("\n".join(urls) + "\n")
    return urls

def main():
    meta_p = os.path.join(D, "meta.json")
    meta = json.load(open(meta_p)) if os.path.exists(meta_p) else {}
    if meta.get("complete") and time.time() - meta["complete"] > REFRESH_DAYS * 86400:
        log("nouveau relevé (le précédent date de", round((time.time() - meta["complete"]) / 86400), "jours)")
        if os.path.exists(os.path.join(D, "pages.jsonl")): os.replace(os.path.join(D, "pages.jsonl"), os.path.join(D, "pages.old.jsonl"))
        if os.path.exists(os.path.join(D, "urls.txt")): os.remove(os.path.join(D, "urls.txt"))
        meta = {}
    urls = discover()
    out = os.path.join(D, "pages.jsonl"); done = set(); last = {}
    if os.path.exists(out):
        for l in open(out, encoding="utf-8"):
            try: r = json.loads(l); done.add(r["url"]); last[r["url"]] = r
            except Exception: pass
    # fiches à 4 g ou moins relevées sans ingrédients ou sans code-barres (ancien analyseur) : relues une fois, en premier
    redo = [u for u, r in last.items() if r.get("prot") is not None and r["prot"] <= 4 and not r.get("relu")
            and (not r.get("ing") or (SHOP in ("auchan", "picard") and not r.get("ean")))]
    todo = redo + [u for u in urls if u not in done]
    if redo: log("fiches sans ingrédients à relire :", len(redo))
    redo = set(redo)
    log("urls", len(urls), "done", len(done), "todo", len(todo))
    with open(out, "a", encoding="utf-8") as f:
        for n, u in enumerate(todo, 1):
            if DEADLINE and time.time() > DEADLINE:
                log("heure limite atteinte :", n - 1, "fiches relevées dans cette session"); return
            st, s, fin = get(u)
            rec = parse(u, s) if st == 200 and s else {"url": u, "status": st}
            if st != 200: rec["status"] = st
            if u in redo:
                rec["relu"] = 1
                if st != 200: rec = dict(last[u], relu=1)   # page indisponible : on garde l'ancien relevé
            f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
            if n % 100 == 0: log("pages", n, "/", len(todo))
    meta["complete"] = time.time(); json.dump(meta, open(meta_p, "w"))
    log("FINISHED")

if __name__ == "__main__":
    main()
