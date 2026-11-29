/* =====================================================================
   app.js — le JavaScript commun à toutes les pages du site.
   - bascule clair / sombre (mémorisée dans le navigateur)
   - réglages (prénom…) stockés dans le navigateur
   - chargement des articles (fichier data/articles.json)
   - fabrication d'une carte d'article (.news-card)
   ===================================================================== */

const Veille = (() => {
  /* ---------- Stockage dans le navigateur (protégé si indisponible) ---------- */
  function load(key, fallback) {
    try {
      const value = localStorage.getItem(key);
      return value === null ? fallback : JSON.parse(value);
    } catch (e) { return fallback; }
  }
  function save(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) {}
  }

  /* ---------- Thème clair / sombre ---------- */
  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }
  function applyTheme(theme) {
    if (theme === "dark") document.documentElement.setAttribute("data-theme", "dark");
    else document.documentElement.removeAttribute("data-theme");
    document.querySelectorAll(".theme-toggle").forEach(btn => {
      btn.textContent = theme === "dark" ? "☀️" : "🌙";
    });
  }
  function setTheme(theme) {
    try { localStorage.setItem("theme", theme); } catch (e) {}
    applyTheme(theme);
  }
  applyTheme(currentTheme());
  document.querySelectorAll(".theme-toggle").forEach(btn =>
    btn.addEventListener("click", () => setTheme(currentTheme() === "dark" ? "light" : "dark")));

  /* ---------- Réglages ---------- */
  const settings = () => Object.assign({ name: "Lola" }, load("settings", {}));
  const saveSettings = (values) => save("settings", Object.assign(settings(), values));

  /* ---------- Thèmes des articles ---------- */
  const THEMES = {
    "Économie":       { cls: "t-eco",     emoji: "💶" },
    "Marchés":        { cls: "t-markets", emoji: "📈" },
    "Géopolitique":   { cls: "t-geo",     emoji: "🌍" },
    "France":         { cls: "t-france",  emoji: "🇫🇷" },
    "International":  { cls: "t-intl",    emoji: "🗺️" },
    "Tech & énergie": { cls: "t-tech",    emoji: "⚡" },
  };
  const themeClass = (name) => (THEMES[name] || { cls: "t-none" }).cls;

  /* ---------- Dates ---------- */
  function todayParis() {
    // AAAA-MM-JJ à l'heure de Paris
    return new Intl.DateTimeFormat("fr-CA", { timeZone: "Europe/Paris" }).format(new Date());
  }
  function longDate(date = new Date()) {
    const s = date.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Paris" });
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  /* ---------- Articles ---------- */
  let cache = null;
  async function articles() {
    if (!cache) {
      const response = await fetch(window.ROOT + "data/articles.json", { cache: "no-cache" });
      cache = await response.json();
    }
    return cache;
  }

  /* Petit outil : crée un élément HTML (le texte est inséré sans risque) */
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  /* ---------- Favoris (« à lire plus tard ») et articles lus ----------
     Tout est enregistré dans ce navigateur :
       "saved" = { id: { article…, savedAt, pct } }   pct : 0 = pas commencé, 50 = ouvert, 100 = lu
       "read"  = { id: "AAAA-MM-JJ" }                 jour où l'article a été lu */
  const getSaved = () => load("saved", {});
  const getRead = () => load("read", {});
  const isSaved = (id) => Boolean(getSaved()[id]);
  const isRead = (id) => Boolean(getRead()[id]);

  function toggleSave(a) {
    const saved = getSaved();
    if (saved[a.id]) delete saved[a.id];
    else saved[a.id] = { id: a.id, t: a.t, l: a.l, s: a.s, d: a.d, img: a.img || "", theme: a.theme || "",
                         r: a.r || a.c || "", savedAt: Date.now(), pct: isRead(a.id) ? 100 : 0 };
    save("saved", saved);
    notify();
    return Boolean(saved[a.id]);
  }

  function setProgress(id, pct) {
    const saved = getSaved();
    if (saved[id]) { saved[id].pct = Math.max(saved[id].pct || 0, pct); save("saved", saved); }
  }

  /* Article ouvert (bouton « Lire ») : compté comme lu, et « ouvert » (50 %) s'il est en favori */
  function markOpened(id) {
    const read = getRead();
    if (!read[id]) { read[id] = todayParis(); save("read", read); }
    setProgress(id, 50);
    notify();
  }

  /* « Marquer comme lu » (100 %) ou le contraire */
  function setRead(id, value) {
    const read = getRead();
    if (value) read[id] = read[id] || todayParis(); else delete read[id];
    save("read", read);
    const saved = getSaved();
    if (saved[id]) { saved[id].pct = value ? 100 : 0; save("saved", saved); }
    notify();
  }

  function resetReading() {
    save("saved", {}); save("read", {}); notify();
  }

  /* Prévient la page qu'un favori ou une lecture a changé (pour mettre à jour l'affichage) */
  function notify() { document.dispatchEvent(new CustomEvent("veille:change")); }

  /* Tout lien portant data-id (titre, bouton Lire…) marque l'article comme lu quand on clique dessus */
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-id]");
    if (link) markOpened(Number(link.dataset.id));
  });

  /* Bouton 🔖 */
  function saveButton(a) {
    const btn = el("button", "icon-btn save", "🔖");
    btn.type = "button";
    const refresh = () => {
      const on = isSaved(a.id);
      btn.classList.toggle("is-saved", on);
      btn.title = on ? "Retirer de « À lire plus tard »" : "À lire plus tard";
      btn.setAttribute("aria-label", btn.title);
      btn.setAttribute("aria-pressed", on);
    };
    btn.onclick = () => { toggleSave(a); refresh(); };
    document.addEventListener("veille:change", refresh);
    refresh();
    return btn;
  }

  /* Lien vers l'article (s'ouvre dans un nouvel onglet et marque l'article comme lu) */
  function articleLink(a, className, text) {
    const link = el("a", className, text);
    link.href = a.l; link.target = "_blank"; link.rel = "noopener";
    link.dataset.id = a.id;
    return link;
  }

  /* ---------- Carte d'article du fil d'actu ---------- */
  function newsCard(a) {
    const card = el("article", "news-card " + themeClass(a.theme));
    if (a.img) {
      const img = el("img", "visual");
      img.src = a.img; img.alt = ""; img.loading = "lazy";
      img.onerror = () => img.replaceWith(el("div", "visual"));  // image cassée -> fond pastel
      card.append(img);
    } else {
      card.append(el("div", "visual"));
    }
    const body = el("div", "body");
    const meta = el("div", "meta");
    if (a.theme) meta.append(el("span", "tag", a.theme));
    meta.append(el("span", "", a.s + " · " + a.d));
    const readBadge = el("span", "read-badge", "✓ Lu");
    meta.append(readBadge);
    const h3 = el("h3");
    h3.append(articleLink(a, "", a.t));
    body.append(meta, h3);
    if (a.r || a.c) body.append(el("p", "summary", a.r || a.c));
    const actions = el("div", "actions");
    actions.append(articleLink(a, "btn btn-primary", "Lire"), saveButton(a));
    body.append(actions);
    card.append(body);
    const refresh = () => {
      const read = isRead(a.id);
      card.classList.toggle("is-read", read);
      readBadge.hidden = !read;
    };
    document.addEventListener("veille:change", refresh);
    refresh();
    return card;
  }

  /* ---------- Lecture audio du récap (synthèse vocale du navigateur, gratuite) ----------
     section : l'élément .audio ; recap : { day, text } */
  function audioPlayer(section, recap) {
    if (!section) return;
    const play = section.querySelector(".play");
    const stop = section.querySelector(".stop");
    const label = section.querySelector(".label");
    const synth = window.speechSynthesis;
    if (!recap || !recap.text) { label.textContent = "Pas encore de récap à écouter"; play.disabled = true; return; }
    if (!synth) { label.textContent = "Lecture audio non disponible sur ce navigateur"; play.disabled = true; return; }

    const dateFr = recap.day.split("-").reverse().join("/");
    label.textContent = `Écouter le récap du ${dateFr}`;
    let state = "idle";  // idle | playing | paused

    function frenchVoice() {
      const voices = synth.getVoices().filter(v => v.lang && v.lang.toLowerCase().startsWith("fr"));
      return voices.find(v => /google|amélie|thomas|audrey|marie/i.test(v.name)) || voices[0] || null;
    }

    function setState(next) {
      state = next;
      section.classList.toggle("is-playing", state === "playing");
      play.textContent = state === "playing" ? "❚❚" : "▶";
      play.setAttribute("aria-label", state === "playing" ? "Mettre en pause" : "Écouter le récap");
      stop.hidden = state === "idle";
      if (state === "idle") label.textContent = `Écouter le récap du ${dateFr}`;
    }

    function start() {
      synth.cancel();
      // On découpe en phrases : certains navigateurs coupent les textes trop longs
      const sentences = recap.text.match(/[^.!?]+[.!?]+/g) || [recap.text];
      const voice = frenchVoice();
      sentences.forEach((sentence, i) => {
        const u = new SpeechSynthesisUtterance(sentence.trim());
        u.lang = "fr-FR";
        if (voice) u.voice = voice;
        u.rate = 1.0;
        u.onstart = () => { label.textContent = `Lecture… ${i + 1}/${sentences.length}`; };
        if (i === sentences.length - 1) u.onend = () => setState("idle");
        synth.speak(u);
      });
      setState("playing");
    }

    play.onclick = () => {
      if (state === "idle") start();
      else if (state === "playing") { synth.pause(); setState("paused"); label.textContent = "En pause"; }
      else { synth.resume(); setState("playing"); }
    };
    stop.onclick = () => { synth.cancel(); setState("idle"); };
    window.addEventListener("beforeunload", () => synth.cancel());
  }

  /* ---------- Appel au mini-serveur (Cloudflare en ligne, preview.py sur ton Mac) ---------- */
  async function api(path, body) {
    const local = ["localhost", "127.0.0.1"].includes(location.hostname);
    const base = window.API_URL || (local ? "" : null);
    if (base === null) throw new Error("Le mini-serveur n'est pas encore configuré (variable WORKER_URL manquante sur GitHub).");
    let response;
    try {
      response = await fetch(base + path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (e) {
      throw new Error("Impossible de joindre le mini-serveur. Vérifie ta connexion.");
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `Erreur ${response.status}`);
    return data;
  }

  /* Mot de passe administrateur (pour modifier les sources), gardé dans ce navigateur */
  function adminPassword(forceAsk) {
    let pwd = load("adminPassword", "");
    if (!pwd || forceAsk) {
      pwd = prompt("Mot de passe administrateur (choisi lors de l'installation du mini-serveur) :") || "";
      if (pwd) save("adminPassword", pwd);
    }
    return pwd;
  }

  return { api, adminPassword, audioPlayer, load, save, settings, saveSettings, setTheme, currentTheme, THEMES, themeClass,
           todayParis, longDate, articles, el, newsCard, saveButton, articleLink,
           getSaved, getRead, isSaved, isRead, toggleSave, setProgress, markOpened, setRead, resetReading };
})();
