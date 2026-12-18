#!/usr/bin/env python3
"""Complète data/gms/images.json (adresse de la fiche -> photo du produit) pour les produits à 4 g ou moins
dont la photo n'a pas encore été relevée. Leclerc : la photo se déduit du code-barres (media.e.leclerc/<EAN>).
Usage : python3 scripts/gms_images.py [enseigne ...]"""
import sys, json, re, time, html, pathlib, urllib.request, urllib.error
ROOT = pathlib.Path(__file__).resolve().parent.parent
IMG = ROOT / "data/gms/images.json"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

def page_img(s):
    m = re.search(r'<meta property="og:image" content="([^"]+)"', s)
    if m: return html.unescape(m.group(1))
    m = re.search(r'"image"\s*:\s*\[?\s*"(https://[^"]+)"', s)
    return json.loads('"' + m.group(1) + '"') if m else ""

def ean_img(url):
    m = re.search(r"-(\d{8,14})$", url)
    return f"https://media.e.leclerc/{m.group(1)}" if m and "e.leclerc" in url else ""

def main(shops):
    imgs = json.loads(IMG.read_text()) if IMG.exists() else {}
    for shop in shops:
        f = ROOT / f"data/gms/{shop}.jsonl"
        if not f.exists(): continue
        urls = sorted({json.loads(l)["url"] for l in f.open(encoding="utf-8") if l.strip()})
        todo = [u for u in urls if not imgs.get(u)]
        print(shop, len(todo), "photos à relever", flush=True)
        delay = 30 if shop == "biocoop" else 1.6
        for i, u in enumerate(todo):
            if ean_img(u): imgs[u] = ean_img(u); continue
            try:
                req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "fr-FR"})
                with urllib.request.urlopen(req, timeout=60) as r: s = r.read().decode("utf-8", "replace")
                im = page_img(s)
                if im: imgs[u] = im
            except urllib.error.HTTPError as e:
                print("http", e.code, u, flush=True)
                if e.code == 403: break
            except Exception as e: print("err", type(e).__name__, u, flush=True)
            if i % 25 == 0: IMG.write_text(json.dumps(imgs, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8"); print(shop, i, flush=True)
            time.sleep(delay)
        IMG.write_text(json.dumps(imgs, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    print("fini :", len(imgs), "photos", flush=True)

if __name__ == "__main__": main(sys.argv[1:] or ["leclerc", "picard", "biocoop", "auchan"])
