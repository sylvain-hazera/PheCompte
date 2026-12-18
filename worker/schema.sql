-- Base D1 du service PhéCompte (idempotent : rejouée à chaque déploiement)
CREATE TABLE IF NOT EXISTS trouvailles (
  id TEXT PRIMARY KEY,
  created TEXT NOT NULL,
  product TEXT NOT NULL,
  brand TEXT,
  type TEXT,
  ean TEXT,
  weight_g REAL,
  prot REAL NOT NULL,
  kcal REAL,
  ou TEXT NOT NULL,          -- 'magasin' | 'web'
  store TEXT,
  city TEXT,
  cp TEXT,
  url TEXT,
  price REAL,
  note TEXT,
  seen INTEGER NOT NULL DEFAULT 1,
  gone INTEGER NOT NULL DEFAULT 0,
  last_seen TEXT NOT NULL,
  hidden INTEGER NOT NULL DEFAULT 0,
  ip_hash TEXT
);
CREATE INDEX IF NOT EXISTS trouvailles_recent ON trouvailles (hidden, last_seen);
-- un avis (« vu » / « plus disponible ») par appareil, par trouvaille et par jour
CREATE TABLE IF NOT EXISTS avis (find_id TEXT NOT NULL, ip_hash TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY (find_id, ip_hash, day));
-- quotas anti-abus par appareil et par jour (empreinte non réversible, change chaque jour)
CREATE TABLE IF NOT EXISTS quotas (ip_hash TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (ip_hash, day, kind));
-- recettes proposées par les familles (statut : attente | validee | refusee)
CREATE TABLE IF NOT EXISTS recettes (
  id TEXT PRIMARY KEY,
  created TEXT NOT NULL,
  statut TEXT NOT NULL DEFAULT 'attente',
  moderated TEXT,
  n TEXT NOT NULL,
  recette TEXT NOT NULL,   -- recette prête pour l'application (JSON, Phé recalculée par le service)
  payload TEXT NOT NULL,   -- données envoyées (JSON)
  ip_hash TEXT
);
CREATE INDEX IF NOT EXISTS recettes_statut ON recettes (statut, created);
-- réglages internes (ex. date du dernier récapitulatif envoyé)
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);

-- empreinte du jeton qui permet à l'appareil auteur de modifier sa trouvaille
CREATE TABLE IF NOT EXISTS edits (find_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL);
-- composition déclarée par la famille (aide au choix du calcul des parts)
CREATE TABLE IF NOT EXISTS compo (find_id TEXT PRIMARY KEY, lait INTEGER NOT NULL DEFAULT 0, cereales INTEGER NOT NULL DEFAULT 0, pdt INTEGER NOT NULL DEFAULT 0, pdt_seule INTEGER NOT NULL DEFAULT 0);
-- corrections de valeurs proposées par les familles (statut : attente | appliquee | ignoree)
CREATE TABLE IF NOT EXISTS corrections (id TEXT PRIMARY KEY, find_id TEXT NOT NULL, created TEXT NOT NULL, prot REAL NOT NULL, kcal REAL, note TEXT, statut TEXT NOT NULL DEFAULT 'attente', ip_hash TEXT);
-- photos de l'emballage d'une trouvaille (JPEG réduit sur le téléphone, sans métadonnées ; statut : attente | validee)
CREATE TABLE IF NOT EXISTS photos (id TEXT PRIMARY KEY, find_id TEXT NOT NULL, created TEXT NOT NULL, statut TEXT NOT NULL DEFAULT 'attente', data TEXT NOT NULL, ip_hash TEXT);
CREATE INDEX IF NOT EXISTS photos_find ON photos (find_id, statut);
-- catalogue grande distribution (page produits.html) : corrections et photos proposées sans compte, appliquées après vérification
CREATE TABLE IF NOT EXISTS prod_corr (id TEXT PRIMARY KEY, pid TEXT NOT NULL, label TEXT, created TEXT NOT NULL, prot REAL, kcal REAL, compo TEXT, note TEXT, statut TEXT NOT NULL DEFAULT 'attente', ip_hash TEXT);
CREATE INDEX IF NOT EXISTS prod_corr_statut ON prod_corr (statut, created);
CREATE TABLE IF NOT EXISTS prod_photos (id TEXT PRIMARY KEY, pid TEXT NOT NULL, label TEXT, created TEXT NOT NULL, statut TEXT NOT NULL DEFAULT 'attente', data TEXT NOT NULL, ip_hash TEXT);
CREATE INDEX IF NOT EXISTS prod_photos_pid ON prod_photos (pid, statut);
