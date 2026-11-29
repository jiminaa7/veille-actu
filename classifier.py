"""
classifier.py — Classe les articles par THÈME et par ZONE, et note leur IMPORTANCE (IA Groq).

- Thème (un seul par article) : Économie, Marchés, Géopolitique, France,
  International, Tech & énergie.
- Zone (facultative) : Europe, Asie, Amériques, Afrique, Énergie,
  Commerce international — utilisée par les cartes "Que veux-tu explorer ?".

Pour aller vite et rester dans l'offre gratuite, on envoie les articles par
paquets de 25 (titre + début du chapeau) : une seule demande à l'IA classe
tout le paquet. Si une demande échoue, les articles restent "sans thème" et
seront réessayés au passage suivant.

Lancer à la main :
    python classifier.py
"""

import json
import os
import time

from groq import RateLimitError

from db import get_connection, init_db
from summarizer import get_client

# Le classement utilise le grand modèle (plus précis, et il a son propre quota gratuit,
# séparé de celui des résumés). Limite gratuite : 8 000 jetons par minute.
MODEL = os.environ.get("GROQ_CLASSIFY_MODEL") or "openai/gpt-oss-120b"

THEMES = ["Économie", "Marchés", "Géopolitique", "France", "International", "Tech & énergie"]
ZONES = ["Europe", "Asie", "Amériques", "Afrique", "Énergie", "Commerce international"]
BATCH_SIZE = 25
MAX_PER_RUN = 500
PAUSE = 30  # pause entre deux paquets, pour rester sous la limite de jetons par minute

PROMPT = f"""Tu classes des articles d'actualité pour une étudiante en business international.
Pour chaque article (identifié par son numéro "id"), choisis :
- "theme" : EXACTEMENT un de ces thèmes : {", ".join(THEMES)}.
  Repères : Économie = croissance, emploi, entreprises, budget, consommation ;
  Marchés = Bourse, actions, taux, devises, banques centrales, crypto, matières premières côté prix ;
  Géopolitique = guerres, diplomatie, défense, sanctions, relations entre États ;
  France = politique et société françaises (UNIQUEMENT si l'article concerne la France ;
  un article sur un autre pays européen va dans International ou Géopolitique) ;
  International = politique intérieure ou société des autres pays, catastrophes, faits marquants ;
  Tech & énergie = technologie, IA, numérique, énergie, climat, industrie.
- "zone" : la zone principale parmi {", ".join(ZONES)}, ou null si aucune ne convient.
  "Énergie" et "Commerce international" (douanes, exportations, accords commerciaux) sont aussi
  des zones possibles quand c'est le sujet principal.
- "importance" : de 1 à 5, l'importance de l'information pour comprendre l'actualité mondiale
  (5 = événement majeur : guerre, crise, élection, décision de banque centrale, récession ;
   1 = sujet léger : conso, loisirs, sélection d'achats, portrait ;
   une tribune, un éditorial ou une opinion ne dépasse pas 3 ; un direct « EN DIRECT » ne dépasse pas 4).
Réponds UNIQUEMENT avec un objet JSON de la forme :
{{"articles": [{{"id": 12, "theme": "Économie", "zone": "Europe", "importance": 4}}, ...]}}"""


def classify_batch(client, rows):
    """Envoie un paquet d'articles à l'IA. Renvoie {id: (theme, zone, importance)}."""
    lines = []
    for r in rows:
        extract = (r["description"] or "")[:160]
        lines.append(f'{{"id": {r["id"]}, "source": "{r["source"]}", "titre": {json.dumps(r["title"], ensure_ascii=False)}, '
                     f'"chapeau": {json.dumps(extract, ensure_ascii=False)}}}')
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": "\n".join(lines)},
        ],
        temperature=0,
        reasoning_effort="low",
        reasoning_format="hidden",
        response_format={"type": "json_object"},
        max_tokens=2500,
    )
    data = json.loads(response.choices[0].message.content)
    results = {}
    for item in data.get("articles", []):
        theme = item.get("theme")
        zone = item.get("zone")
        if theme in THEMES:  # on ignore toute réponse hors liste
            try:
                importance = min(5, max(1, int(item.get("importance") or 2)))
            except (TypeError, ValueError):
                importance = 2
            results[int(item["id"])] = (theme, zone if zone in ZONES else None, importance)
    return results


def classify_pending(limit=MAX_PER_RUN, verbose=True, time_budget=None):
    """Classe les articles qui n'ont pas encore de thème. Renvoie le nombre classés.

    time_budget : durée maximale en secondes (le reste sera classé au passage suivant)."""
    started = time.monotonic()
    client = get_client()
    if client is None:
        if verbose:
            print("Pas de clé GROQ_API_KEY : classement ignoré.")
        return 0

    init_db()
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT a.id, a.title, a.description, s.name AS source
        FROM articles a JOIN sources s ON s.id = a.source_id
        WHERE a.theme IS NULL
        ORDER BY a.published_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    done = 0
    for start in range(0, len(rows), BATCH_SIZE):
        if time_budget and time.monotonic() - started > time_budget:
            if verbose:
                print("  Temps maximum atteint : le reste sera classé au prochain passage.")
            break
        batch = rows[start:start + BATCH_SIZE]
        try:
            try:
                results = classify_batch(client, batch)
            except RateLimitError:
                # Limite gratuite de Groq atteinte : on reprendra au prochain passage
                if verbose:
                    print("  Limite Groq atteinte : on reprendra au prochain passage.")
                break
            for article_id, (theme, zone, importance) in results.items():
                conn.execute("UPDATE articles SET theme = ?, zone = ?, importance = ? WHERE id = ?",
                             (theme, zone, importance, article_id))
            conn.commit()
            done += len(results)
            if verbose:
                print(f"  Paquet {start // BATCH_SIZE + 1} : {len(results)}/{len(batch)} articles classés")
        except Exception as error:
            if verbose:
                print(f"  Paquet {start // BATCH_SIZE + 1} : ÉCHEC -> {error}")
        time.sleep(PAUSE)

    conn.close()
    if verbose:
        print(f"Terminé : {done} articles classés.")
    return done


if __name__ == "__main__":
    classify_pending()
