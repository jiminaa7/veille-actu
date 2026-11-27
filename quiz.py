"""
quiz.py — Génère le quiz du jour (1 question, 4 choix) avec l'IA, à partir de l'actu du jour.

Fonctionnement :
  1. on prend les articles les plus importants du jour (note d'importance de l'IA) ;
  2. on demande à Groq une question QCM factuelle, 4 réponses, la bonne réponse
     et une courte explication, en s'appuyant UNIQUEMENT sur ces articles ;
  3. on mélange l'ordre des réponses (sinon l'IA met souvent la bonne en premier) ;
  4. on enregistre le quiz dans la base (un par jour).

Lancer à la main :
    python quiz.py              (quiz d'aujourd'hui)
"""

import json
import random

from db import get_connection, init_db
from recap import RECAP_MODEL, day_range_utc, today_paris
from summarizer import get_client

PROMPT = """Tu crées le quiz du jour d'une application de veille d'actualité pour une étudiante
en business international et géopolitique.
À partir des articles fournis (numérotés par "id"), écris UNE question à choix multiple :
- sur un fait important et précis de l'actualité du jour (chiffre, pays, décision, acteur…) ;
- la réponse doit se trouver clairement dans les articles fournis : n'invente rien ;
- ne mentionne PAS de date dans la question et ne dis pas « selon l'article » ;
- évite les questions trop faciles (la réponse ne doit pas être devinable par le seul bon sens) ;
- 4 réponses plausibles, une seule correcte, des réponses courtes (moins de 12 mots) ;
- une explication de 1 à 2 phrases qui donne le contexte ;
- tout en français.
Réponds UNIQUEMENT avec un objet JSON :
{"question": "...", "choix": ["...", "...", "...", "..."], "bonne_reponse": 0,
 "explication": "...", "article_id": 123}
("bonne_reponse" = position de la bonne réponse dans "choix", de 0 à 3)."""


def select_articles(day, limit=20):
    start, end = day_range_utc(day)
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT a.id, a.title, a.summary, a.description, s.name AS source
        FROM articles a JOIN sources s ON s.id = a.source_id
        WHERE a.published_at >= ? AND a.published_at < ?
        ORDER BY COALESCE(a.importance, 0) DESC, (a.summary IS NOT NULL) DESC, a.published_at DESC
        LIMIT ?
        """,
        (start, end, limit),
    ).fetchall()
    conn.close()
    return rows


def quiz_exists(day):
    conn = get_connection()
    row = conn.execute("SELECT 1 FROM quizzes WHERE day = ?", (day,)).fetchone()
    conn.close()
    return bool(row)


def generate_quiz(day=None, verbose=True):
    """Génère et enregistre le quiz d'une journée. Renvoie le quiz (dict)."""
    init_db()
    day = day or today_paris()
    client = get_client()
    if client is None:
        raise RuntimeError("Clé GROQ_API_KEY absente du fichier .env")
    articles = select_articles(day)
    if len(articles) < 5:
        raise RuntimeError(f"Pas assez d'articles le {day} pour faire un quiz.")

    lines = []
    for a in articles:
        text = (a["summary"] or a["description"] or "")[:400]
        lines.append(json.dumps({"id": a["id"], "source": a["source"], "titre": a["title"], "texte": text},
                                ensure_ascii=False))
    response = client.chat.completions.create(
        model=RECAP_MODEL,
        messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content": "\n".join(lines)}],
        temperature=0.4,
        reasoning_effort="low",
        reasoning_format="hidden",
        response_format={"type": "json_object"},
        max_tokens=2000,
    )
    data = json.loads(response.choices[0].message.content)

    # Vérifications : on refuse un quiz mal formé
    choices = [str(c).strip() for c in data.get("choix", [])]
    answer = int(data.get("bonne_reponse", -1))
    if len(choices) != 4 or not 0 <= answer <= 3 or not data.get("question"):
        raise ValueError(f"Quiz mal formé renvoyé par l'IA : {data}")
    known_ids = {a["id"] for a in articles}
    article_id = data.get("article_id") if data.get("article_id") in known_ids else None

    # Mélange des réponses (en gardant la trace de la bonne)
    correct_text = choices[answer]
    random.shuffle(choices)
    answer = choices.index(correct_text)

    quiz = {
        "day": day,
        "question": str(data["question"]).strip(),
        "choices": choices,
        "answer": answer,
        "explanation": str(data.get("explication", "")).strip(),
        "article_id": article_id,
    }
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO quizzes (day, question, choices, answer, explanation, article_id)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(day) DO UPDATE SET question = excluded.question, choices = excluded.choices,
            answer = excluded.answer, explanation = excluded.explanation,
            article_id = excluded.article_id, created_at = datetime('now')
        """,
        (day, quiz["question"], json.dumps(choices, ensure_ascii=False), answer, quiz["explanation"], article_id),
    )
    conn.commit()
    conn.close()
    if verbose:
        print(f"Quiz du {day} : {quiz['question']}")
        for i, c in enumerate(choices):
            print(f"  {'✓' if i == answer else ' '} {c}")
        print(f"  Explication : {quiz['explanation']}")
    return quiz


if __name__ == "__main__":
    import sys

    generate_quiz(sys.argv[1] if len(sys.argv) > 1 else None)
