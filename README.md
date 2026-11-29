# 📰 Veille actu — mode d'emploi

Ton application de veille d'actualité (économie, finance, géopolitique). Elle :
- regroupe les articles de 17 médias (flux RSS) ;
- les classe par thème et par zone, et les résume avec l'IA (Groq) ;
- propose un quiz du jour, une lecture audio du récap et des questions à l'IA ;
- t'envoie chaque soir, vers 18h, un récap de l'actualité par e-mail.

**Tout tourne seul, même quand ton ordinateur est éteint.**

---

## 1. Les adresses à garder

| Quoi | Adresse |
|---|---|
| 🌍 **Ton site** (ordinateur et téléphone) | https://jiminaa7.github.io/veille-actu/ |
| 💻 Le code et l'automatisation | https://github.com/jiminaa7/veille-actu |
| ▶️ Les passages automatiques | https://github.com/jiminaa7/veille-actu/actions |
| 🔐 Les secrets GitHub | https://github.com/jiminaa7/veille-actu/settings/secrets/actions |
| ⚙️ Le mini-serveur Cloudflare | https://dash.cloudflare.com → Workers & Pages → `veille-actu-api` |
| 🤖 Ta clé IA Groq | https://console.groq.com/keys |
| 📧 Ton mot de passe d'application Gmail | https://myaccount.google.com/apppasswords |
| 🎟️ Ton jeton GitHub (pour le mini-serveur) | https://github.com/settings/personal-access-tokens |

💡 **Astuce téléphone** : ouvre le site dans Safari, puis Partager → « Sur l'écran d'accueil ». Tu auras une icône comme une vraie appli.

---

## 2. Comment ça marche (en une image)

```
 Toutes les 3 heures (et vers 18h)           Quand tu utilises le site
 ─────────────────────────────────           ─────────────────────────
 GitHub Actions lance daily_job.py :          Ton navigateur
   1. récupère les flux RSS                     │  articles, quiz, récap
   2. classe (thème, zone, importance)  ──►  GitHub Pages (le site)
   3. crée le quiz (le matin)                   │
   4. récap + e-mail (après 18h)                │  « Pose une question »
   5. résume les articles importants            │  « Ajouter une source »
   6. régénère le site                          ▼
   (la base news.db est rangée            Mini-serveur Cloudflare
    dans la branche « data »)               (garde les clés secrètes)
```

**Ce qui est enregistré dans ton navigateur** (et non sur le serveur) : tes favoris, tes articles lus, tes réponses au quiz, ton prénom, le mode clair/sombre et le mot de passe administrateur. Conséquences :
- ces données ne se synchronisent pas entre ton ordinateur et ton téléphone ;
- effacer les données de navigation les supprime.

---

## 3. Utiliser l'app au quotidien

| Page | Ce que tu peux faire |
|---|---|
| **Accueil** | Salutation et nombre d'articles du jour ; ta progression (articles lus, anneaux par thème) ; les cartes « Explorer » (Europe, Asie…) ; « À lire plus tard » ; l'article à la une ; le **quiz du jour** ; **écouter le récap** (▶ ❚❚ ■) ; **poser une question à l'IA** |
| **Fil d'actu** | Tous les articles des 7 derniers jours, avec des filtres en pastilles par thème et par source |
| **Récap 18h** | Le récap du jour, l'écoute audio et les récaps des jours précédents |
| **Sources** | Ajouter une source (nom + URL du flux RSS) ou en supprimer une. Le mot de passe administrateur est demandé une seule fois |
| **Favoris** | Tes articles « à lire plus tard » (onglets À lire / Lus / Tous) |
| **Paramètres** | Ton prénom, le mode clair/sombre, l'effacement de tes lectures, l'oubli du mot de passe |

- 🔖 sous un article = l'ajouter à « À lire plus tard ».
- **Lire** (ou un clic sur le titre) = ouvrir l'article ; il est alors compté comme lu.
- Progression d'un favori : 0 % = pas commencé · 50 % = ouvert · 100 % = marqué comme lu.

---

## 4. Le calendrier automatique

| Quand (heure de Paris) | Quoi |
|---|---|
| Toutes les 3 heures environ | Nouveaux articles, classement, résumés, mise à jour du site |
| Premier passage après **7h** | Création du **quiz du jour** |
| Entre **18h et 19h** environ | **Récap du jour** envoyé par e-mail (une seule fois par jour) |

⏱ GitHub décale parfois ses lancements programmés de quelques minutes, jusqu'à 45 minutes environ. C'est normal.

**Lancer un passage à la main** :
1. Va sur https://github.com/jiminaa7/veille-actu/actions → **Veille actu** → **Run workflow**.
2. Coche « Générer et envoyer le récap maintenant » si tu veux recevoir l'e-mail tout de suite.
3. Clique sur **Run workflow**.

