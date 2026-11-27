"""
preview.py — Aperçu complet du site sur ton Mac (http://localhost:8000).

1. Régénère le site (dossier public/) à partir de la base.
2. L'affiche dans le navigateur.
3. Fait aussi le travail du mini-serveur Cloudflare, mais en local :
     POST /api/ask             -> question à l'IA (clé Groq lue dans le .env)
     POST /api/sources/add     -> ajoute une source dans sources.txt
     POST /api/sources/delete  -> supprime une source de sources.txt
   (même fonctionnement que worker/worker.js, pour tester sans rien mettre en ligne)

    python preview.py          (Ctrl + C dans le Terminal pour arrêter)
"""

import functools
import hmac
import http.server
import json
import os
import re
import unicodedata

import feedparser
import requests

from build_site import OUTPUT_DIR, build_site
from db import add_source_to_file, init_db, read_sources_file, remove_source_from_file
from fetcher import HEADERS
from summarizer import MODEL, get_client

PORT = 8000
MAX_QUESTION_LENGTH = 300
CONTEXT_ARTICLES = 30


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# ---------- Question à l'IA (même logique que le worker) ----------

def keywords(text):
    text = unicodedata.normalize("NFD", (text or "").lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return [w for w in re.split(r"[^a-z0-9]+", text) if len(w) >= 4]


def pick_articles(articles, question):
    words = set(keywords(question))
    scored = []
    for index, a in enumerate(articles):
        text = set(keywords(f"{a['t']} {a['r'] or a['c']} {a['theme']} {a['zone']}"))
        overlap = len(words & text)
        scored.append((overlap * 10 + (a.get("imp") or 0) + max(0, 3 - index / 100), a))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [a for _, a in scored[:CONTEXT_ARTICLES]]


def ask(body):
    question = str(body.get("question", "")).strip()
    if not question:
        raise ApiError("Écris une question.")
    if len(question) > MAX_QUESTION_LENGTH:
        raise ApiError(f"Question trop longue ({MAX_QUESTION_LENGTH} caractères maximum).")
    client = get_client()
    if client is None:
        raise ApiError("Clé Groq absente du fichier .env.", 500)

    with open(os.path.join(OUTPUT_DIR, "data", "articles.json"), encoding="utf-8") as f:
        articles = json.load(f)
    context = pick_articles(articles, question)
    lines = [f"[{i + 1}] ({a['s']}, {a['d']}) {a['t']} — {a['r'] or a['c']}"[:600] for i, a in enumerate(context)]
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content":
                "Tu es l'assistant de veille d'actualité d'une étudiante en business international et géopolitique. "
                "Réponds en français, en 3 à 6 phrases claires, UNIQUEMENT à partir des articles fournis. "
                "Cite tes sources avec leur numéro entre crochets, ex. [2] ou [2][5]. "
                "Si les articles ne permettent pas de répondre, dis-le simplement et propose une question proche. "
                "N'invente aucun fait, chiffre ou date."},
            {"role": "user", "content": "Articles récents :\n" + "\n".join(lines) + f"\n\nQuestion : {question}"},
        ],
        temperature=0.2,
        reasoning_effort="low",
        reasoning_format="hidden",
        max_tokens=1200,
    )
    text = response.choices[0].message.content.strip()
    used = []
    for group in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", text):   # [3] ou [3, 18]
        for number in re.findall(r"\d+", group):
            i = int(number) - 1
            if 0 <= i < len(context) and i not in used:
                used.append(i)
    # Renumérote les citations pour qu'elles correspondent à la liste des sources affichée : [14] -> [2]
    position = {old: new + 1 for new, old in enumerate(used)}
    def renumber(match):
        numbers = [position[int(n) - 1] for n in re.findall(r"\d+", match.group(1)) if int(n) - 1 in position]
        return "".join(f"[{n}]" for n in numbers)
    text = re.sub(r"\[(\d+(?:\s*,\s*\d+)*)\]", renumber, text)
    sources = [{"t": context[i]["t"], "l": context[i]["l"], "s": context[i]["s"], "d": context[i]["d"]} for i in used]
    return {"answer": text, "sources": sources}


# ---------- Sources (en local : on modifie directement sources.txt) ----------

def check_password(body):
    expected = os.environ.get("ADMIN_PASSWORD", "")
    if expected and not hmac.compare_digest(str(body.get("password", "")), expected):
        raise ApiError("Mot de passe incorrect.", 403)


def add_source(body):
    check_password(body)
    name = re.sub(r"[|\n\r]", " ", str(body.get("name", ""))).strip()
    url = str(body.get("url", "")).strip()
    if not name or not re.match(r"^https?://\S+$", url):
        raise ApiError("Indique un nom et une URL qui commence par http:// ou https://")
    if any(existing == url for _, existing in read_sources_file()):
        raise ApiError("Cette source est déjà dans la liste.")
    try:
        response = requests.get(url, headers=HEADERS, timeout=20)
        response.raise_for_status()
        if not feedparser.parse(response.content).entries:
            raise ValueError
    except Exception:
        raise ApiError("Cette adresse ne ressemble pas à un flux RSS lisible.")
    add_source_to_file(name, url)
    init_db()
    build_site()
    return {"ok": True, "message": f"Source « {name} » ajoutée. Ses articles arriveront au prochain passage de la veille."}


def delete_source(body):
    check_password(body)
    url = str(body.get("url", "")).strip()
    if not any(existing == url for _, existing in read_sources_file()):
        raise ApiError("Source introuvable.", 404)
    remove_source_from_file(url)
    init_db()
    build_site()
    return {"ok": True, "message": "Source supprimée (avec ses articles)."}


ROUTES = {"/api/ask": ask, "/api/sources/add": add_source, "/api/sources/delete": delete_source}


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        route = ROUTES.get(self.path)
        try:
            if not route:
                raise ApiError("Adresse inconnue.", 404)
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            status, data = 200, route(body)
        except ApiError as error:
            status, data = error.status, {"error": str(error)}
        except Exception as error:
            status, data = 500, {"error": f"Erreur : {error}"}
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    build_site()
    handler = functools.partial(Handler, directory=OUTPUT_DIR)
    print(f"Aperçu disponible sur http://localhost:{PORT}  (Ctrl + C pour arrêter)")
    http.server.ThreadingHTTPServer(("localhost", PORT), handler).serve_forever()
