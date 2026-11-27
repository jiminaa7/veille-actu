"""
db.py — Tout ce qui concerne la base de données SQLite.

La base est un simple fichier "news.db" créé dans le dossier du projet.
Elle contient 3 tables :
  - sources  : les médias suivis (copiés depuis le fichier sources.txt)
  - articles : les articles récupérés (un article = un lien unique => pas de doublon)
  - recaps   : le récap quotidien de 18h (un par jour)

La liste des sources se gère dans le fichier sources.txt (facile à modifier,
y compris directement sur le site de GitHub). À chaque lancement, la base est
synchronisée avec ce fichier.

Lancer ce fichier directement crée la base et affiche les sources :
    python db.py
"""

import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "news.db")
SOURCES_FILE = os.path.join(BASE_DIR, "sources.txt")


def get_connection():
    """Ouvre une connexion à la base. Les lignes se lisent comme des dictionnaires."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ---------- Le fichier sources.txt ----------

def read_sources_file():
    """Lit sources.txt et renvoie une liste de (nom, url)."""
    sources = []
    with open(SOURCES_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "|" not in line:
                continue
            name, url = line.split("|", 1)
            if name.strip() and url.strip():
                sources.append((name.strip(), url.strip()))
    return sources


def add_source_to_file(name, url):
    with open(SOURCES_FILE, "a", encoding="utf-8") as f:
        f.write(f"{name} | {url}\n")


def remove_source_from_file(url):
    with open(SOURCES_FILE, encoding="utf-8") as f:
        lines = f.readlines()
    with open(SOURCES_FILE, "w", encoding="utf-8") as f:
        for line in lines:
            if "|" in line and not line.strip().startswith("#") and line.split("|", 1)[1].strip() == url:
                continue
            f.write(line)


def sync_sources(conn):
    """Met la table sources en accord avec sources.txt (ajouts, renommages, suppressions)."""
    wanted = dict((url, name) for name, url in read_sources_file())
    existing = {row["url"]: row for row in conn.execute("SELECT * FROM sources")}
    for url, name in wanted.items():
        if url not in existing:
            conn.execute("INSERT INTO sources (name, url) VALUES (?, ?)", (name, url))
        elif existing[url]["name"] != name:
            conn.execute("UPDATE sources SET name = ? WHERE url = ?", (name, url))
    for url in existing:
        if url not in wanted:
            conn.execute("DELETE FROM sources WHERE url = ?", (url,))  # supprime aussi ses articles


# ---------- Création de la base ----------

def init_db():
    """Crée les tables si besoin, puis synchronise les sources avec sources.txt."""
    conn = get_connection()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sources (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT NOT NULL,
            url        TEXT NOT NULL UNIQUE,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS articles (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id    INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            title        TEXT NOT NULL,
            link         TEXT NOT NULL UNIQUE,   -- UNIQUE = impossible d'avoir 2 fois le même article
            published_at TEXT,                   -- date de publication (UTC, format ISO)
            description  TEXT,                   -- chapeau fourni par le flux RSS
            summary      TEXT,                   -- résumé IA
            fetched_at   TEXT DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published_at);

        CREATE TABLE IF NOT EXISTS quizzes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            day         TEXT NOT NULL UNIQUE,    -- un quiz par jour
            question    TEXT NOT NULL,
            choices     TEXT NOT NULL,           -- les 4 réponses (liste JSON)
            answer      INTEGER NOT NULL,        -- position de la bonne réponse (0 à 3)
            explanation TEXT,
            article_id  INTEGER,                 -- article sur lequel porte la question
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS recaps (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            day        TEXT NOT NULL UNIQUE,     -- ex. 2026-11-27
            content    TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now'))
        );
        """
    )
    # Colonnes ajoutées au fil des étapes (ajoutées seulement si elles manquent)
    def add_column(table, column, definition):
        columns = [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    add_column("articles", "summary_failures", "INTEGER DEFAULT 0")  # échecs du résumé IA
    add_column("recaps", "sent_at", "TEXT")                          # date d'envoi de l'e-mail
    add_column("articles", "image", "TEXT")   # adresse de l'image de l'article (si le flux en donne une)
    add_column("articles", "theme", "TEXT")   # Économie, Marchés, Géopolitique, France, International, Tech & énergie
    add_column("articles", "importance", "INTEGER")  # 1 à 5 (choix de l'article "À la une")
    add_column("articles", "zone", "TEXT")    # Europe, Asie, Amériques, Afrique, Énergie, Commerce international

    sync_sources(conn)
    conn.commit()
    conn.close()


def list_sources():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM sources ORDER BY name").fetchall()
    conn.close()
    return rows


if __name__ == "__main__":
    init_db()
    sources = list_sources()
    print(f"Base : {DB_PATH}")
    print(f"{len(sources)} sources (depuis sources.txt) :")
    for s in sources:
        print(f"  [{s['id']}] {s['name']}")