---

## 5. Ajouter ou supprimer une source

- **Le plus simple** : page **Sources** du site. La modification apparaît après le passage suivant, lancé automatiquement par le mini-serveur (environ 10 minutes).
- **Autre méthode** : modifier `sources.txt` directement sur GitHub (icône crayon ✏️), une ligne par source au format :
  ```
  Nom du média | https://adresse-du-flux-rss
  ```

Pour trouver le flux RSS d'un média, cherche « nom du média RSS » sur internet. L'adresse se termine souvent par `rss`, `.xml` ou `feed`.

---

## 6. Modifier l'app (design, réglages, code)

### ⚠️ La règle d'or avec GitHub Desktop
Le site et le mini-serveur modifient eux aussi des fichiers sur GitHub (par exemple `sources.txt`). **Avant de modifier quoi que ce soit sur ton Mac**, mets ta copie à jour :
1. Ouvre **GitHub Desktop**.
2. Clique sur **Fetch origin**.
3. Si le bouton devient **Pull origin**, clique dessus.

**Après tes modifications** :
1. Écris un résumé dans **Summary**.
2. Clique sur **Commit to main**.
3. Clique sur **Push origin**.

Le site se met à jour au passage suivant. Pour aller plus vite, lance un passage à la main (voir partie 4).

### Voir le site sur ton Mac avant de publier
Dans le Terminal, tape ces commandes une par une :
```bash
cd ~/Desktop/Actualité
```
```bash
source venv/bin/activate
```
```bash
python preview.py
```
Puis ouvre http://localhost:8000. Pour arrêter : **Ctrl + C**.

> Cet aperçu utilise la base de ton Mac (`news.db`), séparée de la base en ligne.
> Pour la remplir : `python daily_job.py` (dans le même Terminal).

### Changer le design
Tout le style est dans [`static/style.css`](static/style.css). Les couleurs sont des **variables** en haut du fichier :
- **partie 1** : couleurs générales du mode clair, puis du mode sombre ;
- **partie 2** : couleur de chaque thème (`.t-eco` = menthe, `.t-markets` = lavande, `.t-geo` = pêche, `.t-france` = bleu ciel, `.t-intl` = rose, `.t-tech` = jaune).

Change une valeur (par exemple `#c9f2df`), regarde le résultat avec `python preview.py`, puis publie.

### Changer un réglage

| Je veux… | Fichier | Ligne à modifier |
|---|---|---|
| Changer l'heure du récap | `daily_job.py` | `RECAP_HOUR = 18`. Adapte aussi les lignes `cron` de `.github/workflows/veille.yml` : elles sont en heure UTC, soit 1 heure de moins en hiver et 2 heures de moins en été |
| Changer l'heure du quiz | `daily_job.py` | `QUIZ_HOUR = 7` |
| Garder les articles plus ou moins longtemps | `daily_job.py` | `KEEP_DAYS = 30` |
| Afficher plus de jours sur le site | `build_site.py` | `SITE_DAYS = 7` |
| Prendre plus d'articles par source | `fetcher.py` | `MAX_PER_SOURCE = 25` (attention au quota de l'IA) |
| Modifier les consignes de l'IA | `summarizer.py` (résumés), `classifier.py` (thèmes), `quiz.py`, `recap.py` | le texte `PROMPT = …` |

### Mettre à jour le mini-serveur Cloudflare
Le fichier `worker/worker.js` n'est **pas** publié automatiquement sur Cloudflare. Après une modification :
1. Ouvre-le avec TextEdit et fais **Cmd + A** puis **Cmd + C**.
2. Sur Cloudflare, ouvre `veille-actu-api` → **Edit code**.
3. Clique dans le code, fais **Cmd + A** puis **⌫** (effacer), puis **Cmd + V**.
4. Clique sur **Deploy**.

---

## 7. Les clés et mots de passe : où ils sont, comment les changer

| Secret | Utilisé par | À mettre à jour à ces endroits |
|---|---|---|
| `GROQ_API_KEY` (clé IA) | tout | ton fichier `.env` + Secrets GitHub + Cloudflare |
| `EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD`, `EMAIL_TO` | l'e-mail du récap | `.env` + Secrets GitHub |
| `GITHUB_TOKEN` (jeton `github_pat_…`) | le formulaire de sources | Cloudflare uniquement |
| `ADMIN_PASSWORD` | le formulaire de sources | Cloudflare (et `.env` si tu veux le même en local) |
| `WORKER_URL` (adresse du mini-serveur, pas secrète) | le site | Variables GitHub |

