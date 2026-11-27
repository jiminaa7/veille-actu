"""
daily_job.py — La tâche automatique (lancée par GitHub Actions plusieurs fois par jour).

À chaque passage :
  1. récupère les derniers articles de tous les flux RSS ;
  2. résume les nouveaux articles et les classe par thème/zone avec l'IA ;
     le matin (à partir de 7h), crée le quiz du jour ;
  3. s'il est 18h ou plus à Paris et que le récap du jour n'a pas encore été
     envoyé : génère le récap et l'envoie par e-mail (une seule fois par jour) ;
  4. supprime les articles de plus de KEEP_DAYS jours (pour garder une base légère) ;
  5. régénère le site (dossier public/).

Si une étape échoue, on continue autant que possible, et on te prévient
par e-mail en cas de problème avec le récap.

Lancer à la main :
    python daily_job.py                (fonctionnement normal)
    python daily_job.py --force-recap  (génère et envoie le récap tout de suite)
    python daily_job.py --force-quiz   (recrée le quiz du jour)
"""

import sys
import traceback
from datetime import datetime

from build_site import build_site
from classifier import classify_pending
from db import get_connection, init_db
from fetcher import fetch_all
from notifier import send_alert, send_recap
from quiz import generate_quiz, quiz_exists
from recap import PARIS, generate_recap, today_paris
from summarizer import summarize_pending

RECAP_HOUR = 18  # heure d'envoi du récap (heure de Paris)
QUIZ_HOUR = 7    # le quiz du jour est créé au premier passage après 7h (heure de Paris)
KEEP_DAYS = 30   # on garde 30 jours d'articles
CLASSIFY_BUDGET = 8 * 60   # durée maximale du classement (secondes)
SUMMARY_BUDGET = 8 * 60    # durée maximale des résumés (secondes)


def recap_already_sent(day):
    conn = get_connection()
    row = conn.execute("SELECT sent_at FROM recaps WHERE day = ?", (day,)).fetchone()
    conn.close()
    return bool(row and row["sent_at"])


def mark_recap_sent(day):
    conn = get_connection()
    conn.execute("UPDATE recaps SET sent_at = datetime('now') WHERE day = ?", (day,))
    conn.commit()
    conn.close()


def delete_old_articles():
    conn = get_connection()
    conn.execute(f"DELETE FROM articles WHERE published_at < datetime('now', '-{KEEP_DAYS} days')")
    conn.commit()
    conn.execute("VACUUM")  # récupère la place libérée dans le fichier
    conn.close()


def step(label, function, *args):
    """Lance une étape ; en cas d'erreur, l'affiche et continue."""
    print(label)
    try:
        return function(*args)
    except Exception:
        traceback.print_exc()
        return None


def main(force_recap=False, force_quiz=False):
    init_db()
    day = today_paris()
    now = datetime.now(PARIS)
    print(f"=== Passage du {day} à {now:%H:%M} (heure de Paris) ===")

    step("1/5 Récupération des flux…", fetch_all)
    # On fait l'essentiel d'abord (classement, quiz, récap), puis les résumés avec une durée
    # maximale : l'offre gratuite de Groq limite la quantité de texte traitée par minute.
    step("2/5 Classement par thème et par zone…", lambda: classify_pending(time_budget=CLASSIFY_BUDGET))

    if force_quiz or (now.hour >= QUIZ_HOUR and not quiz_exists(day)):
        step("   Création du quiz du jour…", generate_quiz, day)

    if force_recap or (now.hour >= RECAP_HOUR and not recap_already_sent(day)):
        print("3/5 Génération et envoi du récap…")
        try:
            content = generate_recap(day, verbose=True)
            send_recap(day, content)
            mark_recap_sent(day)
            print("   Récap envoyé par e-mail ✅")
        except Exception as error:
            traceback.print_exc()
            step("   Envoi d'une alerte…", send_alert,
                 f"⚠️ Le récap du {day} n'a pas pu être généré ou envoyé : {error}")
    else:
        reason = "déjà envoyé aujourd'hui" if recap_already_sent(day) else f"avant {RECAP_HOUR}h"
        print(f"3/5 Récap : rien à faire ({reason})")

    step("   Résumés IA des nouveaux articles…", lambda: summarize_pending(time_budget=SUMMARY_BUDGET))

    step("4/5 Nettoyage des articles anciens…", delete_old_articles)
    step("5/5 Génération du site…", build_site)
    print("Terminé ✅")


if __name__ == "__main__":
    main(force_recap="--force-recap" in sys.argv, force_quiz="--force-quiz" in sys.argv)
