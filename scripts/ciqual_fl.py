"""Fruits et légumes absents des listes aPhetit / SFEIM, calculés d'après Ciqual 2020 (Anses).

Usage : python3 scripts/ciqual_fl.py [script-table-ciqual.sql]
Sans argument, télécharge la copie de la table Ciqual 2020 publiée sur data.gouv.fr
(le site de l'Anses a déplacé ses fichiers). Écrit data/fruits-legumes-ciqual.json.

Ciqual ne donne pas la phénylalanine. Elle est estimée à partir des protéines, de façon prudente :
- fruits 38 mg de Phé par g de protéines, légumes 45 mg : pour 3 aliments sur 4 de la liste SFEIM 2009,
  la Phé réelle est inférieure (rapport Phé SFEIM / protéines Ciqual des mêmes aliments) ;
- si l'aliment est une forme d'un aliment déjà mesuré dans la liste (abricot sec / abricot, compote / pomme…),
  la valeur mesurée est aussi ramenée aux protéines Ciqual des deux formes, et le calcul garde la plus prudente
  des deux estimations (le plus petit poids pour une part) ;
- « moins de 0,5 g » de protéines est compté 0,5 g.
Les repères en portion sont des poids moyens approximatifs (pas des données Ciqual).
"""
import json, pathlib, re, sqlite3, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
URL = "https://static.data.gouv.fr/resources/table-de-composition-nutritionnelle-des-aliments-ciqual/20240501-180152/script-table-ciqual.sql"
FAC = {"F": 38, "L": 45}

# code Ciqual : (nom affiché, rubrique F/L, aliment parent de la liste PhéCompte, unité, poids d'une unité en g, remarque)
LISTE = {
    13011: ("Datte sèche", "F", None, "datte", 7, "1 datte Deglet Nour sans noyau ≈ 7 g ; 1 datte Medjool ≈ 20 g"),
    13042: ("Pruneau", "F", "Prune", "pruneau", 8, "pruneau sans noyau"),
    13001: ("Abricot sec", "F", "Abricot", "abricot sec", 8, ""),
    13623: ("Abricot sec moelleux", "F", "Abricot", "abricot sec", 10, ""),
    13013: ("Figue sèche", "F", "Figue", "figue sèche", 20, ""),
    13046: ("Raisins secs", "F", "Raisins", "c. à soupe", 10, ""),
    13089: ("Banane séchée", "F", "Banane", None, None, ""),
    13111: ("Pomme séchée", "F", "Pomme", "rondelle", 3, ""),
    13178: ("Cranberries séchées sucrées", "F", None, "c. à soupe", 10, ""),
    13051: ("Mélange de fruits exotiques séchés", "F", None, None, None, ""),
    13080: ("Tamarin", "F", None, None, None, "pulpe"),
    13440: ("Jacque (fruit du jacquier)", "F", None, None, None, "pulpe"),
    13056: ("Chérimole (anone)", "F", None, None, None, "pulpe"),
    13529: ("Durian", "F", None, None, None, "pulpe"),
    13552: ("Longane", "F", None, "longane", 5, "pulpe"),
    13427: ("Mangue moussache", "F", "Mangue", None, None, "pulpe"),
    13426: ("Mangue bassignac", "F", "Mangue", None, None, "pulpe"),
    13110: ("Griotte", "F", "Cerise", "griotte", 5, "sans noyau"),
    13113: ("Canneberge (cranberry) fraîche", "F", None, "c. à soupe", 10, ""),
    13061: ("Feijoa", "F", None, "feijoa", 30, "pulpe"),
    13077: ("Ramboutan", "F", None, "ramboutan", 10, "pulpe"),
    13405: ("Chadèque", "F", None, None, None, "pulpe"),
    13403: ("Caïmite", "F", None, None, None, "pulpe"),
    13187: ("Purée de pommes sans sucres ajoutés", "F", "Pomme", "gourde", 90, "une gourde ou coupelle fait souvent 90 à 100 g"),
    13038: ("Compote de pomme", "F", "Pomme", "coupelle", 100, ""),
    13151: ("Compote de pomme allégée en sucres", "F", "Pomme", "coupelle", 100, ""),
    13108: ("Compote (tous fruits)", "F", None, "coupelle", 100, ""),
    13109: ("Compote allégée en sucres (tous fruits)", "F", None, "coupelle", 100, ""),
    13153: ("Purée de fruits sans sucres ajoutés (tous fruits)", "F", None, "gourde", 90, "une gourde ou coupelle fait souvent 90 à 100 g"),
    13998: ("Coulis de fruits rouges", "F", None, "c. à soupe", 15, ""),
    13134: ("Salade de fruits frais", "F", None, None, None, ""),
    20217: ("Roquette", "L", None, "poignée", 10, ""),
    20272: ("Mesclun (jeunes pousses)", "L", "Laitue", "poignée", 15, ""),
    20123: ("Batavia", "L", "Laitue", None, None, ""),
    20288: ("Sucrine", "L", "Laitue", None, None, ""),
    20295: ("Salade feuille de chêne", "L", "Laitue", None, None, ""),
    20054: ("Cardon cru", "L", None, None, None, ""),
    20241: ("Cardon cuit", "L", None, None, None, ""),
    20283: ("Salicorne", "L", None, None, None, ""),
    20158: ("Tétragone cuite", "L", None, None, None, ""),
    20051: ("Macédoine de légumes en conserve", "L", None, None, None, "égouttée"),
    20267: ("Printanière de légumes surgelée", "L", None, None, None, "haricots verts, carottes, pomme de terre, petits pois, oignons"),
    20265: ("Julienne de légumes surgelée", "L", None, None, None, ""),
    20266: ("Légumes pour ratatouille surgelés", "L", None, None, None, ""),
    20496: ("Légumes pour couscous surgelés, crus", "L", None, None, None, ""),
    20497: ("Légumes pour couscous, cuits", "L", None, None, None, ""),
    20828: ("Massissi", "L", None, None, None, "pulpe crue"),
    20834: ("Ti-nain (banane verte cuite)", "L", "Banane plantain", None, None, ""),
    20827: ("Kamanioc cuit", "L", None, None, None, ""),
    4000: ("Tapioca (perles du Japon), cru", "L", None, "c. à soupe", 12, "poids sec, avant cuisson"),
}


