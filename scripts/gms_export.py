"""Extrait d'un relevé d'enseigne (pages.old.jsonl puis pages.jsonl, le plus récent l'emporte) les produits à 4 g de protéines
ou moins pour 100 g, au format commun de data/gms/<enseigne>.jsonl.
Usage : python3 scripts/gms_export.py <dossier du relevé de l'enseigne> <fichier de sortie>"""
import json, sys, os
src, dst = sys.argv[1], sys.argv[2]
rec = {}
for name in ("pages.old.jsonl", "pages.jsonl"):
    p = os.path.join(src, name)
    if not os.path.exists(p): continue
    for l in open(p, encoding="utf-8"):
        try: r = json.loads(l)
        except ValueError: continue
        if r.get("status") or not r.get("name"): continue
        rec[r["url"]] = r
rows = []
for r in rec.values():
    # un produit à plusieurs composants (Picard : plat + sauce…) donne une ligne par composant
    for x in (r.get("subs") or [r]):
        if x.get("prot") is not None and x["prot"] <= 4:
            rows.append({"url":r["url"], "name":r["name"], "sous":x.get("sous") or "", "rayon":r.get("rayon") or "", "prot":x["prot"], "prot_txt":x.get("prot_txt") or "", "kcal":x.get("kcal"), "ing":(r.get("ing") or "")[:1500], "img":r.get("img") or "", "ean":r.get("ean") or ""})
if not rows and not rec: sys.exit(0)   # rien de relevé : on garde l'ancien fichier
os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
with open(dst, "w", encoding="utf-8") as f:
    for r in sorted(rows, key=lambda x: (x["url"], x["sous"])): f.write(json.dumps(r, ensure_ascii=False) + "\n")
import datetime
meta_p = os.path.join(src, "meta.json"); m = json.load(open(meta_p)) if os.path.exists(meta_p) else {}
json.dump({"src": "site", "date": datetime.date.today().isoformat(), "fiches": len(rec), "complet": bool(m.get("complete"))}, open(dst.replace(".jsonl", ".meta.json"), "w"))
print(dst, ":", len(rows), "produits à 4 g ou moins sur", len(rec), "fiches relevées")
