"""
notifier.py — Envoie le récap du jour par e-mail (via Gmail).

Il faut 3 informations dans le fichier .env :
  EMAIL_ADDRESS      : l'adresse Gmail qui envoie le récap (ex. prenom.nom@gmail.com)
  EMAIL_APP_PASSWORD : un "mot de passe d'application" Google (16 lettres),
                       PAS ton mot de passe Gmail habituel
  EMAIL_TO           : l'adresse qui reçoit le récap (peut être la même)
Optionnel :
  APP_URL            : l'adresse du site en ligne (étape 7), pour ajouter un lien vers le récap

Commande de test (envoie le dernier récap enregistré) :
    python notifier.py
"""

import os
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import markdown
from dotenv import load_dotenv

from db import get_connection

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 465  # connexion chiffrée


def send_email(subject, text, html=None):
    """Envoie un e-mail (version texte + version HTML mise en forme)."""
    sender = os.environ.get("EMAIL_ADDRESS", "").strip()
    password = os.environ.get("EMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    recipient = os.environ.get("EMAIL_TO", "").strip() or sender
    if not sender or not password:
        raise RuntimeError("EMAIL_ADDRESS ou EMAIL_APP_PASSWORD absent du fichier .env")

    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = f"Veille actu <{sender}>"
    message["To"] = recipient
    message.attach(MIMEText(text, "plain", "utf-8"))
    if html:
        message.attach(MIMEText(html, "html", "utf-8"))

    with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT, context=ssl.create_default_context(), timeout=30) as server:
        server.login(sender, password)
        server.sendmail(sender, [recipient], message.as_string())


def send_recap(day, content):
    """Envoie le récap d'un jour par e-mail."""
    date_fr = f"{day[8:10]}/{day[5:7]}/{day[0:4]}"
    subject = f"🌍 Récap de l'actualité du {date_fr}"
    app_url = os.environ.get("APP_URL", "").strip().rstrip("/")
    link = f"{app_url}/recap/{day}/" if app_url else ""

    text = content + (f"\n\nVoir sur le site : {link}" if link else "")
    html = f"""
    <div style="font-family: -apple-system, Segoe UI, Roboto, sans-serif; max-width: 680px;
                margin: auto; color: #1c1917; line-height: 1.55;">
      <h1 style="font-size: 22px;">🌍 Récap de l'actualité du {date_fr}</h1>
      {markdown.markdown(content)}
      {f'<p style="margin-top: 24px;"><a href="{link}">Voir le récap et les articles sur le site →</a></p>' if link else ''}
      <p style="color: #a8a29e; font-size: 12px; margin-top: 32px;">Envoyé automatiquement par ton app Veille actu.</p>
    </div>
    """
    send_email(subject, text, html)


def send_alert(text):
    """Envoie un court e-mail d'alerte (ex. si le récap n'a pas pu être généré)."""
    send_email("⚠️ Veille actu : problème avec le récap", text)


if __name__ == "__main__":
    conn = get_connection()
    row = conn.execute("SELECT day, content FROM recaps ORDER BY day DESC LIMIT 1").fetchone()
    conn.close()
    if not row:
        print("Aucun récap en base : lance d'abord  python recap.py")
    else:
        send_recap(row["day"], row["content"])
        print(f"Récap du {row['day']} envoyé par e-mail ✅")
