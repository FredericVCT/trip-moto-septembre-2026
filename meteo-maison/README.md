# Météo maison, pluie à Saint-Cyr-la-Roche

Chaque soir à 19h (Paris), une routine Claude Code cloud :
1. écrit l'heure dans `meteo-maison/trigger` et pousse sur la branche `claude/precipitation-forecast-analysis-dctml0`, ce qui lance l'action `meteo-maison.yml` (le bac à sable Claude n'a pas accès à Open-Meteo) ;
2. attend le commit « Météo maison : données du ... » qui met à jour `raw.json` (10 modèles déterministes + ensembles ECMWF IFS, ECMWF AIFS, ICON, GFS, avec le CAPE pour le risque d'orage) ;
3. lance `build_email.py summary`, rédige `comments.json`, lance `build_email.py render` ;
4. envoie `email.html` par Gmail à fvincenot@gmail.com, puis `build_email.py mark-sent` et pousse.

- `fetch_pluie.py` : récupération Open-Meteo (exécuté par l'action GitHub).
- `build_email.py` : calcul des probabilités, comparaison avec le dernier briefing (`sent.json`) et rendu du mail. Format de `comments.json` dans l'en-tête du script.

- Orages : colonne ⚡ ORAGE du tableau jour par jour = part des scénarios d'ensemble où une même heure combine CAPE ≥ 800 J/kg et pluie ≥ 0,5 mm, relevée à 20 % au moins si un modèle déterministe prévoit de l'orage (codes 95 à 99, heures indiquées dans le détail des modèles).
- Vent : colonne 💨 RAFALES = rafale maximale du jour (médiane des scénarios d'ensemble), direction du vent (ECMWF) et part des scénarios dépassant 60 et 80 km/h ; le détail des modèles donne la rafale maximale de chacun avec l'heure dès que le vent devient notable (45 km/h et plus).
- Vol VFR (ajout du 18/12/2026) : bloc ✈️ « Vol VFR à Brive (LFSL) », matin et après-midi des 5 prochains jours. Part des heures de jour, tous modèles déterministes confondus, classées VFR (plafond ≥ 1500 ft et visibilité ≥ 5 km), VFR spécial (plafond 600 à 1500 ft ou visibilité 1,5 à 5 km) ou IFR. Verdict : « VFR probable » à partir de 60 % d'heures VFR, « IFR » à partir de 50 % d'heures IFR, « VFR spécial » sinon. Le plafond est estimé (humidité ≥ 95 % par niveau de pression quand les nuages bas couvrent la moitié du ciel), la visibilité vient de GFS et UKMO ou du temps prévu : ordre de grandeur, jamais une base de décision de vol. Données dans `raw.json["vfr"]`.
- Mode sombre : le mail impose un fond blanc et ses couleurs de texte (balises `color-scheme` et fonds explicites), pour rester lisible dans un client mail en thème sombre.
