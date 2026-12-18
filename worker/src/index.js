/* Service PhéCompte : recettes anonymes (→ issues GitHub) et trouvailles de produits hypoprotéinés (→ base D1).
   Aucune donnée personnelle : pas de compte, pas d'adresse IP stockée (seulement une empreinte qui change chaque jour, pour les quotas). */
import {ALIMENTS} from "./aliments.js";
const TYPES = ["Pâtes, riz, semoule", "Pain, biscottes", "Biscuits, gâteaux", "Farines, préparations", "Desserts", "Boissons, substituts de lait", "Plats", "Autre"];
const LIMITS = {recette: 5, trouvaille: 20, correction: 20, photo: 15};
const PHOTO_MAX = 600000, PHOTOS_PER_FIND = 6;
const okPhoto = d => typeof d === "string" && d.length <= PHOTO_MAX && d.startsWith("data:image/jpeg;base64,/9j/") && /^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(d);
const PID = /^([a-z0-9]{2,16}-[a-f0-9]{10})$/;
const today = () => new Date().toISOString().slice(0, 10);
const uid = () => crypto.randomUUID().replace(/-/g, "").slice(0, 12);

function cors(req, env){
  const o = req.headers.get("Origin") || "", ok = (env.ALLOWED_ORIGINS || "").split(",").map(s => s.trim()).includes(o);
  return ok ? {"Access-Control-Allow-Origin": o, "Access-Control-Allow-Methods": "GET,POST,OPTIONS", "Access-Control-Allow-Headers": "Content-Type,Authorization", "Vary": "Origin"} : {};
}
const json = (data, status, h) => new Response(JSON.stringify(data), {status: status || 200, headers: {"Content-Type": "application/json; charset=utf-8", ...h}});
const fail = (msg, status, h) => json({ok: false, error: msg}, status || 400, h);

