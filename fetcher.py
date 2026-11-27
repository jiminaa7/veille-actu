"""
fetcher.py — Récupère les articles de tous les flux RSS et les enregistre dans la base.

Pour chaque source :
  1. on télécharge le flux RSS (avec un délai maximum, pour ne pas bloquer si un site est lent) ;
  2. on lit chaque article (titre, lien, date, chapeau) ;
  3. on l'ajoute à la base, sauf s'il y est déjà (même lien = doublon ignoré) ;
  4. on ignore les articles trop anciens (plus de MAX_AGE_DAYS jours).

Si une source ne répond pas, on passe à la suivante sans tout arrêter.

Lancer à la main :
    python fetcher.py
"""

import calendar
import html
import re
from datetime import datetime, timedelta, timezone

import feedparser
import requests

from db import get_connection, init_db

# On ignore les articles publiés il y a plus de X jours
# (certains flux, comme The Economist, renvoient des articles vieux de plusieurs années).
MAX_AGE_DAYS = 3

# Délai maximum d'attente pour chaque flux (en secondes)
TIMEOUT = 20

# Nombre maximum d'articles pris par source à chaque passage (les plus récents).
# Google News en renvoie 100 d'un coup : sans limite, ils noieraient les autres sources
# et épuiseraient le quota gratuit de l'IA.
MAX_PER_SOURCE = 25

# Certains sites refusent les requêtes qui ne ressemblent pas à un navigateur
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
}


def clean_text(raw, max_length=1000):
    """Enlève les balises HTML du chapeau et le raccourcit."""
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw)       # supprime les balises <p>, <img>, etc.
    text = html.unescape(text)                  # transforme &eacute; en é, etc.
    text = re.sub(r"\s+", " ", text).strip()    # supprime les espaces en trop
    return text[:max_length]


def entry_date(entry):
    """Renvoie la date de publication de l'article en UTC (ou None si absente)."""
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)


def entry_image(entry):
    """Trouve l'image de l'article dans le flux RSS (ou None s'il n'y en a pas).

    Selon les médias, l'image se trouve à des endroits différents :
    media:content (Le Monde, Courrier international), media:thumbnail (BBC, FT,
    France 24), pièce jointe "enclosure" ou balise <img> dans le texte (BFM).
    """
    url = None
    for media in entry.get("media_content", []):
        if media.get("url") and media.get("medium", "image") == "image":
            url = media["url"]
            break
    if not url and entry.get("media_thumbnail"):
        url = entry["media_thumbnail"][0].get("url")
    if not url:
        for link in entry.get("links", []):
            if link.get("rel") == "enclosure" and link.get("type", "").startswith("image"):
                url = link.get("href")
                break
    if not url:
        html_text = entry.get("summary", "") + "".join(c.get("value", "") for c in entry.get("content", []))
        match = re.search(r'<img[^>]+src="([^"]+)"', html_text)
        if match:
            url = html.unescape(match.group(1))
    if not url or not url.startswith("http"):
        return None
    # La BBC fournit de toutes petites vignettes (240 px) : on demande une version plus grande
    url = url.replace("/ace/standard/240/", "/ace/standard/800/")
    return url


def fetch_source(conn, source):
    """Récupère une source. Renvoie le nombre de nouveaux articles ajoutés."""
    response = requests.get(source["url"], headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()  # déclenche une erreur si le site répond 403, 404, 500…
    feed = feedparser.parse(response.content)

    now = datetime.now(timezone.utc)
    limit = now - timedelta(days=MAX_AGE_DAYS)
    added = 0

    for entry in feed.entries[:MAX_PER_SOURCE]:
        title = clean_text(entry.get("title"), 500)
        link = entry.get("link")
        if not title or not link:
            continue

        if "news.google.com" in source["url"]:
            # Google News ajoute " - Nom du média" à la fin des titres : on l'enlève
            title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title)

        published = entry_date(entry) or now
        if published < limit:
            continue

        image = entry_image(entry)
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO articles (source_id, title, link, published_at, description, image)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                source["id"],
                title,
                link,
                published.strftime("%Y-%m-%d %H:%M:%S"),
                clean_text(entry.get("summary")),
                image,
            ),
        )
        added += cursor.rowcount  # 1 si ajouté, 0 si doublon ignoré
        if cursor.rowcount == 0 and image:
            # Article déjà connu : on complète son image si elle manquait
            conn.execute("UPDATE articles SET image = ? WHERE link = ? AND image IS NULL", (image, link))

    conn.commit()
    return added


def fetch_all(verbose=True):
    """Récupère toutes les sources. Renvoie le nombre total de nouveaux articles."""
    init_db()
    conn = get_connection()
    sources = conn.execute("SELECT * FROM sources ORDER BY name").fetchall()
    total = 0

    for source in sources:
        try:
            added = fetch_source(conn, source)
            total += added
            if verbose:
                print(f"  OK     {added:>4} nouveaux  {source['name']}")
        except Exception as error:
            # Une source en panne ne doit pas bloquer les autres
            if verbose:
                print(f"  ERREUR            {source['name']} -> {error}")

    conn.close()
    if verbose:
        print(f"Terminé : {total} nouveaux articles ajoutés.")
    return total


if __name__ == "__main__":
    print("Récupération des flux RSS…")
    fetch_all()
