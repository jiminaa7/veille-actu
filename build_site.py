"""
build_site.py — Fabrique la version en ligne du site (des pages HTML fixes).

GitHub Pages ne peut héberger que des pages "fixes" (pas de Python côté serveur).
Ce script lit la base et écrit le site complet dans le dossier public/ :
  public/index.html              -> Accueil (tableau de bord)
  public/fil/                    -> Fil d'actu (filtres par thème et par source)
  public/recap/ et recap/AAAA-MM-JJ/ -> Récaps de 18h
  public/sources/                -> Sources
  public/favoris/                -> Favoris (à lire plus tard)
  public/parametres/             -> Paramètres
  public/data/articles.json      -> les articles des 7 derniers jours (lus par le JavaScript)
  public/style.css, public/app.js

Pour voir le site sur ton Mac :
    python preview.py
"""

import json
import os
import re
import shutil
from datetime import datetime, timezone

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape

from db import BASE_DIR, get_connection, init_db
from recap import PARIS, today_paris

OUTPUT_DIR = os.path.join(BASE_DIR, "public")
SITE_DAYS = 7  # nombre de jours d'articles sur le site

# Les 6 thèmes (même ordre et mêmes couleurs partout)
THEMES = [
    {"name": "Économie", "cls": "t-eco"},
    {"name": "Marchés", "cls": "t-markets"},
    {"name": "Géopolitique", "cls": "t-geo"},
    {"name": "France", "cls": "t-france"},
    {"name": "International", "cls": "t-intl"},
    {"name": "Tech & énergie", "cls": "t-tech"},
]
# Les cartes "Que veux-tu explorer aujourd'hui ?"
ZONES = [
    {"name": "Europe", "emoji": "🇪🇺", "cls": "t-france"},
    {"name": "Asie", "emoji": "🏯", "cls": "t-geo"},
    {"name": "Amériques", "emoji": "🗽", "cls": "t-intl"},
    {"name": "Afrique", "emoji": "🌍", "cls": "t-eco"},
    {"name": "Énergie", "emoji": "⚡", "cls": "t-tech"},
    {"name": "Commerce international", "emoji": "🚢", "cls": "t-markets"},
]
THEME_CLASS = {t["name"]: t["cls"] for t in THEMES}

env = Environment(
    loader=FileSystemLoader(os.path.join(BASE_DIR, "site_templates")),
    autoescape=select_autoescape(["html"]),
)


def paris_time(value):
    """Date UTC de la base -> texte en heure de Paris, ex. 27/11/2026 11:25."""
    if not value:
        return ""
    dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return dt.astimezone(PARIS).strftime("%d/%m/%Y %H:%M")


def date_fr(day):
    return f"{day[8:10]}/{day[5:7]}/{day[0:4]}"


env.filters["paris_time"] = paris_time
env.filters["date_fr"] = date_fr


def github_repo_url():
    """Adresse du dépôt GitHub (connue automatiquement quand le script tourne sur GitHub)."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    return f"https://github.com/{repo}" if repo else ""


def write_page(relative_path, template, **context):
    """Écrit une page HTML dans public/ (en créant les dossiers si besoin)."""
    path = os.path.join(OUTPUT_DIR, relative_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    depth = relative_path.count("/")
    context["root"] = "../" * depth if depth else "./"  # chemin vers la racine du site
    context["repo_url"] = github_repo_url()
    # Adresse du mini-serveur Cloudflare (réglée sur GitHub ; vide sur ton Mac = API locale de preview.py)
    context["api_url"] = os.environ.get("WORKER_URL", "").strip().rstrip("/")
    context["updated_at"] = datetime.now(PARIS).strftime("%d/%m/%Y à %H:%M")
    with open(path, "w", encoding="utf-8") as f:
        f.write(env.get_template(template).render(**context))


def article_to_json(row):
    """Transforme une ligne de la base en petit objet pour le JavaScript."""
    keys = row.keys()
    local = paris_time(row["published_at"])
    return {
        "id": row["id"],
        "t": row["title"],
        "l": row["link"],
        "s": row["source"],
        "d": local,
        "day": f"{local[6:10]}-{local[3:5]}-{local[0:2]}",
        "r": row["summary"] or "",
        "c": "" if row["summary"] else (row["description"] or "")[:300],
        # Champs ajoutés à l'étape 2 (vides tant qu'ils n'existent pas)
        "theme": row["theme"] if "theme" in keys else "",
        "zone": row["zone"] if "zone" in keys else "",
        "img": row["image"] if "image" in keys else "",
        "imp": (row["importance"] or 0) if "importance" in keys else 0,
    }


def to_json(value):
    """Donnée Python -> JSON qu'on peut placer sans risque dans une balise <script>."""
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def speech_text(markdown_text):
    """Transforme le récap (Markdown) en texte agréable à écouter : sans symboles ni sources."""
    lines = []
    for line in markdown_text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            lines.append(line.lstrip("# ").rstrip(".") + ".")
        else:
            line = re.sub(r"^[-*]\s*", "", line)
            line = re.sub(r"\s*\([^()]*\)\s*\.?$", "", line)  # enlève "(Le Monde, BBC)" en fin de ligne
            line = line.replace("**", "")
            lines.append(line.rstrip(".") + ".")
    return " ".join(lines)


