"""
summarizer.py — Résume les articles en français avec l'IA de Groq.

- La clé API est lue dans le fichier .env (côté serveur) : elle n'apparaît
  jamais dans le navigateur.
- On résume les articles importants (note ≥ 3) qui ont un vrai chapeau, les plus
  importants d'abord (le quota gratuit de Groq est de 200 000 jetons par jour et par modèle).
- Si un résumé échoue, l'article reste affiché sans résumé ; on réessaiera
  au prochain passage (3 essais maximum par article).
- On fait une petite pause entre chaque article pour rester dans les limites
  de l'offre gratuite de Groq.

Lancer à la main :
    python summarizer.py
"""

import os
import time

from dotenv import load_dotenv
from groq import Groq, RateLimitError

from db import get_connection, init_db

load_dotenv()

# Modèle Groq utilisé (rapide et bon en français).
# Si Groq le retire un jour, on peut en changer en ajoutant GROQ_MODEL=... dans le .env
# (liste des modèles : https://console.groq.com/docs/models).
MODEL = os.environ.get("GROQ_MODEL") or "openai/gpt-oss-20b"
# Nombre maximum d'articles résumés par passage
MAX_PER_RUN = 100
# Pause entre deux appels (secondes) : la limite gratuite est de 8 000 jetons par minute
PAUSE = 6
MAX_FAILURES = 3

PROMPT = (
    "Tu es un assistant de veille d'actualité pour une étudiante en business "
    "international et géopolitique. Résume l'article ci-dessous en français, "
    "en 2 ou 3 phrases claires et factuelles. Utilise uniquement les informations "
    "fournies, n'invente rien. Si seuls le titre et quelques mots sont disponibles, "
    "écris une seule phrase. Réponds uniquement avec le résumé, sans introduction."
)


def get_client():
    """Crée le client Groq, ou renvoie None si la clé est absente."""
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        return None
    return Groq(api_key=api_key, max_retries=1, timeout=30)


def summarize_article(client, article):
    """Demande un résumé à Groq pour un article. Renvoie le texte du résumé."""
    content = (
        f"Source : {article['source_name']}\n"
        f"Titre : {article['title']}\n"
        f"Chapeau : {article['description'] or '(non disponible)'}"
    )
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": content},
        ],
        temperature=0.2,
        # Ce modèle "réfléchit" avant de répondre : on limite sa réflexion
        # et on la cache, pour ne recevoir que le résumé.
        reasoning_effort="low",
        reasoning_format="hidden",
        max_tokens=500,
    )
    return response.choices[0].message.content.strip()


def summarize_pending(limit=MAX_PER_RUN, verbose=True, time_budget=None):
    """Résume les articles récents sans résumé. Renvoie le nombre de résumés faits.

    time_budget : durée maximale en secondes (les articles restants seront
    résumés au passage suivant)."""
    started = time.monotonic()
    client = get_client()
    if client is None:
        if verbose:
            print("Pas de clé GROQ_API_KEY dans le fichier .env : résumés ignorés.")
        return 0

    init_db()
    conn = get_connection()
    articles = conn.execute(
        """
        SELECT a.id, a.title, a.description, s.name AS source_name
        FROM articles a JOIN sources s ON s.id = a.source_id
        WHERE a.summary IS NULL AND a.summary_failures < ?
          -- Économies (quota gratuit Groq : 200 000 jetons par jour) :
          AND COALESCE(a.importance, 3) >= 3          -- on ne résume pas les sujets légers
          AND LENGTH(COALESCE(a.description, '')) >= 80  -- il faut un vrai chapeau à résumer
          AND s.url NOT LIKE '%news.google.com%'      -- Google News ne fournit que le titre
        ORDER BY COALESCE(a.importance, 3) DESC, a.published_at DESC
        LIMIT ?
        """,
        (MAX_FAILURES, limit),
    ).fetchall()

    done = 0
    for i, article in enumerate(articles, start=1):
        if time_budget and time.monotonic() - started > time_budget:
            if verbose:
                print(f"  Temps maximum atteint : les {len(articles) - i + 1} articles restants seront résumés au prochain passage.")
            break
        try:
            try:
                summary = summarize_article(client, article)
            except RateLimitError:
                # Limite gratuite de Groq atteinte : on s'arrête là pour ce passage
                # (sans compter d'échec : ces articles seront résumés la prochaine fois)
                if verbose:
                    print("  Limite Groq atteinte : on reprendra au prochain passage.")
                break

            conn.execute("UPDATE articles SET summary = ? WHERE id = ?", (summary, article["id"]))
            conn.commit()
            done += 1
            if verbose:
                print(f"  [{i}/{len(articles)}] OK  {article['title'][:70]}")
        except Exception as error:
            # Échec : l'article restera affiché sans résumé
            conn.execute(
                "UPDATE articles SET summary_failures = summary_failures + 1 WHERE id = ?",
                (article["id"],),
            )
            conn.commit()
            if verbose:
                print(f"  [{i}/{len(articles)}] ÉCHEC {article['title'][:60]} -> {error}")
        time.sleep(PAUSE)

    conn.close()
    if verbose:
        print(f"Terminé : {done} résumés générés.")
    return done


if __name__ == "__main__":
    import sys

    # Option : "python summarizer.py 5" pour ne résumer que 5 articles (test)
    n = int(sys.argv[1]) if len(sys.argv) > 1 else MAX_PER_RUN
    print(f"Résumé de {n} articles maximum avec Groq ({MODEL})…")
    summarize_pending(limit=n)