async function ipHash(req, env){
  const ip = req.headers.get("CF-Connecting-IP") || "local";
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(ip + "|" + today() + "|" + (env.HASH_SALT || "phecompte")));
  return [...new Uint8Array(d)].slice(0, 12).map(b => b.toString(16).padStart(2, "0")).join("");
}
async function turnstile(token, req, env){
  if (env.TURNSTILE_BYPASS === "1") return true;                      // tests locaux uniquement
  if (!env.TURNSTILE_SECRET || !token) return false;
  const f = new FormData(); f.append("secret", env.TURNSTILE_SECRET); f.append("response", token);
  const ip = req.headers.get("CF-Connecting-IP"); if (ip) f.append("remoteip", ip);
  const r = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {method: "POST", body: f});
  const d = await r.json().catch(() => ({}));
  return d.success === true;
}
async function quota(env, h, kind){
  const day = today();
  const row = await env.DB.prepare("SELECT n FROM quotas WHERE ip_hash=? AND day=? AND kind=?").bind(h, day, kind).first();
  if (row && row.n >= LIMITS[kind]) return false;
  await env.DB.prepare("INSERT INTO quotas (ip_hash, day, kind, n) VALUES (?,?,?,1) ON CONFLICT(ip_hash, day, kind) DO UPDATE SET n = n + 1").bind(h, day, kind).run();
  return true;
}
/* validation */
const clean = (v, max) => typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f`<>]/g, " ").replace(/\s+/g, " ").trim().slice(0, max) : "";
const num = (v, lo, hi) => { const n = typeof v === "number" ? v : parseFloat(String(v ?? "").replace(",", ".")); return Number.isFinite(n) && n >= lo && n <= hi ? Math.round(n * 100) / 100 : null; };

function checkFind(x){
  const e = [];
  const o = {product: clean(x.product, 80), brand: clean(x.brand, 60), type: TYPES.includes(x.type) ? x.type : "Autre", ean: /^\d{8,14}$/.test(String(x.ean || "")) ? String(x.ean) : null,
    weight_g: num(x.weight_g, 1, 20000), prot: num(x.prot, 0, 100), kcal: num(x.kcal, 0, 900), ou: x.ou === "web" ? "web" : "magasin",
    store: clean(x.store, 60), city: clean(x.city, 60), cp: /^\d{5}$/.test(String(x.cp || "")) ? String(x.cp) : null, url: null, price: num(x.price, 0, 1000), note: clean(x.note, 200)};
  if (o.product.length < 2) e.push("nom du produit");
  if (o.prot === null) e.push("protéines pour 100 g (nombre entre 0 et 100)");
  if (o.ou === "magasin"){ if (o.store.length < 2) e.push("magasin"); if (o.city.length < 2) e.push("ville"); }
  else { const u = String(x.url || "").trim(); if (/^https?:\/\/[^\s<>"]{4,300}$/i.test(u)) o.url = u; else e.push("lien du site (https://…)"); o.store = o.store || (o.url ? new URL(o.url).hostname.replace(/^www\./, "") : ""); }
  return {o, e};
}
/* jeton de modification remis à l'appareil qui a signalé la trouvaille (seule son empreinte est gardée) */
const sha = async t => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(t))))].map(b => b.toString(16).padStart(2, "0")).join("");
const editToken = () => [...crypto.getRandomValues(new Uint8Array(18))].map(b => b.toString(16).padStart(2, "0")).join("");
const updateFind = (env, id, o) => env.DB.prepare("UPDATE trouvailles SET product = ?, brand = ?, type = ?, ean = ?, weight_g = ?, prot = ?, kcal = ?, ou = ?, store = ?, city = ?, cp = ?, url = ?, price = ?, note = ? WHERE id = ?")
  .bind(o.product, o.brand, o.type, o.ean, o.weight_g, o.prot, o.kcal, o.ou, o.store, o.city, o.cp, o.url, o.price, o.note, id).run();
/* composition déclarée : lait, céréales, pomme de terre (seule ou avec d'autres légumes) — table compo */
const COMPO = ["lait", "cereales", "pdt", "pdt_seule"];
const compoOf = x => { const c = x && typeof x.compo === "object" && x.compo ? x.compo : null; return c ? Object.fromEntries(COMPO.map(k => [k, c[k] ? 1 : 0])) : null; };
const saveCompo = (env, id, c) => c ? env.DB.prepare("INSERT INTO compo (find_id, lait, cereales, pdt, pdt_seule) VALUES (?,?,?,?,?) ON CONFLICT(find_id) DO UPDATE SET lait = excluded.lait, cereales = excluded.cereales, pdt = excluded.pdt, pdt_seule = excluded.pdt_seule")
  .bind(id, c.lait, c.cereales, c.pdt, c.pdt && c.pdt_seule ? 1 : 0).run() : null;
const withCompo = rows => rows.map(({c_lait, c_cereales, c_pdt, c_pdt_seule, ...r}) => ({...r, compo: c_lait == null ? null : {lait:!!c_lait, cereales:!!c_cereales, pdt:!!c_pdt, pdt_seule:!!c_pdt_seule}}));
const COMPO_JOIN = "LEFT JOIN compo c ON c.find_id = t.id", COMPO_COLS = "c.lait AS c_lait, c.cereales AS c_cereales, c.pdt AS c_pdt, c.pdt_seule AS c_pdt_seule";
const PUBLIC_COLS = "id, created, product, brand, type, ean, weight_g, prot, kcal, ou, store, city, cp, url, price, note, seen, gone, last_seen";

/* recette : validation et recalcul de la Phé (même méthode que l'application et scripts/recettes.py) */
const R_TYPES = ["Entrée", "Plat principal", "Dessert", "Pain"], R_LEVELS = ["Facile", "Moyen", "Difficile"];
const R_MODES = {base:"", prot:"produit emballé", phe:"Phé indiquée sur l'étiquette", zero:"sans Phé"};
const PART = 20;
const fr = (x, d) => (Math.round(x * 10 ** d) / 10 ** d).toLocaleString("fr-FR", {maximumFractionDigits:d}).replace(/\u202f|\u00a0/g, " ");
function checkRecipe(p){
  const e = [], n = clean(p.n, 80);
  if (n.length < 3) e.push("nom de la recette");
  if (!R_TYPES.includes(p.t)) e.push("type de recette");
  if (!R_LEVELS.includes(p.lv)) e.push("niveau");
  const min = num(p.min, 0, 1440); if (min === null) e.push("temps de préparation");
  const ings = Array.isArray(p.ing) ? p.ing.slice(0, 41) : [];
  if (!ings.length || ings.length > 40) e.push("ingrédients (1 à 40)");
  const steps = Array.isArray(p.et) ? p.et.map(s => clean(s, 800)).filter(Boolean) : [];
  if (!steps.length || steps.length > 30) e.push("étapes (1 à 30)");
  const det = [], ingOut = []; let total = 0;
  for (const x of ings){
    if (!x || typeof x !== "object"){ e.push("ingrédient invalide"); break; }
    let nom = clean(x.nom, 80); const g = num(x.g, 0.1, 5000), mode = x.mode; let phe = null; const o = {nom, g, mode};
    if (!nom || g === null){ e.push("ingrédient incomplet (nom et grammes)"); break; }
    if (mode === "zero") phe = 0;
    else if (mode === "base"){ const f = ALIMENTS[x.ref]; if (!f){ e.push(`aliment « ${nom} » absent de la base`); break; } nom = f[0]; o.ref = x.ref; o.nom = nom; phe = g / f[1] * PART; }
    else if (mode === "prot"){ const lait = x.lait === true, pr = num(x.prot, 0, lait ? 12 : 5); if (pr === null){ e.push(`protéines de « ${nom} »`); break; } o.prot = pr; o.lait = lait; phe = g * pr * (lait ? 50 : pr < 0.8 ? 32 : 38) / 100; }
    else if (mode === "phe"){ const v = num(x.phe100, 0, 5000); if (v === null){ e.push(`Phé de « ${nom} »`); break; } o.phe100 = v; phe = g * v / 100; }
    else { e.push("type d'ingrédient"); break; }
    total += phe; ingOut.push(o);
    det.push({txt:`${fr(g, 2)} g ${nom}` + (mode === "base" ? "" : ` (${R_MODES[mode]})`), parts:Math.round(phe / PART * 100) / 100, mode});
  }
  const kcal = p.kcal == null || p.kcal === "" ? null : num(p.kcal, 0, 50000);
  const payload = {v:1, n, t:p.t, lv:p.lv, min, p:clean(String(p.p ?? ""), 3), kcal, auteur:clean(p.auteur, 40), ing:ingOut, et:steps};
  const recette = {src:"communaute", statut:"validee", n, t:p.t, lv:p.lv, min, p:payload.p, kcal, phe:Math.round(total), parts:fr(total / PART, 1),
    ing:det.map(d => d.txt), ingDetail:det, k:[], et:steps, auteur:payload.auteur};
  return {e, payload, recette};
}


/* récapitulatif quotidien par e-mail (Brevo) : nouvelles trouvailles et recettes à valider depuis le dernier envoi */
async function buildDigest(env){
  const last = (await env.DB.prepare("SELECT v FROM meta WHERE k = 'last_digest'").first())?.v || "1970-01-01T00:00:00Z";
  const finds = (await env.DB.prepare("SELECT product, brand, ou, store, city, url, prot, kcal FROM trouvailles WHERE created > ? AND hidden = 0 ORDER BY created").bind(last).all()).results;
  const newRec = (await env.DB.prepare("SELECT n FROM recettes WHERE created > ? ORDER BY created").bind(last).all()).results;
  const pending = (await env.DB.prepare("SELECT COUNT(*) AS c FROM recettes WHERE statut = 'attente'").first()).c;
  const corr = (await env.DB.prepare("SELECT COUNT(*) AS c FROM corrections WHERE statut = 'attente' AND created > ?").bind(last).first()).c;
  const phot = (await env.DB.prepare("SELECT COUNT(*) AS c FROM photos WHERE statut = 'attente' AND created > ?").bind(last).first()).c
    + (await env.DB.prepare("SELECT COUNT(*) AS c FROM prod_photos WHERE statut = 'attente' AND created > ?").bind(last).first()).c;
  const pcorr = (await env.DB.prepare("SELECT COUNT(*) AS c FROM prod_corr WHERE statut = 'attente' AND created > ?").bind(last).first()).c;
  const e = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  const where = f => f.ou === "web" ? (f.url || "web") : `${f.store}, ${f.city}`;
  const subject = `PhéCompte : ${finds.length} nouvelle${finds.length > 1 ? "s" : ""} trouvaille${finds.length > 1 ? "s" : ""}, ${pending} recette${pending > 1 ? "s" : ""} à valider`;
  const text = [subject, "", finds.length ? "Nouvelles trouvailles :" : "", ...finds.map(f => `- ${f.product}${f.brand ? " (" + f.brand + ")" : ""} : ${where(f)}`),
    newRec.length ? "\nNouvelles recettes proposées :" : "", ...newRec.map(r => `- ${r.n}`), `\nRecettes en attente de validation : ${pending}`, corr ? `Corrections de valeurs proposées : ${corr}` : "", phot ? `Photos à vérifier : ${phot}` : "", pcorr ? `Corrections du catalogue des magasins : ${pcorr}` : "", `Modération : ${env.ADMIN_URL}`, `Application : ${env.SITE_URL}`].filter(s => s !== "").join("\n");
  const html = `<div style="font-family:system-ui,sans-serif;font-size:15px;color:#12232e;max-width:560px">
    <h2 style="font-size:18px">PhéCompte : récapitulatif du jour</h2>
    ${finds.length ? `<p><b>${finds.length} nouvelle${finds.length > 1 ? "s" : ""} trouvaille${finds.length > 1 ? "s" : ""}</b></p><ul>${finds.map(f => `<li>${e(f.product)}${f.brand ? " (" + e(f.brand) + ")" : ""} : ${e(where(f))} <span style="color:#667">· ${e(f.prot)} g de protéines/100 g</span></li>`).join("")}</ul>` : ""}
    ${newRec.length ? `<p><b>${newRec.length} nouvelle${newRec.length > 1 ? "s" : ""} recette${newRec.length > 1 ? "s" : ""} proposée${newRec.length > 1 ? "s" : ""}</b></p><ul>${newRec.map(r => `<li>${e(r.n)}</li>`).join("")}</ul>` : ""}
    <p>Recettes en attente de validation : <b>${pending}</b></p>${corr ? `<p>Corrections de valeurs proposées : <b>${corr}</b></p>` : ""}${phot ? `<p>Photos à vérifier : <b>${phot}</b></p>` : ""}${pcorr ? `<p>Corrections du catalogue des magasins : <b>${pcorr}</b></p>` : ""}
    <p><a href="${e(env.ADMIN_URL)}" style="background:#0d7a70;color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none">Ouvrir la modération</a></p>
    <p style="color:#667;font-size:13px">E-mail automatique envoyé seulement les jours avec du nouveau.</p></div>`;
  return {nouveau: finds.length + newRec.length + corr + phot + pcorr, subject, text, html};
}
async function sendDigest(env, force){
  const d = await buildDigest(env);
  if (!d.nouveau && !force) return {envoye: false, raison: "rien de nouveau"};
  const to = String(env.NOTIFY_EMAILS || "").split(",").map(s => s.trim()).filter(s => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(s));
  if (!env.BREVO_API_KEY || !env.NOTIFY_FROM || !to.length) return {envoye: false, raison: "e-mail non configuré (BREVO_API_KEY, NOTIFY_FROM, NOTIFY_EMAILS)", apercu: d.text};
  const r = await fetch("https://api.brevo.com/v3/smtp/email", {method: "POST", headers: {"api-key": env.BREVO_API_KEY, "Content-Type": "application/json", "Accept": "application/json"},
    body: JSON.stringify({sender: {name: "PhéCompte", email: env.NOTIFY_FROM}, to: to.map(email => ({email})), subject: d.subject, htmlContent: d.html, textContent: d.text})});
  if (!r.ok) return {envoye: false, raison: "Brevo a refusé l'envoi (" + r.status + ") : " + (await r.text()).slice(0, 200)};
  await env.DB.prepare("INSERT INTO meta (k, v) VALUES ('last_digest', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v").bind(new Date().toISOString()).run();
  return {envoye: true, destinataires: to.length, sujet: d.subject};
}
const parisHour = () => +new Intl.DateTimeFormat("fr-FR", {timeZone: "Europe/Paris", hour: "numeric", hourCycle: "h23"}).format(new Date());

export default {
  async scheduled(event, env, ctx){
    if (parisHour() !== 21) return;                      // 21 h à Paris, quelle que soit la saison
    ctx.waitUntil(sendDigest(env, false));
  },
  async fetch(req, env){
    const url = new URL(req.url), path = url.pathname.replace(/\/+$/, "") || "/", h = cors(req, env);
    if (req.method === "OPTIONS") return new Response(null, {status: 204, headers: h});
    try {
      if (path === "/" || path === "/sante") return json({ok: true, service: "phecompte-api"}, 200, h);

      if (path === "/trouvailles" && req.method === "GET"){
        const r = await env.DB.prepare(`SELECT ${PUBLIC_COLS.split(", ").map(c => "t." + c).join(", ")}, ${COMPO_COLS} FROM trouvailles t ${COMPO_JOIN} WHERE t.hidden = 0 ORDER BY t.last_seen DESC LIMIT 1000`).all();
        const ph = (await env.DB.prepare("SELECT id, find_id FROM photos WHERE statut = 'validee' ORDER BY created").all()).results;
        const list = withCompo(r.results); for (const t of list){ const l = ph.filter(x => x.find_id === t.id).map(x => x.id); if (l.length) t.photos = l; }
        return json({ok: true, trouvailles: list}, 200, {...h, "Cache-Control": "public, max-age=60"});
      }
      if (path === "/trouvailles" && req.method === "POST"){
        const d = await req.json().catch(() => null); if (!d || typeof d.item !== "object") return fail("Requête invalide.", 400, h);
        if (!(await turnstile(d.token, req, env))) return fail("Vérification anti-robot échouée : réessayez.", 403, h);
        const {o, e} = checkFind(d.item); if (e.length) return fail("À compléter : " + e.join(", ") + ".", 422, h);
        const ih = await ipHash(req, env); if (!(await quota(env, ih, "trouvaille"))) return fail("Limite de signalements atteinte pour aujourd'hui.", 429, h);
        const id = uid(), now = new Date().toISOString();
        await env.DB.prepare(`INSERT INTO trouvailles (id, created, product, brand, type, ean, weight_g, prot, kcal, ou, store, city, cp, url, price, note, seen, gone, last_seen, hidden, ip_hash)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,0,?,0,?)`).bind(id, now, o.product, o.brand, o.type, o.ean, o.weight_g, o.prot, o.kcal, o.ou, o.store, o.city, o.cp, o.url, o.price, o.note, now, ih).run();
        await env.DB.prepare("INSERT OR IGNORE INTO avis (find_id, ip_hash, day, kind) VALUES (?,?,?,'vu')").bind(id, ih, today()).run();
        await saveCompo(env, id, compoOf(d.item));
        const edit = editToken(); await env.DB.prepare("INSERT INTO edits (find_id, token_hash) VALUES (?, ?)").bind(id, await sha(edit)).run();
        return json({ok: true, id, edit}, 201, h);
      }
      let m = path.match(/^\/trouvailles\/([a-f0-9]{12})\/modifier$/);
      if (m && req.method === "POST"){
        const d = await req.json().catch(() => null); if (!d || typeof d.item !== "object" || typeof d.edit !== "string") return fail("Requête invalide.", 400, h);
        const row = await env.DB.prepare("SELECT token_hash FROM edits WHERE find_id = ?").bind(m[1]).first();
        if (!row || row.token_hash !== await sha(d.edit)) return fail("Seul l'appareil qui a signalé cette trouvaille peut la modifier.", 403, h);
        const {o, e} = checkFind(d.item); if (e.length) return fail("À compléter : " + e.join(", ") + ".", 422, h);
        await updateFind(env, m[1], o); await saveCompo(env, m[1], compoOf(d.item));
        return json({ok: true}, 200, h);
      }
      m = path.match(/^\/trouvailles\/([a-f0-9]{12})\/correction$/);
      if (m && req.method === "POST"){
        const d = await req.json().catch(() => ({})), prot = num(d.prot, 0, 100), kcal = num(d.kcal, 0, 900);
        if (prot === null) return fail("Protéines pour 100 g : nombre entre 0 et 100.", 422, h);
        const ex = await env.DB.prepare("SELECT id FROM trouvailles WHERE id = ? AND hidden = 0").bind(m[1]).first(); if (!ex) return fail("Trouvaille introuvable.", 404, h);
        const ih = await ipHash(req, env); if (!(await quota(env, ih, "correction"))) return fail("Limite de corrections atteinte pour aujourd'hui.", 429, h);
        await env.DB.prepare("INSERT INTO corrections (id, find_id, created, prot, kcal, note, statut, ip_hash) VALUES (?,?,?,?,?,?,'attente',?)").bind(uid(), m[1], new Date().toISOString(), prot, kcal, clean(d.note, 200), ih).run();
        return json({ok: true}, 201, h);
      }
      m = path.match(/^\/trouvailles\/([a-f0-9]{12})\/photos$/);
      if (m && req.method === "POST"){
        const d = await req.json().catch(() => ({})), data = typeof d.data === "string" ? d.data : "";
        if (!okPhoto(data)) return fail("Photo invalide ou trop lourde.", 422, h);
        const ex = await env.DB.prepare("SELECT id FROM trouvailles WHERE id = ? AND hidden = 0").bind(m[1]).first(); if (!ex) return fail("Trouvaille introuvable.", 404, h);
        const n = (await env.DB.prepare("SELECT COUNT(*) AS c FROM photos WHERE find_id = ?").bind(m[1]).first()).c; if (n >= PHOTOS_PER_FIND) return fail("Cette trouvaille a déjà assez de photos.", 409, h);
        const ih = await ipHash(req, env); if (!(await quota(env, ih, "photo"))) return fail("Limite de photos atteinte pour aujourd'hui.", 429, h);
        await env.DB.prepare("INSERT INTO photos (id, find_id, created, statut, data, ip_hash) VALUES (?,?,?,'attente',?,?)").bind(uid(), m[1], new Date().toISOString(), data, ih).run();
        return json({ok: true}, 201, h);
      }
      /* catalogue grande distribution : corrections et photos validées, propositions sans compte */
      if (path === "/produits/extras" && req.method === "GET"){
        const cs = (await env.DB.prepare("SELECT pid, prot, kcal, compo, created FROM prod_corr WHERE statut = 'appliquee' ORDER BY created").all()).results;
        const ps = (await env.DB.prepare("SELECT id, pid FROM prod_photos WHERE statut = 'validee' ORDER BY created").all()).results;
        const corr = {}, photos = {};
        for (const c of cs) corr[c.pid] = {...(corr[c.pid] || {}), ...(c.prot != null ? {prot:c.prot} : {}), ...(c.kcal != null ? {kcal:c.kcal} : {}), ...(c.compo ? {compo:JSON.parse(c.compo)} : {}), date:c.created.slice(0, 10)};
        for (const x of ps) (photos[x.pid] = photos[x.pid] || []).push(x.id);
        return json({ok: true, corr, photos}, 200, {...h, "Cache-Control": "public, max-age=60"});
      }
      m = path.match(/^\/produits\/([a-z0-9]{2,16}-[a-f0-9]{10})\/(correction|photos)$/);
      if (m && req.method === "POST"){
        const d = await req.json().catch(() => ({})), label = clean(d.label, 160), ih = await ipHash(req, env);
        if (m[2] === "photos"){
          if (!okPhoto(d.data)) return fail("Photo invalide ou trop lourde.", 422, h);
          const n = (await env.DB.prepare("SELECT COUNT(*) AS c FROM prod_photos WHERE pid = ?").bind(m[1]).first()).c; if (n >= PHOTOS_PER_FIND) return fail("Ce produit a déjà assez de photos.", 409, h);
          if (!(await quota(env, ih, "photo"))) return fail("Limite de photos atteinte pour aujourd'hui.", 429, h);
          await env.DB.prepare("INSERT INTO prod_photos (id, pid, label, created, statut, data, ip_hash) VALUES (?,?,?,?,'attente',?,?)").bind(uid(), m[1], label, new Date().toISOString(), d.data, ih).run();
          return json({ok: true}, 201, h);
        }
        const prot = d.prot == null || d.prot === "" ? null : num(d.prot, 0, 100), kcal = d.kcal == null || d.kcal === "" ? null : num(d.kcal, 0, 900), compo = compoOf(d);
        if (d.prot != null && d.prot !== "" && prot === null) return fail("Protéines pour 100 g : nombre entre 0 et 100.", 422, h);
        if (d.kcal != null && d.kcal !== "" && kcal === null) return fail("Calories pour 100 g : nombre entre 0 et 900.", 422, h);
        if (prot === null && kcal === null && !compo) return fail("Indiquez au moins une valeur à corriger.", 422, h);
        if (!(await quota(env, ih, "correction"))) return fail("Limite de corrections atteinte pour aujourd'hui.", 429, h);
        await env.DB.prepare("INSERT INTO prod_corr (id, pid, label, created, prot, kcal, compo, note, statut, ip_hash) VALUES (?,?,?,?,?,?,?,?,'attente',?)").bind(uid(), m[1], label, new Date().toISOString(), prot, kcal, compo ? JSON.stringify(compo) : null, clean(d.note, 200), ih).run();
        return json({ok: true}, 201, h);
      }
      m = path.match(/^\/photos\/([a-f0-9]{12})\.jpg$/);
      if (m && req.method === "GET"){
        const r = await env.DB.prepare("SELECT data FROM photos WHERE id = ? AND statut = 'validee' UNION ALL SELECT data FROM prod_photos WHERE id = ? AND statut = 'validee'").bind(m[1], m[1]).first(); if (!r) return new Response("Introuvable", {status: 404, headers: h});
        const bin = Uint8Array.from(atob(r.data.slice(r.data.indexOf(",") + 1)), c => c.charCodeAt(0));
        return new Response(bin, {headers: {...h, "Content-Type": "image/jpeg", "Cache-Control": "public, max-age=604800, immutable", "X-Content-Type-Options": "nosniff"}});
      }
      m = path.match(/^\/trouvailles\/([a-f0-9]{12})\/avis$/);
      if (m && req.method === "POST"){
        const d = await req.json().catch(() => ({})), kind = d.kind === "absent" ? "absent" : "vu", ih = await ipHash(req, env);
        const ex = await env.DB.prepare("SELECT id FROM trouvailles WHERE id = ? AND hidden = 0").bind(m[1]).first(); if (!ex) return fail("Trouvaille introuvable.", 404, h);
        const ins = await env.DB.prepare("INSERT OR IGNORE INTO avis (find_id, ip_hash, day, kind) VALUES (?,?,?,?)").bind(m[1], ih, today(), kind).run();
        if (!ins.meta.changes) return json({ok: true, deja: true}, 200, h);
        await env.DB.prepare(kind === "vu" ? "UPDATE trouvailles SET seen = seen + 1, last_seen = ? WHERE id = ?" : "UPDATE trouvailles SET gone = gone + 1 WHERE id = ?")
          .bind(...(kind === "vu" ? [new Date().toISOString(), m[1]] : [m[1]])).run();
        return json({ok: true}, 200, h);
      }
      if (path === "/recettes" && req.method === "GET"){
        const r = await env.DB.prepare("SELECT id, created, moderated, recette FROM recettes WHERE statut = 'validee' ORDER BY moderated DESC LIMIT 500").all();
        const list = r.results.map(x => ({...JSON.parse(x.recette), id:"cf-" + x.id, date:(x.moderated || x.created).slice(0, 10)}));
        return json({ok: true, recettes: list}, 200, {...h, "Cache-Control": "public, max-age=60"});
      }
      if (path === "/recettes" && req.method === "POST"){
        const d = await req.json().catch(() => null), p = d && d.recette;
        if (!p || typeof p !== "object" || JSON.stringify(p).length > 30000) return fail("Recette invalide.", 400, h);
        const {e, payload, recette} = checkRecipe(p); if (e.length) return fail("À corriger : " + e.join(", ") + ".", 422, h);
        if (!(await turnstile(d.token, req, env))) return fail("Vérification anti-robot échouée : réessayez.", 403, h);
        const ih = await ipHash(req, env); if (!(await quota(env, ih, "recette"))) return fail("Limite d'envois atteinte pour aujourd'hui.", 429, h);
        const id = uid();
        await env.DB.prepare("INSERT INTO recettes (id, created, statut, n, recette, payload, ip_hash) VALUES (?,?,'attente',?,?,?,?)")
          .bind(id, new Date().toISOString(), payload.n, JSON.stringify(recette), JSON.stringify(payload), ih).run();
        return json({ok: true, id, parts: recette.parts}, 201, h);
      }

      /* modération : page /admin + API protégée par ADMIN_TOKEN */
      if (path === "/admin" && req.method === "GET") return new Response(ADMIN_HTML, {headers: {"Content-Type": "text/html; charset=utf-8"}});
      if (path.startsWith("/admin/")){
        if (!env.ADMIN_TOKEN || req.headers.get("Authorization") !== "Bearer " + env.ADMIN_TOKEN) return fail("Accès refusé.", 401);
        if (path === "/admin/trouvailles" && req.method === "GET"){
          const r = await env.DB.prepare(`SELECT ${PUBLIC_COLS.split(", ").map(c => "t." + c).join(", ")}, t.hidden, ${COMPO_COLS} FROM trouvailles t ${COMPO_JOIN} ORDER BY t.created DESC LIMIT 2000`).all();
          r.results = withCompo(r.results);
          const cs = (await env.DB.prepare("SELECT id, find_id, created, prot, kcal, note FROM corrections WHERE statut = 'attente' ORDER BY created").all()).results;
          for (const t of r.results) t.corrections = cs.filter(c => c.find_id === t.id);
          const ph = (await env.DB.prepare("SELECT id, find_id, statut, CASE statut WHEN 'attente' THEN data END AS data FROM photos ORDER BY created").all()).results;
          for (const t of r.results) t.photos = ph.filter(x => x.find_id === t.id).map(({find_id, ...x}) => x);
          r.results.sort((a, b) => (b.photos.some(x => x.statut === "attente") || b.corrections.length ? 1 : 0) - (a.photos.some(x => x.statut === "attente") || a.corrections.length ? 1 : 0));
          return json({ok: true, trouvailles: r.results});
        }
        if (path === "/admin/recettes" && req.method === "GET"){
          const r = await env.DB.prepare("SELECT id, created, statut, moderated, recette FROM recettes ORDER BY CASE statut WHEN 'attente' THEN 0 WHEN 'validee' THEN 1 ELSE 2 END, created DESC LIMIT 1000").all();
          return json({ok: true, recettes: r.results.map(x => ({id:x.id, created:x.created, statut:x.statut, moderated:x.moderated, ...JSON.parse(x.recette), statutRecette:x.statut}))});
        }
        if (path === "/admin/produits" && req.method === "GET"){
          const corr = (await env.DB.prepare("SELECT id, pid, label, created, prot, kcal, compo, note, statut FROM prod_corr ORDER BY CASE statut WHEN 'attente' THEN 0 ELSE 1 END, created DESC LIMIT 500").all()).results;
          const photos = (await env.DB.prepare("SELECT id, pid, label, created, statut, CASE statut WHEN 'attente' THEN data END AS data FROM prod_photos ORDER BY CASE statut WHEN 'attente' THEN 0 ELSE 1 END, created DESC LIMIT 500").all()).results;
          return json({ok: true, corr: corr.map(c => ({...c, compo: c.compo ? JSON.parse(c.compo) : null})), photos});
        }
        m = path.match(/^\/admin\/(prod_corr|prod_photos)\/([a-f0-9]{12})$/);
        if (m && req.method === "POST"){
          const d = await req.json().catch(() => ({}));
          if (m[1] === "prod_photos") await env.DB.prepare(d.action === "valider" ? "UPDATE prod_photos SET statut = 'validee' WHERE id = ?" : "DELETE FROM prod_photos WHERE id = ?").bind(m[2]).run();
          else await env.DB.prepare("UPDATE prod_corr SET statut = ? WHERE id = ?").bind(d.action === "appliquer" ? "appliquee" : d.action === "annuler" ? "annulee" : "ignoree", m[2]).run();
          return json({ok: true});
        }
        if (path === "/admin/recapitulatif" && req.method === "POST") return json({ok: true, ...(await sendDigest(env, true))});
        const mr = path.match(/^\/admin\/recettes\/([a-f0-9]{12})$/);
        if (mr && req.method === "POST"){
          const d = await req.json().catch(() => ({})), now = new Date().toISOString();
          if (d.action === "supprimer") await env.DB.prepare("DELETE FROM recettes WHERE id = ?").bind(mr[1]).run();
          else { const st = {valider:"validee", refuser:"refusee", attente:"attente"}[d.action]; if (!st) return fail("Action inconnue.");
            await env.DB.prepare("UPDATE recettes SET statut = ?, moderated = ? WHERE id = ?").bind(st, now, mr[1]).run(); }
          return json({ok: true});
        }
        m = path.match(/^\/admin\/photos\/([a-f0-9]{12})$/);
        if (m && req.method === "POST"){
          const d = await req.json().catch(() => ({}));
          if (d.action === "valider") await env.DB.prepare("UPDATE photos SET statut = 'validee' WHERE id = ?").bind(m[1]).run();
          else await env.DB.prepare("DELETE FROM photos WHERE id = ?").bind(m[1]).run();
          return json({ok: true});
        }
        m = path.match(/^\/admin\/corrections\/([a-f0-9]{12})$/);
        if (m && req.method === "POST"){
          const d = await req.json().catch(() => ({})), c = await env.DB.prepare("SELECT find_id, prot, kcal FROM corrections WHERE id = ?").bind(m[1]).first(); if (!c) return fail("Correction introuvable.", 404);
          if (d.action === "appliquer") await env.DB.prepare("UPDATE trouvailles SET prot = ?, kcal = COALESCE(?, kcal) WHERE id = ?").bind(c.prot, c.kcal, c.find_id).run();
          await env.DB.prepare("UPDATE corrections SET statut = ? WHERE id = ?").bind(d.action === "appliquer" ? "appliquee" : "ignoree", m[1]).run();
          return json({ok: true});
        }
        m = path.match(/^\/admin\/trouvailles\/([a-f0-9]{12})$/);
        if (m && req.method === "POST"){
          const d = await req.json().catch(() => ({}));
          if (d.action === "supprimer"){ await env.DB.prepare("DELETE FROM trouvailles WHERE id = ?").bind(m[1]).run(); await env.DB.prepare("DELETE FROM avis WHERE find_id = ?").bind(m[1]).run(); await env.DB.prepare("DELETE FROM edits WHERE find_id = ?").bind(m[1]).run(); await env.DB.prepare("DELETE FROM compo WHERE find_id = ?").bind(m[1]).run(); await env.DB.prepare("DELETE FROM photos WHERE find_id = ?").bind(m[1]).run(); }
          else if (d.action === "modifier"){
            const cur = await env.DB.prepare(`SELECT ${PUBLIC_COLS} FROM trouvailles WHERE id = ?`).bind(m[1]).first(); if (!cur) return fail("Trouvaille introuvable.", 404);
            const {o, e} = checkFind({...cur, ...(d.item || {})}); if (e.length) return fail("À compléter : " + e.join(", ") + ".", 422);
            await updateFind(env, m[1], o); await saveCompo(env, m[1], compoOf(d.item));
          }
          else await env.DB.prepare("UPDATE trouvailles SET hidden = ? WHERE id = ?").bind(d.action === "masquer" ? 1 : 0, m[1]).run();
          return json({ok: true});
        }
      }
      return fail("Introuvable.", 404, h);
    } catch (err){
      return fail("Erreur du service.", 500, h);
    }
  }
};

const ADMIN_HTML = `<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Modération PhéCompte</title><style>body{font:15px system-ui,sans-serif;margin:0 auto;padding:16px;max-width:1000px;color:#12232e}input,button{font:inherit;padding:8px 10px;border:1px solid #ccd;border-radius:8px}button{cursor:pointer;background:#fff}
.tabs{display:flex;gap:8px;margin:14px 0}.tabs button[aria-pressed=true]{background:#12232e;color:#fff}table{width:100%;border-collapse:collapse}td,th{border-top:1px solid #dde;padding:8px;text-align:left;vertical-align:top;font-size:14px}tr.h{opacity:.45}.m{color:#667}
.r{border:1px solid #dde;border-radius:12px;padding:12px;margin:10px 0}.r.validee{border-color:#2b9a57}.r.refusee{opacity:.55}.b{display:inline-block;font-size:12px;font-weight:700;padding:2px 8px;border-radius:99px;background:#eef}.attente .b{background:#fde9c8}.validee .b{background:#d2f0dc}
ul,ol{margin:6px 0;padding-left:20px}.act{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}</style></head><body>
<h1>Modération PhéCompte</h1><p class="m">Saisissez le mot de passe de modération (secret ADMIN_TOKEN). Il reste dans cet onglet uniquement.</p>
<form id="f"><input type="password" id="t" placeholder="Mot de passe" autocomplete="off"> <button>Afficher</button></form>
<div class="tabs" id="tabs" hidden><button data-v="recettes" aria-pressed="true">Recettes</button><button data-v="trouvailles" aria-pressed="false">Trouvailles</button><button data-v="produits" aria-pressed="false">Catalogue magasins</button><button id="dg" type="button" style="margin-left:auto">Envoyer le récapitulatif maintenant</button></div><p id="dgm" class="m"></p><div id="o"></div>
<script>
let T="",V="recettes";const o=document.getElementById("o");const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const H=()=>({Authorization:"Bearer "+T,"Content-Type":"application/json"});
async function load(){const r=await fetch("/admin/"+V,{headers:H()});if(!r.ok){o.textContent="Mot de passe incorrect.";return;}document.getElementById("tabs").hidden=false;const d=await r.json();
if(V==="produits"){const S={attente:"À vérifier",appliquee:"Appliquée",ignoree:"Ignorée",annulee:"Annulée",validee:"Validée"};const cp=c=>c?["lait","cereales","pdt"].filter(k=>c[k]).join(", ")||"ni lait, ni céréales, ni pomme de terre":"";
o.innerHTML="<h2>Corrections proposées</h2>"+(d.corr.length?d.corr.map(c=>"<div class='r "+(c.statut==="attente"?"attente":"")+"'><span class=b>"+S[c.statut]+"</span> <b>"+esc(c.label||c.pid)+"</b> <span class=m>"+esc(c.created.slice(0,10))+"</span><div>"+(c.prot!=null?"Protéines : <b>"+esc(c.prot)+" g</b> ":"")+(c.kcal!=null?"· kcal : <b>"+esc(c.kcal)+"</b> ":"")+(c.compo?"· composition : "+esc(cp(c.compo)):"")+(c.note?"<br>« "+esc(c.note)+" »":"")+"</div><div class=act>"+(c.statut==="attente"?"<button data-k='prod_corr' data-a='appliquer' data-i='"+c.id+"'>Appliquer</button><button data-k='prod_corr' data-a='ignorer' data-i='"+c.id+"'>Ignorer</button>":c.statut==="appliquee"?"<button data-k='prod_corr' data-a='annuler' data-i='"+c.id+"'>Annuler</button>":"")+"</div></div>").join(""):"<p class=m>Aucune.</p>")+
"<h2>Photos proposées</h2>"+(d.photos.length?d.photos.map(p=>"<div class='r "+(p.statut==="attente"?"attente":"validee")+"'><span class=b>"+S[p.statut]+"</span> <b>"+esc(p.label||p.pid)+"</b><br><img src='"+(p.data||"/photos/"+p.id+".jpg")+"' style='max-width:240px;max-height:240px;border-radius:8px;margin-top:6px'><div class=act>"+(p.statut==="attente"?"<button data-k='prod_photos' data-a='valider' data-i='"+p.id+"'>Valider</button>":"")+"<button data-k='prod_photos' data-a='supprimer' data-i='"+p.id+"'>Supprimer</button></div></div>").join(""):"<p class=m>Aucune.</p>");return;}
if(V==="trouvailles"){if(!d.trouvailles.length){o.innerHTML="<p>Aucune trouvaille pour l'instant.</p>";return;}
o.innerHTML="<table><tr><th>Produit</th><th>Où</th><th>Valeurs</th><th>Avis</th><th></th></tr>"+d.trouvailles.map(x=>"<tr class='"+(x.hidden?"h":"")+"'><td><b>"+esc(x.product)+"</b><br><span class=m>"+esc(x.brand)+" · "+esc(x.type)+"<br>"+esc(x.created.slice(0,10))+"</span></td><td>"+esc(x.ou==="web"?x.url:x.store+", "+x.city)+"</td><td>"+esc(x.prot)+" g prot. · "+esc(x.kcal??"?")+" kcal /100 g"+(x.corrections||[]).map(c=>"<div class=b style='margin-top:6px'>Correction proposée : "+esc(c.prot)+" g"+(c.kcal!=null?" · "+esc(c.kcal)+" kcal":"")+(c.note?" « "+esc(c.note)+" »":"")+" <button data-k='corrections' data-a='appliquer' data-i='"+c.id+"'>Appliquer</button> <button data-k='corrections' data-a='ignorer' data-i='"+c.id+"'>Ignorer</button></div>").join("")+(x.photos||[]).map(ph=>"<div style='margin-top:6px'>"+(ph.statut==="attente"?"<img src='"+ph.data+"' style='max-width:220px;max-height:220px;border-radius:8px;display:block'><span class=b>Photo à vérifier</span> <button data-k='photos' data-a='valider' data-i='"+ph.id+"'>Valider</button> <button data-k='photos' data-a='supprimer' data-i='"+ph.id+"'>Supprimer</button>":"<img src='/photos/"+ph.id+".jpg' style='max-width:90px;max-height:90px;border-radius:8px;vertical-align:middle'> <button data-k='photos' data-a='supprimer' data-i='"+ph.id+"'>Retirer</button>")+"</div>").join("")+"</td><td>vu "+x.seen+" · absent "+x.gone+"</td><td><button data-k='trouvailles' data-a='"+(x.hidden?"afficher":"masquer")+"' data-i='"+x.id+"'>"+(x.hidden?"Réafficher":"Masquer")+"</button> <button data-k='trouvailles' data-a='corriger' data-i='"+x.id+"' data-p='"+esc(x.prot)+"' data-c='"+esc(x.kcal??"")+"' data-n='"+esc(x.product)+"'>Corriger</button> <button data-k='trouvailles' data-a='supprimer' data-i='"+x.id+"'>Supprimer</button></td></tr>").join("")+"</table>";return;}
if(!d.recettes.length){o.innerHTML="<p>Aucune recette proposée pour l'instant.</p>";return;}
const L={attente:"En attente",validee:"Validée",refusee:"Refusée"};
o.innerHTML=d.recettes.map(x=>"<div class='r "+x.statutRecette+"'><span class=b>"+L[x.statutRecette]+"</span> <b>"+esc(x.n)+"</b> <span class=m>"+esc(x.t)+" · "+esc(x.lv)+" · "+esc(x.min)+" min"+(x.p?" · "+esc(x.p)+" pers.":"")+" · envoyée le "+esc(x.created.slice(0,10))+(x.auteur?" par "+esc(x.auteur):"")+"</span>"+
"<div><b>"+esc(x.parts)+" parts</b> ("+esc(x.phe)+" mg de Phé, recalculé par le service)"+(x.kcal?" · "+esc(x.kcal)+" kcal":"")+"</div><ul>"+x.ingDetail.map(i=>"<li>"+esc(i.txt)+" <span class=m>("+esc(i.parts)+" part)</span></li>").join("")+"</ul><ol>"+x.et.map(s=>"<li>"+esc(s)+"</li>").join("")+"</ol>"+
"<div class=act>"+(x.statutRecette!=="validee"?"<button data-k='recettes' data-a='valider' data-i='"+x.id+"'>Valider</button>":"<button data-k='recettes' data-a='attente' data-i='"+x.id+"'>Remettre en attente</button>")+(x.statutRecette!=="refusee"?"<button data-k='recettes' data-a='refuser' data-i='"+x.id+"'>Refuser</button>":"")+"<button data-k='recettes' data-a='supprimer' data-i='"+x.id+"'>Supprimer</button></div></div>").join("");}
document.getElementById("f").onsubmit=e=>{e.preventDefault();T=document.getElementById("t").value;load();};
document.getElementById("tabs").onclick=e=>{const b=e.target.closest("button");if(!b)return;if(b.id==="dg"){document.getElementById("dgm").textContent="Envoi…";fetch("/admin/recapitulatif",{method:"POST",headers:H()}).then(r=>r.json()).then(d=>{document.getElementById("dgm").textContent=d.envoye?"Récapitulatif envoyé à "+d.destinataires+" destinataire(s).":"Non envoyé : "+d.raison;});return;}V=b.dataset.v;document.querySelectorAll("#tabs button").forEach(x=>x.setAttribute("aria-pressed",x===b));load();};
o.onclick=async e=>{const b=e.target.closest("button");if(!b)return;if(b.dataset.a==="supprimer"&&!b.dataset.ok){b.dataset.ok=1;b.textContent="Confirmer";return;}
if(b.dataset.a==="corriger"){const n=prompt("Nom du produit",b.dataset.n);if(n===null)return;const p=prompt("Protéines pour 100 g",b.dataset.p);if(p===null)return;const c=prompt("kcal pour 100 g (vide si inconnu)",b.dataset.c);if(c===null)return;
const num=v=>v.trim()===""?null:Number(v.replace(",","."));const r=await fetch("/admin/trouvailles/"+b.dataset.i,{method:"POST",headers:H(),body:JSON.stringify({action:"modifier",item:{product:n,prot:num(p),kcal:num(c)}})});if(!r.ok){alert((await r.json().catch(()=>({}))).error||"Correction refusée");}load();return;}
await fetch("/admin/"+b.dataset.k+"/"+b.dataset.i,{method:"POST",headers:H(),body:JSON.stringify({action:b.dataset.a})});load();};
</script></body></html>`;
