/* =====================================================================
   worker.js — le mini-serveur Cloudflare de Veille actu (gratuit).

   Il fait 2 choses que le site "fixe" de GitHub Pages ne peut pas faire seul,
   en gardant les clés secrètes de son côté (jamais dans le navigateur) :

   1. POST /api/ask             { question }
      -> lit les articles du site, choisit les plus pertinents,
         demande la réponse à l'IA Groq, renvoie { answer, sources }.

   2. POST /api/sources/add     { name, url, password }
      POST /api/sources/delete  { url, password }
      -> modifie le fichier sources.txt du dépôt GitHub, puis relance
         la mise à jour automatique (GitHub Actions).

   Réglages à saisir dans Cloudflare (Settings > Variables and Secrets) :
     Secrets   : GROQ_API_KEY, ADMIN_PASSWORD, GITHUB_TOKEN
     Variables : SITE_URL     (ex. https://pseudo.github.io/veille-actu)
                 GITHUB_REPO  (ex. pseudo/veille-actu)
   ===================================================================== */

const GROQ_MODEL = "openai/gpt-oss-20b";
const MAX_QUESTION_LENGTH = 300;
const CONTEXT_ARTICLES = 30;

export default {
  async fetch(request, env) {
    const cors = corsHeaders(request, env);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });

    const path = new URL(request.url).pathname;
    try {
      if (request.method === "GET" && path === "/") {
        return json({ ok: true, message: "Mini-serveur Veille actu en ligne." }, 200, cors);
      }
      if (request.method !== "POST") return json({ error: "Méthode non autorisée." }, 405, cors);

      const body = await request.json().catch(() => ({}));
      if (path === "/api/ask") return json(await ask(body, env), 200, cors);
      if (path === "/api/sources/add") return json(await addSource(body, env), 200, cors);
      if (path === "/api/sources/delete") return json(await deleteSource(body, env), 200, cors);
      return json({ error: "Adresse inconnue." }, 404, cors);
    } catch (error) {
      const status = error.status || 500;
      return json({ error: error.message || "Erreur inattendue." }, status, cors);
    }
  },
};

/* ---------- Outils ---------- */

function json(data, status, headers) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { ...headers, "Content-Type": "application/json; charset=utf-8" },
  });
}

function fail(message, status = 400) {
  const error = new Error(message);
  error.status = status;
  return error;
}

/* Seul ton site (et l'aperçu sur ton Mac) a le droit d'appeler ce serveur */
function corsHeaders(request, env) {
  const origin = request.headers.get("Origin") || "";
  const siteOrigin = env.SITE_URL ? new URL(env.SITE_URL).origin : "";
  const allowed = [siteOrigin, "http://localhost:8000"].filter(Boolean);
  return {
    "Access-Control-Allow-Origin": allowed.includes(origin) ? origin : siteOrigin,
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Vary": "Origin",
  };
}

/* Minuscules, sans accents, mots de 4 lettres ou plus */
function keywords(text) {
  return (text || "")
    .toLowerCase()
    .normalize("NFD").replace(/[̀-ͯ]/g, "")
    .split(/[^a-z0-9]+/)
    .filter(w => w.length >= 4);
}

/* Comparaison du mot de passe sans fuite d'information sur sa longueur de correspondance */
function samePassword(a, b) {
  a = String(a || ""); b = String(b || "");
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  }
  return diff === 0 && b.length > 0;
}

/* ---------- 1. Question à l'IA ---------- */

async function ask(body, env) {
  const question = String(body.question || "").trim();
  if (!question) throw fail("Écris une question.");
  if (question.length > MAX_QUESTION_LENGTH) throw fail(`Question trop longue (${MAX_QUESTION_LENGTH} caractères maximum).`);
  if (!env.GROQ_API_KEY) throw fail("Clé Groq non configurée sur le serveur.", 500);

  // Les articles publiés par le site (7 derniers jours)
  const response = await fetch(`${env.SITE_URL.replace(/\/$/, "")}/data/articles.json`, { cf: { cacheTtl: 300 } });
  if (!response.ok) throw fail("Impossible de lire les articles du site.", 502);
  const articles = await response.json();

  const context = pickArticles(articles, question);
  const answer = await askGroq(question, context, env.GROQ_API_KEY);
  return { answer: answer.text, sources: answer.used.map(i => context[i]).map(a => ({ t: a.t, l: a.l, s: a.s, d: a.d })) };
}

/* Choisit les articles les plus utiles : mots en commun avec la question, importance, fraîcheur */
function pickArticles(articles, question) {
  const words = new Set(keywords(question));
  const scored = articles.map((a, index) => {
    const text = new Set(keywords(`${a.t} ${a.r || a.c} ${a.theme} ${a.zone}`));
    let overlap = 0;
    words.forEach(w => { if (text.has(w)) overlap++; });
    // Les articles sont déjà triés du plus récent au plus ancien : petit bonus aux plus récents
    return { a, score: overlap * 10 + (a.imp || 0) + Math.max(0, 3 - index / 100) };
  });
  scored.sort((x, y) => y.score - x.score);
  return scored.slice(0, CONTEXT_ARTICLES).map(x => x.a);
}

function buildMessages(question, context) {
  const lines = context.map((a, i) => `[${i + 1}] (${a.s}, ${a.d}) ${a.t} — ${a.r || a.c || ""}`.slice(0, 600));
  return [
    {
      role: "system",
      content:
        "Tu es l'assistant de veille d'actualité d'une étudiante en business international et géopolitique. " +
        "Réponds en français, en 3 à 6 phrases claires, UNIQUEMENT à partir des articles fournis. " +
        "Cite tes sources avec leur numéro entre crochets, ex. [2] ou [2][5]. " +
        "Si les articles ne permettent pas de répondre, dis-le simplement et propose une question proche. " +
        "N'invente aucun fait, chiffre ou date.",
    },
    { role: "user", content: `Articles récents :\n${lines.join("\n")}\n\nQuestion : ${question}` },
  ];
}