def build_site():
    init_db()
    conn = get_connection()
    rows = conn.execute(
        f"""
        SELECT a.*, s.name AS source
        FROM articles a JOIN sources s ON s.id = a.source_id
        WHERE a.published_at >= datetime('now', '-{SITE_DAYS} days')
        ORDER BY a.published_at DESC
        """
    ).fetchall()
    sources = conn.execute(
        """
        SELECT s.name, s.url, COUNT(a.id) AS nb_articles
        FROM sources s LEFT JOIN articles a ON a.source_id = s.id
        GROUP BY s.id ORDER BY s.name
        """
    ).fetchall()
    recaps = conn.execute("SELECT day, content, created_at FROM recaps ORDER BY day DESC").fetchall()
    quiz_row = conn.execute("SELECT * FROM quizzes ORDER BY day DESC LIMIT 1").fetchone()
    conn.close()

    articles = [article_to_json(r) for r in rows]
    today = [a for a in articles if a["day"] == today_paris()]

    # Compteurs pour les anneaux de thème et les cartes "Explorer" (articles du jour)
    themes = []
    for t in THEMES:
        count = sum(1 for a in today if a["theme"] == t["name"])
        themes.append(dict(t, count=count, pct=round(100 * count / len(today)) if today else 0))
    zones = [dict(z, count=sum(1 for a in articles if a["zone"] == z["name"])) for z in ZONES]

    # À la une : l'article du jour le plus important (note de l'IA), avec image et résumé si possible
    pool = today or articles
    def score(a):
        return (a["imp"], bool(a["img"]), bool(a["r"]), a["d"][6:10] + a["d"][3:5] + a["d"][0:2] + a["d"][11:])
    headline = max(pool, key=score) if pool else None
    if headline:
        headline = dict(headline, cls=THEME_CLASS.get(headline["theme"], "t-none"))

    # On repart d'un dossier propre
    shutil.rmtree(OUTPUT_DIR, ignore_errors=True)
    os.makedirs(os.path.join(OUTPUT_DIR, "data"))
    for name in ("style.css", "app.js"):
        shutil.copy(os.path.join(BASE_DIR, "static", name), os.path.join(OUTPUT_DIR, name))
    with open(os.path.join(OUTPUT_DIR, "data", "articles.json"), "w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, separators=(",", ":"))

    common = dict(themes=themes, zones=zones)
    # Quiz du jour (le plus récent) et texte du récap à lire à voix haute
    quiz = None
    if quiz_row:
        link = next((a["l"] for a in articles if a["id"] == quiz_row["article_id"]), "")
        quiz = {"day": quiz_row["day"], "question": quiz_row["question"], "choices": json.loads(quiz_row["choices"]),
                "answer": quiz_row["answer"], "explanation": quiz_row["explanation"], "link": link}
    recap_audio = {"day": recaps[0]["day"], "text": speech_text(recaps[0]["content"])} if recaps else None

    write_page("index.html", "index.html", page="home", headline=headline,
               quiz_json=to_json(quiz), recap_audio_json=to_json(recap_audio), **common)
    write_page("fil/index.html", "fil.html", page="fil",
               sources=sorted({a["s"] for a in articles}), **common)
    write_page("sources/index.html", "sources.html", page="sources", sources=sources)
    write_page("favoris/index.html", "favoris.html", page="favoris")
    write_page("parametres/index.html", "parametres.html", page="parametres")

    days = [r["day"] for r in recaps]
    for i, r in enumerate(recaps):
        context = dict(page="recap", recap=r, content_html=markdown.markdown(r["content"]), days=days,
                       recap_audio_json=to_json({"day": r["day"], "text": speech_text(r["content"])}))
        write_page(f"recap/{r['day']}/index.html", "recap.html", **context)
        if i == 0:
            write_page("recap/index.html", "recap.html", **context)
    if not recaps:
        write_page("recap/index.html", "recap.html", page="recap", recap=None, content_html=None, days=[],
                   recap_audio_json="null")

    print(f"Site généré dans {OUTPUT_DIR} : {len(articles)} articles, {len(recaps)} récaps.")


if __name__ == "__main__":
    build_site()