def ciqual(sql_path):
    s = pathlib.Path(sql_path).read_text(encoding="utf-8").replace("INT AUTO_INCREMENT PRIMARY KEY", "INTEGER PRIMARY KEY")
    db = sqlite3.connect(":memory:"); db.executescript("BEGIN;" + s + ";COMMIT;")
    num = lambda v: (lambda x: float(x) if re.fullmatch(r"[\d.]+", x) else None)((v or "").replace(",", ".").replace("<", "").strip())
    out = {}
    def nut(v):   # pour les calories calculées : « < x » compte x/2, « - » compte 0 (comme data/kcal-fruits-legumes.json)
        v = (v or "").strip()
        return num(v) / 2 if v.startswith("<") and num(v) is not None else num(v) or 0
    for code, nom, p, kue, kj, g, l, fi, al, ao, po in db.execute("select alim_code, alim_nom_fr, Protéines_N_x_facteur_de_Jones_g_100_g, "
            "Energie_Règlement_UE_N_1169_2011_kcal_100_g, Energie_N_x_facteur_Jones_avec_fibres_kcal_100_g, Glucides_g_100_g, Lipides_g_100_g, "
            "Fibres_alimentaires_g_100_g, Alcool_g_100_g, Acides_organiques_g_100_g, Polyols_totaux_g_100_g from db_ciqual"):
        k = num(kue) if num(kue) is not None else num(kj); calc = k is None
        if calc:   # énergie non publiée : calculée selon le règlement UE 1169/2011
            k = round(4 * nut(p) + 4 * nut(g) + 9 * nut(l) + 2 * nut(fi) + 7 * nut(al) + 3 * nut(ao) + 2.4 * nut(po), 1)
        out[code] = {"nom": nom, "prot": num(p), "lt": (p or "").strip().startswith("<"), "kcal": k, "kcal_calc": calc}
    return out


def main(sql=None):
    if not sql:
        sql = ROOT / "data/.ciqual-2020.sql"
        if not sql.exists(): urllib.request.urlretrieve(URL, sql)
    c = ciqual(sql)
    data = (ROOT / "src/data.js").read_text(encoding="utf-8")
    alim = {a[1]: a for a in json.loads(re.search(r"const ALIMENTS=(\[.*?\]);", data, re.S).group(1))}
    kfl = json.loads((ROOT / "data/kcal-fruits-legumes.json").read_text(encoding="utf-8"))["aliments"]
    rows = []
    for code, (nom, cat, parent, unit, uw, rq) in LISTE.items():
        o = c[code]; p = max(o["prot"], 0.5) if o["lt"] else o["prot"]
        phe = p * FAC[cat]; how = f"{FAC[cat]} mg de Phé par g de protéines"
        if parent:
            a = alim[parent]; pp = c[kfl["a%d" % a[0]]["code"]]["prot"]
            phe2 = 2000 / a[2] * p / pp
            if phe2 > phe: phe, how = phe2, f"valeur SFEIM de « {parent} » ramenée aux protéines Ciqual"
        w = 2000 / phe; w = round(w) if w < 20 else 5 * round(w / 5)
        rows.append({"code": code, "n": nom, "c": cat, "w": w, "t": 2 if w <= 65 else 1 if w <= 115 else 0,
                     "kcal": o["kcal"], **({"kcal_calc": True} if o["kcal_calc"] else {}), "prot": o["prot"], "lt": o["lt"], "ciq": o["nom"], "calc": how,
                     **({"unit": unit, "uw": uw} if unit else {}), **({"rq": rq} if rq else {})})
    rows.sort(key=lambda r: (r["c"], r["n"]))
    out = {"source": "Anses, table Ciqual 2020 (copie data.gouv.fr), licence ouverte Etalab. Phé estimée à partir des protéines (voir scripts/ciqual_fl.py) : valeurs calculées, à valider avec la diététicienne.",
           "aliments": rows}
    (ROOT / "data/fruits-legumes-ciqual.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows: print(r["c"], r["n"], r["w"], r["calc"], sep=" | ")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