async function askGroq(question, context, apiKey) {
  const response = await fetch("https://api.groq.com/openai/v1/chat/completions", {
    method: "POST",
    headers: { "Authorization": `Bearer ${apiKey}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      model: GROQ_MODEL,
      messages: buildMessages(question, context),
      temperature: 0.2,
      reasoning_effort: "low",
      reasoning_format: "hidden",
      max_tokens: 1200,
    }),
  });
  if (response.status === 429) throw fail("L'IA est très sollicitée, réessaie dans une minute.", 429);
  if (!response.ok) throw fail("L'IA n'a pas pu répondre pour le moment.", 502);
  const data = await response.json();
  const text = (data.choices?.[0]?.message?.content || "").trim();
  // Numéros d'articles cités dans la réponse, ex. [3]
  const CITATION = /\[(\d+(?:\s*,\s*\d+)*)\]/g;   // [3] ou [3, 18]
  const used = [...new Set([...text.matchAll(CITATION)].flatMap(m => m[1].match(/\d+/g).map(n => Number(n) - 1)))]
    .filter(i => i >= 0 && i < context.length);
  // Renumérote les citations pour qu'elles correspondent à la liste des sources affichée : [14] -> [2]
  const renumbered = text.replace(CITATION, (match, group) =>
    group.match(/\d+/g).map(n => used.indexOf(Number(n) - 1)).filter(pos => pos !== -1).map(pos => `[${pos + 1}]`).join(""));
  return { text: renumbered, used };
}

/* ---------- 2. Ajouter / supprimer une source (via GitHub) ---------- */

function checkPassword(body, env) {
  if (!env.ADMIN_PASSWORD) throw fail("Mot de passe administrateur non configuré sur le serveur.", 500);
  if (!samePassword(body.password, env.ADMIN_PASSWORD)) throw fail("Mot de passe incorrect.", 403);
}

async function github(env, path, options = {}) {
  const response = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}${path}`, {
    ...options,
    headers: {
      "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
      "Accept": "application/vnd.github+json",
      "User-Agent": "veille-actu-worker",
      "X-GitHub-Api-Version": "2022-11-28",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (!response.ok) throw fail(`GitHub a refusé la demande (${response.status}).`, 502);
  return response.status === 204 ? null : response.json();
}

/* Texte <-> base64 en gardant les accents (UTF-8) */
function decodeBase64(b64) {
  const bytes = Uint8Array.from(atob(b64.replace(/\n/g, "")), c => c.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}
function encodeBase64(text) {
  let binary = "";
  new TextEncoder().encode(text).forEach(b => { binary += String.fromCharCode(b); });
  return btoa(binary);
}

async function readSourcesFile(env) {
  const file = await github(env, "/contents/sources.txt");
  return { text: decodeBase64(file.content), sha: file.sha };
}

async function writeSourcesFile(env, text, sha, message) {
  await github(env, "/contents/sources.txt", {
    method: "PUT",
    body: JSON.stringify({ message, content: encodeBase64(text), sha }),
  });
  // Relance la mise à jour du site (récupération des articles, etc.)
  await github(env, "/actions/workflows/veille.yml/dispatches", {
    method: "POST",
    body: JSON.stringify({ ref: "main" }),
  }).catch(() => null);
}

const sourceUrlOf = (line) => (line.includes("|") && !line.trim().startsWith("#")) ? line.split("|").slice(1).join("|").trim() : null;

async function addSource(body, env) {
  checkPassword(body, env);
  const name = String(body.name || "").replace(/[|\n\r]/g, " ").trim();
  const url = String(body.url || "").trim();
  if (!name || !/^https?:\/\/\S+$/.test(url)) throw fail("Indique un nom et une URL qui commence par http:// ou https://");

  // Vérifie que l'adresse est bien un flux RSS lisible
  const feed = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (Veille actu)" } }).catch(() => null);
  const content = feed && feed.ok ? (await feed.text()).slice(0, 200000) : "";
  if (!/<(rss|feed|rdf:RDF)[\s>]/i.test(content) || !/<(item|entry)[\s>]/i.test(content)) {
    throw fail("Cette adresse ne ressemble pas à un flux RSS lisible.");
  }

  const { text, sha } = await readSourcesFile(env);
  if (text.split("\n").some(line => sourceUrlOf(line) === url)) throw fail("Cette source est déjà dans la liste.");
  const newText = text.replace(/\s*$/, "\n") + `${name} | ${url}\n`;
  await writeSourcesFile(env, newText, sha, `Ajout de la source : ${name}`);
  return { ok: true, message: `Source « ${name} » ajoutée. Elle apparaîtra après la prochaine mise à jour (environ 10 minutes).` };
}

async function deleteSource(body, env) {
  checkPassword(body, env);
  const url = String(body.url || "").trim();
  const { text, sha } = await readSourcesFile(env);
  const lines = text.split("\n");
  const kept = lines.filter(line => sourceUrlOf(line) !== url);
  if (kept.length === lines.length) throw fail("Source introuvable.", 404);
  await writeSourcesFile(env, kept.join("\n"), sha, "Suppression d'une source");
  return { ok: true, message: "Source supprimée. Le site sera à jour après la prochaine mise à jour (environ 10 minutes)." };
}
