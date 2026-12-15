# Idées en attente

## Stock et DLC : scanner la date limite et le numéro de lot (proposé le 4 décembre 2026)

En attente : photo d'une étiquette de boîte AGEPS, pour voir si elle porte un code GS1 DataMatrix.

1. Tout de suite, sans code : le scan de texte du clavier (iPhone « Scanner le texte », Gboard / Google Lens) dans le champ Remarque.
2. Si les boîtes ont un DataMatrix GS1 : le lire avec l'appareil photo (BarcodeDetector sur Android, bibliothèque zxing sur iPhone) et remplir produit (01), DLC (17) et lot (10).
3. Sinon : reconnaissance de caractères sur le téléphone (Tesseract.js, ~3 Mo, hors ligne), avec confirmation obligatoire. Lecture peu fiable sur les impressions jet d'encre.

Écarté : envoyer la photo à un service en ligne (confidentialité, coût).

### Analyse d'un carton et d'un sachet Nutricia/Danone (15 décembre 2026)

- Carton 30 × 36 g : EAN-13 5016533648287 ; sachet : EAN-13 5016533648195 (préfixe 5016533, Nutricia). Absents d'Open Food Facts.
- Les codes carrés sont des DataMatrix simples, pas GS1 (identifiant ]d1) : ils contiennent seulement le numéro imprimé à côté
  (10506110 sur le carton, 10430328 sur le sachet), un code d'emballage du fabricant. Ni DLC ni lot.
- Conséquence : l'EAN peut reconnaître le produit (à associer une fois au produit du catalogue), mais la DLC et le lot
  doivent être lus sur l'impression jet d'encre (saisie, scan de texte du clavier ou reconnaissance de caractères).

### Test de lecture de la date et du lot sur un sachet (15 décembre 2026)

Impression sur le sachet : « 27 12 2027 » (date de durabilité minimale), « 111658876 » (lot, probablement), « 004558 » (code de production, probablement).
Tesseract (moteur possible dans l'appli) : photo entière « 2 2027 / 658876 », zone cadrée « 22027 / 658876 » ou « 131658876 » → inutilisable en l'état.
Piste retenue : scan de texte du clavier (Google Lens, iPhone « Scanner le texte »), qui lit bien ces impressions, + un champ unique
« coller le texte de l'étiquette » dont l'appli extrait la date (JJ MM AAAA) et le lot. Produit reconnu par l'EAN.
