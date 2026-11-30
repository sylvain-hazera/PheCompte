"""Génère src/guide-parents.html depuis docs-src/guide-parents.md (texte du document « guide pour les parents »).
Usage : python3 scripts/guide_parents.py   (nécessite le paquet markdown)"""
import pathlib, markdown
root = pathlib.Path(__file__).resolve().parent.parent
body = markdown.markdown((root / "docs-src/guide-parents.md").read_text(encoding="utf-8"), extensions=["tables", "sane_lists"], tab_length=4)
body = body.replace("<table>", '<div class="scroll"><table>').replace("</table>", "</table></div>")
tpl = (root / "src/guide.tpl.html").read_text(encoding="utf-8")
out = tpl.replace("{{TITLE}}", "PhéCompte : guide pour les parents").replace("{{BODY}}", body).replace("<title>Guide PhéCompte</title>", "<title>Guide parents PhéCompte</title>")
(root / "src/guide-parents.html").write_text(out, encoding="utf-8")
print("ok", len(body))
