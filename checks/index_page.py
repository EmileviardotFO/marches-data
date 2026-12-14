"""Régénère docs/index.md : liens vers les derniers rapports (GitHub Pages, lisible sur iPhone même Mac éteint)."""
import pathlib
from mdata.util import today
d = pathlib.Path("docs/rapports")
def latest(sub, n=10): return sorted((d / sub).glob("*.md"), reverse=True)[:n] if (d / sub).exists() else []
L = ["# Marchés — santé des données", "", f"Mis à jour le {today()}. Ce site public ne contient que des indicateurs techniques (volumes, fraîcheur, couverture).",
     "Les screeners et tout cours de marché restent privés : stockage R2 et coffre Obsidian « cerveau ».", "", "## Santé des données"] + [f"- [{p.stem}](rapports/sante/{p.stem}.html)" for p in latest("sante")]
pathlib.Path("docs/index.md").write_text("\n".join(L) + "\n")
