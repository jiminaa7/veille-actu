"""
recap.py — Génère le récap quotidien : "ce qui s'est passé dans le monde aujourd'hui".

Fonctionnement :
  1. on prend les articles publiés aujourd'hui (journée à l'heure de Paris) ;
  2. on en garde une sélection équilibrée entre les sources (sinon les sources
     très bavardes comme Google News prendraient toute la place) ;
  3. on envoie leurs titres à Groq, qui rédige un récap classé par thème ;
  4. on enregistre le récap dans la base (un par jour, il est remplacé si on
     le régénère le même jour).

Lancer à la main :
    python recap.py              (récap d'aujourd'hui)
    python recap.py 2026-11-26   (récap d'un autre jour)
"""

import os
import re
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from db import get_connection, init_db
from summarizer import get_client

load_dotenv()

PARIS = ZoneInfo("Europe/Paris")

# Pour le récap (1 seule demande par jour), on utilise le modèle le plus puissant :
# il synthétise beaucoup mieux qu'un petit modèle.
RECAP_MODEL = os.environ.get("GROQ_RECAP_MODEL") or "openai/gpt-oss-120b"
MAX_BULLETS = 6  # nombre maximum de puces par section

# Limites pour rester dans l'offre gratuite de Groq (taille maximale d'une demande)
MAX_PER_SOURCE = 12
MAX_ARTICLES = 160

THEMES = ["Économie", "Marchés", "Géopolitique", "France", "International", "Tech & énergie"]

PROMPT = f"""Tu es l'assistant de veille d'une étudiante en business international et géopolitique.
À partir de la liste de titres d'articles du jour ci-dessous, rédige en français le récap de
"ce qui s'est passé dans le monde aujourd'hui".

Format attendu (Markdown), exactement dans cet ordre :

## L'essentiel du jour
3 puces : les 3 informations les plus importantes de la journée.

Puis une section par thème, avec ces titres exacts : {", ".join("## " + t for t in THEMES)}.
Dans chaque section : 3 à {MAX_BULLETS} puces maximum. Chaque puce = une phrase claire et
factuelle, suivie de la ou des sources entre parenthèses, ex. "(Le Monde)". Regroupe les
articles qui parlent du même sujet en une seule puce. Si un thème n'a aucune actualité,
écris "- Rien de marquant aujourd'hui."

Règles :
- utilise uniquement les informations des titres fournis, n'invente rien, n'interprète pas
  au-delà de ce que dit le titre ;
- chaque information n'apparaît qu'UNE seule fois dans tout le récap (hors "L'essentiel du jour") :
  range-la dans le thème le plus pertinent ;
- choisis les informations les plus importantes pour comprendre l'actualité mondiale ;
- pas d'introduction ni de conclusion."""


def today_paris():
    return datetime.now(PARIS).strftime("%Y-%m-%d")


def day_range_utc(day):
    """Début et fin (en UTC) d'une journée à l'heure de Paris."""
    start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=PARIS)
    end = start + timedelta(days=1)
    fmt = "%Y-%m-%d %H:%M:%S"
    return start.astimezone(timezone.utc).strftime(fmt), end.astimezone(timezone.utc).strftime(fmt)


def select_articles(day):
    """Sélectionne les articles du jour, en équilibrant les sources."""
    start, end = day_range_utc(day)
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT a.title, a.theme, s.name AS source_name
        FROM articles a JOIN sources s ON s.id = a.source_id
        WHERE a.published_at >= ? AND a.published_at < ?
        ORDER BY a.published_at DESC
        """,
        (start, end),
    ).fetchall()
    conn.close()

    # Regroupe par source (les plus récents d'abord), max MAX_PER_SOURCE par source
    by_source = OrderedDict()
    for row in rows:
        items = by_source.setdefault(row["source_name"], [])
        if len(items) < MAX_PER_SOURCE:
            items.append(row)

    # Prend un article de chaque source à tour de rôle, jusqu'à MAX_ARTICLES
    selection = []
    while len(selection) < MAX_ARTICLES and any(by_source.values()):
        for items in by_source.values():
            if items and len(selection) < MAX_ARTICLES:
                selection.append(items.pop(0))
    return selection, len(rows)


def clean_recap(text):
    """Garde-fou : supprime les puces répétées et limite le nombre de puces par section."""
    lines, seen, bullets_in_section = [], set(), 0
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            bullets_in_section = 0
            lines.append(stripped)
        elif stripped.startswith(("-", "*")):
            key = re.sub(r"\W+", " ", stripped.lower()).strip()
            if key in seen or bullets_in_section >= MAX_BULLETS:
                continue
            seen.add(key)
            bullets_in_section += 1
            # "(Le Monde, Le Monde)" -> "(Le Monde)"
            stripped = re.sub(
                r"\(([^()]+)\)\s*\.?\s*$",
                lambda m: "(" + ", ".join(dict.fromkeys(s.strip() for s in m.group(1).split(","))) + ")",
                stripped,
            )
            lines.append(stripped)
        elif stripped:
            lines.append(stripped)
        else:
            lines.append("")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def generate_recap(day=None, verbose=True):
    """Génère et enregistre le récap d'une journée. Renvoie le texte (ou None)."""
    init_db()
    day = day or today_paris()
    client = get_client()
    if client is None:
        raise RuntimeError("Clé GROQ_API_KEY absente du fichier .env")

    articles, total = select_articles(day)
    if not articles:
        raise RuntimeError(f"Aucun article trouvé pour le {day}. Lance d'abord une récupération des flux.")
    if verbose:
        print(f"{total} articles le {day}, {len(articles)} sélectionnés pour le récap…")

    # Nom court du média : "Le Monde - À la une" -> "Le Monde", "Reuters (via Google News)" -> "Reuters"
    def short(name):
        return re.sub(r"\s*( - |\().*$", "", name)

    # Chaque ligne indique la source et le thème déjà attribué par l'IA (aide au classement)
    titles = "\n".join(f"- [{short(a['source_name'])}] [{a['theme'] or '?'}] {a['title']}" for a in articles)
    response = client.chat.completions.create(
        model=RECAP_MODEL,
        messages=[
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": f"Articles du {day} :\n{titles}"},
        ],
        temperature=0.3,
        reasoning_effort="low",
        reasoning_format="hidden",
        max_tokens=4000,
    )
    content = clean_recap(response.choices[0].message.content)

    conn = get_connection()
    conn.execute(
        """
        INSERT INTO recaps (day, content) VALUES (?, ?)
        ON CONFLICT(day) DO UPDATE SET content = excluded.content, created_at = datetime('now')
        """,
        (day, content),
    )
    conn.commit()
    conn.close()
    return content


if __name__ == "__main__":
    import sys

    text = generate_recap(sys.argv[1] if len(sys.argv) > 1 else None)
    print()
    print(text)