- **Ouvrir ton `.env`** : `open -a TextEdit ~/Desktop/Actualité/.env`
- **Un secret ne se relit pas** (ni sur GitHub, ni sur Cloudflare) : on le **remplace** (crayon ✏️ ou « Update »).
- **Ne partage jamais** ces valeurs, ni dans un chat, ni dans un fichier publié. Le `.env` est exclu de la publication.
- **Si une clé a fuité**, supprime-la sur le site qui l'a créée (Groq, Google ou GitHub), crée-en une nouvelle et remplace-la partout.

---

## 8. En cas de problème

| Symptôme | Que faire |
|---|---|
| **Pas de récap ce soir** | 1) Regarde les Spams. 2) Va dans l'onglet Actions : le passage de 18h–19h est-il vert ✅ ? Si c'est rouge ❌, clique dessus, puis sur « veille », pour lire le message. 3) Relance un passage avec la case récap cochée |
| **Un passage est rouge ❌** | Ouvre-le et lis le texte en rouge. Souvent, c'est un secret mal recopié ou un service temporairement indisponible : relance-le. GitHub t'envoie aussi un e-mail en cas d'échec |
| **E-mail d'alerte « problème avec le récap »** | Le récap n'a pas pu être généré. C'est souvent la limite gratuite de Groq : relance un passage plus tard |
| **Beaucoup d'articles sans résumé** | Normal : l'offre gratuite de Groq est limitée à 200 000 jetons par jour et par modèle. Seuls les articles importants avec un chapeau sont résumés. Le reste se rattrape aux passages suivants |
| **« Pose une question » répond « L'IA est très sollicitée »** | Limite par minute de Groq : réessaie une minute plus tard |
| **« Le mini-serveur n'est pas encore configuré »** | La variable `WORKER_URL` manque dans les Variables GitHub. Ajoute-la, puis relance un passage |
| **« Mot de passe incorrect »** | Paramètres → « Oublier le mot de passe », puis réessaie. Si tu l'as oublié, remplace `ADMIN_PASSWORD` dans Cloudflare |
| **« GitHub a refusé la demande »** en ajoutant une source | Ton jeton GitHub a peut-être expiré. Crée-en un nouveau (Contents + Actions en « Read and write », dépôt veille-actu) et remplace `GITHUB_TOKEN` dans Cloudflare |
| **Une source affiche 0 article** | Son flux RSS a peut-être changé ou bloque les robots : cherche sa nouvelle adresse ou supprime-la |
| **Le modèle d'IA n'existe plus** (erreur « model not found ») | Groq retire parfois des modèles. Choisis-en un sur https://console.groq.com/docs/models, puis ajoute-le dans les **Variables** GitHub (onglet Variables, à côté de Secrets) : `GROQ_MODEL` pour les résumés, `GROQ_RECAP_MODEL` pour le récap et le quiz, `GROQ_CLASSIFY_MODEL` pour le classement. Pour « Pose une question », change aussi `GROQ_MODEL` en haut de `worker/worker.js` |
| **GitHub met l'automatisation en pause** | Arrive après 60 jours d'inactivité sur le dépôt. Onglet Actions → réactive le workflow |

---

## 9. Les limites à connaître
- **Médias payants** (Financial Times, The Economist, Les Échos) : l'IA ne voit que le titre et le chapeau. Les résumés sont donc plus courts.
- **AFP, Reuters, Les Échos** n'ont pas de flux public. Ils sont remplacés par France 24 (dépêches AFP) et Google News (titres seulement, sans image).
- **L'IA peut se tromper**, dans le classement ou dans un détail du récap. Pour un chiffre ou une citation, vérifie toujours dans l'article d'origine.
- **Le récap arrive vers 18h–19h**, pas à la minute près (lancements programmés gratuits de GitHub).
- **Le projet GitHub est public** : le code et les articles sont visibles, mais pas tes clés.

---

## 10. Les fichiers du projet

| Fichier | Rôle |
|---|---|
| `sources.txt` | La liste des sources |
| `daily_job.py` | La tâche automatique (enchaîne toutes les étapes) |
| `fetcher.py` | Récupère les flux RSS (et les images) |
| `classifier.py` | Classe les articles par thème, zone et importance (IA) |
| `summarizer.py` | Résume les articles (IA) |
| `quiz.py` | Crée le quiz du jour (IA) |
| `recap.py` | Crée le récap du jour (IA) |
| `notifier.py` | Envoie le récap par e-mail (Gmail) |
| `build_site.py` | Fabrique le site (dossier `public/`) |
| `preview.py` | Aperçu du site sur ton Mac, avec le mini-serveur en local |
| `db.py` | La base de données SQLite (`news.db`) |
| `site_templates/` | Les pages HTML du site |
| `static/style.css`, `static/app.js` | Le design et le JavaScript du site |
| `worker/worker.js` | Le mini-serveur Cloudflare |
| `.github/workflows/veille.yml` | Le calendrier et les étapes de l'automatisation GitHub |
| `.env` (non publié) | Tes clés secrètes pour travailler sur ton Mac |
