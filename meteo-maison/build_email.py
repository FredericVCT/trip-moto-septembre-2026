#!/usr/bin/env python3
"""Briefing pluie Saint-Cyr-la-Roche.

Usage :
  python3 build_email.py summary    -> calcule meteo-maison/summary.json à partir de raw.json, l'affiche,
                                        et liste les écarts avec sent.json (dernier briefing envoyé)
  python3 build_email.py render     -> meteo-maison/email.html à partir de summary.json + comments.json
  python3 build_email.py mark-sent  -> copie summary.json vers sent.json (après l'envoi du mail)

Vent : `gmed` = médiane, sur les scénarios d'ensemble, de la rafale maximale du jour ; `w60` / `w80` = part des
scénarios avec une rafale >= 60 / >= 80 km/h ; `wdet` = rafale maximale de chaque modèle déterministe (avec l'heure)
et `wdir` = direction du vent (ECMWF) à l'heure de la rafale la plus forte.

Orages : `storm` = part des scénarios d'ensemble dotés du CAPE (énergie convective) où une même heure
combine CAPE >= 800 J/kg et pluie >= 0,5 mm ; `tsm` = modèles déterministes prévoyant de l'orage
(weather_code 95 à 99) avec les heures ; `cape` = CAPE maximal du jour (ECMWF, sinon GFS).

Vol VFR (Brive LFSL) : `vfr` = pour le matin et l'après-midi, part des heures de jour, tous modèles déterministes
confondus, classées VFR (plafond >= 1500 ft et visibilité >= 5 km), VFR spécial (plafond 600 à 1500 ft ou visibilité
1,5 à 5 km) ou IFR (en dessous). Plafond estimé quand les nuages bas couvrent au moins la moitié du ciel : hauteur au-dessus du
terrain où l'humidité du modèle atteint 95 % (niveaux 975 à 850 hPa, interpolation entre deux niveaux), à défaut
400 ft par degré d'écart température / point de rosée ; visibilité du modèle (GFS, UKMO), sinon déduite du temps prévu
(brouillard 500 m, fortes précipitations 3 km, pluie ou neige modérée 4 km). Données `raw.json["vfr"]`, absentes des anciens fichiers (bloc alors omis).

comments.json (rédigé par l'assistant après lecture de `summary`) :
{
  "headline": "synthèse (HTML léger)",
  "agreement": "accord ou désaccord des modèles (HTML léger)",
  "changes": "ce qui a changé depuis le dernier briefing (vide s'il n'y en a pas)",
  "days": {"2026-09-23": ["sun|hot|rain|cloud|wind|storm", "libellé court", "badge 1 à 3 mots"], ...},
  (mood « storm » dès que le risque d'orage est >= 30 % ou que 2 modèles prévoient de l'orage)
  "tips": ["conseil 1", "conseil 2", ...]
}
"""
import json, os, sys, shutil, statistics as st, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
d = json.load(open(os.path.join(HERE, "raw.json")))
# un modèle en erreur côté Open-Meteo ({"error": ...}) est simplement ignoré
MISSING = sorted(f"{g}:{m}" for g in ("det", "ens") for m, v in d[g].items() if "hourly" not in v)
for g in ("det", "ens"): d[g] = {m: v for m, v in d[g].items() if "hourly" in v}
T = d["det"]["ecmwf_ifs025"]["hourly"]["time"]
JOURS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
LAB = {"arome_france": "AROME", "meteofrance_seamless": "Météo-France", "ecmwf_ifs025": "ECMWF", "ecmwf_aifs025_single": "AIFS",
       "icon_seamless": "ICON", "gfs_seamless": "GFS", "ukmo_seamless": "UKMO"}
LAB = {m: lab for m, lab in LAB.items() if m in d["det"]}
MOOD = {"storm": ("⛈️", "#5a6b7c"), "sun": ("☀️", "#f2a516"), "hot": ("🌞", "#e9821b"), "rain": ("🌧️", "#6b7d8f"), "cloud": ("⛅", "#8aa4bd"), "wind": ("💨", "#7a8fa6")}
def pill(txt, p):
    bg, fg = ("#e2f5e6", "#1b7a34") if p < 20 else (("#fff1cf", "#9a6300") if p < 50 else ("#ffe0e0", "#b52323"))
    return f'<span style="display:inline-block;border-radius:20px;padding:2px 9px;font-weight:700;font-size:12px;background-color:{bg};color:{fg};white-space:nowrap">{txt}</span>'
def vent(r):
    g = r.get("gmed") if r.get("gmed") is not None else r["gust"]
    bg, fg = ("#e2f5e6", "#1b7a34") if g < 50 else (("#fff1cf", "#9a6300") if g < 70 else ("#ffe0e0", "#b52323"))
    txt = f'<span style="display:inline-block;border-radius:20px;padding:2px 9px;font-weight:700;font-size:12px;background-color:{bg};color:{fg};white-space:nowrap">{"💨 " if g >= 50 else ""}{g:.0f} km/h</span>'
    extra = []
    if r.get("wdir"): extra.append(r["wdir"])
    if (r.get("w60") or 0) >= 5: extra.append(f"≥ 60 : {r['w60']} %")
    if (r.get("w80") or 0) >= 5: extra.append(f"≥ 80 : {r['w80']} %")
    if extra: txt += f'<div style="font-size:10.5px;color:#5a6b7c">{" · ".join(extra)}</div>'
    return txt
def wline(r):
    if not r.get("wdet") or (r.get("gmed") or r["gust"]) < 45: return ""
    return '<div style="color:#5a6b7c">💨 rafales : ' + " · ".join(r["wdet"]) + " km/h</div>"
def orage(r):
    p = r.get("storm")
    if p is None and not r.get("tsm"): return '<span style="color:#8a99a8">n.d.</span>'
    p = p or 0
    if r.get("tsm"): p = max(p, 20)  # au moins « à surveiller » si un modèle prévoit de l'orage
    return pill(("⚡ " if p >= 20 else "") + str(p) + " %", p)
VFRSRC = {m: v for m, v in d.get("vfr", {}).items() if isinstance(v, dict) and "hourly" in v}
VFRLAB = {"vfr": "VFR probable", "svfr": "VFR spécial", "ifr": "IFR"}
def vfr_verdict(v):
    return "vfr" if v["vfr"] >= 60 else ("ifr" if v["ifr"] >= 50 else "svfr")
VFRLEV = (975, 950, 925, 900, 850)
def vfr_ceiling(h, i, elev, tt, td):
    """plafond estimé en ft au-dessus du terrain, None si pas de couche saturée sous 850 hPa"""
    lv = []
    for l in VFRLEV:
        rh, z = (h.get(f"relative_humidity_{l}hPa") or [None] * (i + 1))[i], (h.get(f"geopotential_height_{l}hPa") or [None] * (i + 1))[i]
        if rh is not None and z is not None and (z - elev) * 3.28 > 100: lv.append(((z - elev) * 3.28, rh))
    if not lv: return max(0, tt - td) * 400
    lv.sort()
    for j, (z, rh) in enumerate(lv):
        if rh >= 95:
            if j == 0: return z
            z0, r0 = lv[j - 1]
            return z0 + (95 - r0) / (rh - r0) * (z - z0)
    return None
def vfr_day(day):
    res = {}
    for name, (a, b) in (("matin", (0, 13)), ("aprem", (13, 24))):
        cats, mods = [], set()
        for m in LAB:
            h = VFRSRC.get(m, {}).get("hourly")
            if not h: continue
            elev = VFRSRC[m].get("elevation") or 310
            n = len(h["time"]); g = lambda k: h.get(k) or [None] * n
            for i, t in enumerate(h["time"]):
                if t[:10] != day or not a <= int(t[11:13]) < b or not g("is_day")[i]: continue
                low, tt, td, vis, wc = g("cloud_cover_low")[i], g("temperature_2m")[i], g("dew_point_2m")[i], g("visibility")[i], g("weather_code")[i]
                if low is None or tt is None or td is None: continue
                ceil = vfr_ceiling(h, i, elev, tt, td) if low >= 50 else None
                if vis is None: vis = 500 if wc in (45, 48) else (3000 if wc in (65, 67, 75, 82, 86, 95, 96, 99) else (4000 if wc in (63, 73, 81) else 99999))
                cats.append("ifr" if (ceil is not None and ceil < 600) or vis < 1500 else ("svfr" if (ceil is not None and ceil < 1500) or vis < 5000 else "vfr"))
                mods.add(m)
        if len(mods) >= 2:
            res[name] = {k: round(100 * cats.count(k) / len(cats)) for k in ("vfr", "svfr", "ifr")}
            res[name]["n"] = len(mods)
    return res
def vfr_cell(v):
    if not v: return '<span style="color:#8a99a8">n.d.</span>'
    k = vfr_verdict(v)
    bg, fg = {"vfr": ("#e2f5e6", "#1b7a34"), "svfr": ("#fff1cf", "#9a6300"), "ifr": ("#ffe0e0", "#b52323")}[k]
    return (f'<span style="display:inline-block;border-radius:20px;padding:2px 9px;font-weight:700;font-size:12px;background-color:{bg};color:{fg};white-space:nowrap">{VFRLAB[k]}</span>'
            f'<div style="font-size:10.5px;color:#5a6b7c">VFR {v["vfr"]} % · spécial {v["svfr"]} % · IFR {v["ifr"]} %</div>')
def daysum(arr, day, a=0, b=24):
    v = [x for t, x in zip(T, arr) if t[:10] == day and a <= int(t[11:13]) < b and x is not None]
    return sum(v) if len(v) == b - a else None
def compute():
    rows = []
    today = datetime.datetime.strptime(issued_local(), "%d/%m/%Y %H:%M").date().isoformat()
    for day in sorted(set(t[:10] for t in T)):
        if day <= today: continue  # le briefing du soir commence à demain
        tots, blocks, stm, gmax = [], {n: [] for n in ("nuit", "matin", "après-midi", "soir")}, [], []
        for m, v in d["ens"].items():
            h = v["hourly"]
            for k in h:
                if not k.startswith("precipitation") or m == "meteofrance_arpege_world": continue
                s = daysum(h[k], day)
                if s is not None: tots.append(s)
                gk = k.replace("precipitation", "wind_gusts_10m")
                if gk in h:
                    gv = [x for t, x in zip(T, h[gk]) if t[:10] == day and x is not None]
                    if len(gv) >= 20: gmax.append(max(gv))
                ck = k.replace("precipitation", "cape")
                if ck in h:
                    pairs = [(p, c) for t, p, c in zip(T, h[k], h[ck]) if t[:10] == day and p is not None and c is not None]
                    if len(pairs) >= 20: stm.append(any(p >= .5 and c >= 800 for p, c in pairs))
                for (a, b), n in zip(((0, 6), (6, 12), (12, 18), (18, 24)), blocks):
                    s = daysum(h[k], day, a, b)
                    if s is not None: blocks[n].append(s)
        if not tots: continue
        p1 = round(100 * sum(x >= 1 for x in tots) / len(tots)); s = sorted(tots)
        med, p90 = st.median(tots), s[int(.9 * (len(s) - 1))]
        bl = {n: round(100 * sum(x >= .5 for x in v) / len(v)) for n, v in blocks.items() if v}
        det = []
        for m, lab in LAB.items():
            x = daysum(d["det"][m]["hourly"]["precipitation"], day)
            if x is not None: det.append(f"{lab} {x:.1f}".replace(".", ","))
        tsm = []
        for m, lab in LAB.items():
            hm = d["det"][m]["hourly"]
            hrs = [int(t[11:13]) for t, w in zip(T, hm.get("weather_code", [])) if t[:10] == day and w is not None and w >= 95]
            if hrs: tsm.append(f"{lab} {min(hrs)}h-{max(hrs) + 1}h")
        cape = None
        for m in ("ecmwf_ifs025", "gfs_seamless"):
            cv = [x for t, x in zip(T, d["det"].get(m, {}).get("hourly", {}).get("cape", [])) if t[:10] == day and x is not None]
            if cv: cape = round(max(cv)); break
        storm = round(100 * sum(stm) / len(stm)) if stm else None
        wdet = []
        for m, lab in LAB.items():
            hm = d["det"][m]["hourly"]
            gv = [(x, int(t[11:13])) for t, x in zip(T, hm.get("wind_gusts_10m", [])) if t[:10] == day and x is not None]
            if gv:
                x, hr = max(gv)
                wdet.append(f"{lab} {x:.0f} ({hr}h)")
        he = d["det"]["ecmwf_ifs025"]["hourly"]
        gv = [(x, i) for i, (t, x) in enumerate(zip(T, he.get("wind_gusts_10m", []))) if t[:10] == day and x is not None]
        wdir = None
        if gv and he.get("wind_direction_10m"):
            dg = he["wind_direction_10m"][max(gv)[1]]
            if dg is not None: wdir = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"][int((dg + 22.5) // 45) % 8]
        gmed = round(st.median(gmax)) if gmax else None
        w60 = round(100 * sum(x >= 60 for x in gmax) / len(gmax)) if gmax else None
        w80 = round(100 * sum(x >= 80 for x in gmax) / len(gmax)) if gmax else None
        h = d["det"]["ecmwf_ifs025"]["hourly"]
        tt = [x for t, x in zip(T, h["temperature_2m"]) if t[:10] == day]
        g = max(x for t, x in zip(T, h["wind_gusts_10m"]) if t[:10] == day and x is not None)
        rows.append(dict(day=day, p1=p1, med=round(med, 1), p90=round(p90, 1), bl=bl, det=det, tmin=round(min(tt)), tmax=round(max(tt)), gust=round(g), n=len(tots), storm=storm, tsm=tsm, cape=cape, gmed=gmed, w60=w60, w80=w80, wdet=wdet, wdir=wdir, vfr=vfr_day(day)))
    return rows

def render():
    summ = json.load(open(os.path.join(HERE, "summary.json")))
    com = json.load(open(os.path.join(HERE, "comments.json")))
    rows, C = summ["rows"], com["days"]
    f = lambda x: f"{x:.1f}".replace(".", ",")
    H = []
    # jamais de texte blanc sur fond coloré : un client mail en thème sombre (Mail d'Apple) retire les fonds et le texte disparaît
    # toujours background-color, jamais background : l'envoi par le connecteur Gmail supprime la forme courte (constaté le 19/12/2026),
    # ainsi que les balises head, meta et style
    # fond blanc et couleurs imposés : sans cela, un client mail en mode sombre noircit le fond et garde le texte foncé
    H.append('<html><head><meta charset="utf-8"><meta name="color-scheme" content="light only"><meta name="supported-color-schemes" content="light only"><style>:root{color-scheme:light only}</style></head><body bgcolor="#ffffff" style="margin:0;padding:0;background-color:#ffffff;color:#1b2733">')
    H.append('<table bgcolor="#ffffff" cellpadding="0" cellspacing="0" width="100%" style="width:100%;background-color:#ffffff"><tr><td bgcolor="#ffffff" style="background-color:#ffffff;padding:10px 8px">')
    H.append('<div style="font-family:-apple-system,\'Helvetica Neue\',Arial,sans-serif;max-width:720px;margin:0 auto;color:#1b2733;background-color:#ffffff;font-size:13.5px">')
    H.append(f'<div style="background-color:#e3edf7;color:#1A3A5C;border:2px solid #1A3A5C;border-radius:14px;padding:14px 18px"><div style="font-size:24px;font-weight:800;color:#1A3A5C">🌧️ Météo maison · Saint-Cyr-la-Roche</div><div style="font-size:13px;margin-top:4px;color:#1b2733">Point du {summ["issued"]} · 10 modèles (AROME, Météo-France, ECMWF IFS et AIFS, ICON, GFS, UKMO) + {rows[0]["n"]} scénarios d\'ensemble</div></div>')
    H.append('<div style="background-color:#eef4fa;color:#1b2733;border-left:5px solid #2f6ea0;border-radius:8px;padding:10px 14px;margin:12px 0;font-size:14px"><b>En résumé :</b> ' + com["headline"] + '</div>')
    if com.get("changes"):
        H.append('<div style="background-color:#fff8e6;color:#1b2733;border-left:5px solid #e9a21b;border-radius:8px;padding:10px 14px;margin:10px 0;font-size:13px"><b>🔄 Ce qui a changé depuis le briefing du ' + summ.get("prev_issued", "précédent") + '</b><div style="margin-top:4px">' + com["changes"] + '</div></div>')
    H.append('<div style="background-color:#eef1f5;color:#1b2733;border-left:5px solid #8aa4bd;border-radius:8px;padding:10px 14px;margin:10px 0;font-size:13px"><b>⚖️ Accord des modèles</b><div style="margin-top:4px">' + com["agreement"] + '</div></div>')
    H.append('<table cellpadding="0" cellspacing="4" style="width:100%;border-collapse:separate;margin:8px 0"><tr>')
    for r in rows[:5]:
        dd = datetime.date.fromisoformat(r["day"]); e, c = MOOD[C[r["day"]][0]]
        H.append(f'<td style="background-color:#f3f6fa;color:#1b2733;border:2px solid {c};border-radius:12px;padding:8px 4px;text-align:center;width:20%"><div style="font-size:26px">{e}</div><div style="font-weight:700;font-size:13px">{JOURS[dd.weekday()]} {dd.day}</div><div style="font-size:11px">{C[r["day"]][2]}</div><div style="font-size:15px;font-weight:800">{r["tmin"]:.0f} → {r["tmax"]:.0f}°</div></td>')
    H.append('</tr><tr>')
    for r in rows[5:]:
        dd = datetime.date.fromisoformat(r["day"]); e, c = MOOD[C[r["day"]][0]]
        H.append(f'<td style="background-color:#f3f6fa;color:#1b2733;border:2px solid {c};border-radius:12px;padding:8px 4px;text-align:center;width:20%"><div style="font-size:26px">{e}</div><div style="font-weight:700;font-size:13px">{JOURS[dd.weekday()]} {dd.day}</div><div style="font-size:11px">{C[r["day"]][2]}</div><div style="font-size:15px;font-weight:800">{r["tmin"]:.0f} → {r["tmax"]:.0f}°</div></td>')
    H.append('</tr></table>')
    th = 'style="font-size:11px;color:#5a6b7c;padding:6px 4px 2px"'
    H.append(f'<div style="border:2px solid #dde5ee;border-radius:14px;margin:10px 0;overflow:hidden;background-color:#ffffff;color:#1b2733"><div style="background-color:#e3edf7;color:#1A3A5C;border-bottom:3px solid #1A3A5C;padding:9px 14px;font-weight:800;font-size:15px">📅 Jour par jour</div><table cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse"><tr><th style="text-align:left;font-size:11px;color:#5a6b7c;padding:6px 10px 2px">JOUR</th><th {th}>🌡️ TEMP.</th><th {th}>🌧️ RISQUE ≥ 1 mm</th><th {th}>CUMUL</th><th {th}>⚡ ORAGE</th><th {th}>💨 RAFALES</th></tr>')
    td = 'style="padding:6px 4px;border-top:1px solid #eef2f6;text-align:center;white-space:nowrap;color:#1b2733"'
    for r in rows:
        dd = datetime.date.fromisoformat(r["day"])
        cum = "0 mm" if r["p90"] < .2 else f'{f(r["med"])} mm <span style="font-size:11px;color:#5a6b7c">(jusqu\'à {r["p90"]:.0f})</span>'
        H.append(f'<tr><td style="padding:6px 10px;border-top:1px solid #eef2f6;color:#1b2733"><b>{JOURS[dd.weekday()]} {dd.day:02d}/{dd.month:02d}</b><div style="font-size:11.5px;color:#5a6b7c">{C[r["day"]][1]}</div></td><td {td}><b>{r["tmin"]:.0f} à {r["tmax"]:.0f}°</b></td><td {td}>{pill(str(r["p1"]) + " %", r["p1"])}</td><td {td}>{cum}</td><td {td}>{orage(r)}</td><td {td}>{vent(r)}</td></tr>')
    H.append('</table><div style="font-size:11px;color:#5a6b7c;padding:6px 10px 8px">Risque : part des scénarios d\'ensemble (ECMWF, AIFS, ICON, GFS) qui donnent au moins 1 mm dans la journée. Cumul : valeur médiane, et entre parenthèses le cumul atteint dans les 10 % de scénarios les plus pluvieux. Orage : part des scénarios où une même heure combine forte énergie convective (CAPE ≥ 800 J/kg) et pluie, relevée à 20 % au moins si un modèle prévoit explicitement de l\'orage. Rafales : rafale maximale du jour (médiane des scénarios), avec la direction du vent et la part des scénarios dépassant 60 et 80 km/h.</div></div>')
    vr = [r for r in rows[:5] if r.get("vfr")]
    if vr:
        H.append(f'<div style="border:2px solid #dde5ee;border-radius:14px;margin:10px 0;overflow:hidden;background-color:#ffffff;color:#1b2733"><div style="background-color:#e3edf7;color:#1A3A5C;border-bottom:3px solid #4A9ED6;padding:9px 14px;font-weight:800;font-size:15px">✈️ Vol VFR à Brive (LFSL)</div><table cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse"><tr><th style="text-align:left;font-size:11px;color:#5a6b7c;padding:6px 10px 2px">JOUR</th><th {th}>MATIN</th><th {th}>APRÈS-MIDI</th></tr>')
        for r in vr:
            dd = datetime.date.fromisoformat(r["day"])
            H.append(f'<tr><td style="padding:6px 10px;border-top:1px solid #eef2f6;font-weight:600;color:#1b2733">{JOURS[dd.weekday()]} {dd.day:02d}/{dd.month:02d}</td><td {td}>{vfr_cell(r["vfr"].get("matin"))}</td><td {td}>{vfr_cell(r["vfr"].get("aprem"))}</td></tr>')
        H.append('</table><div style="font-size:11px;color:#5a6b7c;padding:6px 10px 8px">Part des heures de jour, tous modèles confondus, en VFR (plafond ≥ 1500 ft et visibilité ≥ 5 km), VFR spécial (plafond 600 à 1500 ft ou visibilité 1,5 à 5 km) ou IFR (en dessous). Plafond estimé à partir des nuages bas et de l\'humidité des modèles par niveau : ordre de grandeur, non officiel. Avant tout vol : TAF, METAR et TEMSI sur SOFIA-Briefing ou Aeroweb.</div></div>')
    H.append('<div style="border:2px solid #dde5ee;border-radius:14px;margin:10px 0;overflow:hidden;background-color:#ffffff;color:#1b2733"><div style="background-color:#e3edf7;color:#1A3A5C;border-bottom:3px solid #6b7d8f;padding:9px 14px;font-weight:800;font-size:15px">⏰ Quand pleut-il ? Risque d\'au moins 0,5 mm par tranche de 6 h</div><table cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse">')
    H.append(f'<tr><th style="text-align:left;font-size:11px;color:#5a6b7c;padding:6px 10px 2px">JOUR</th><th {th}>NUIT 0-6h</th><th {th}>MATIN 6-12h</th><th {th}>APRÈS-MIDI 12-18h</th><th {th}>SOIR 18-24h</th></tr>')
    for r in rows[:7]:
        dd = datetime.date.fromisoformat(r["day"])
        H.append(f'<tr><td style="padding:6px 10px;border-top:1px solid #eef2f6;font-weight:600;color:#1b2733">{JOURS[dd.weekday()]} {dd.day:02d}/{dd.month:02d}</td>' + "".join(f'<td {td}>{pill(str(v) + " %", v)}</td>' for v in r["bl"].values()) + "</tr>")
    H.append('</table></div>')
    H.append('<div style="border:2px solid #dde5ee;border-radius:14px;margin:10px 0;overflow:hidden;background-color:#ffffff;color:#1b2733"><div style="background-color:#e3edf7;color:#1A3A5C;border-bottom:3px solid #8aa4bd;padding:9px 14px;font-weight:800;font-size:15px">🔬 Détail des modèles (cumul du jour en mm, rafales si vent notable)</div><table cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse">')
    for r in [x for x in rows if x["p90"] >= .2 or x.get("tsm") or (x.get("gmed") or x["gust"]) >= 45]:
        dd = datetime.date.fromisoformat(r["day"])
        H.append(f'<tr><td style="padding:5px 10px;border-top:1px solid #eef2f6;font-weight:600;white-space:nowrap;color:#1b2733">{JOURS[dd.weekday()]} {dd.day:02d}</td><td style="padding:5px 10px;border-top:1px solid #eef2f6;font-size:12px;color:#1b2733">{" · ".join(r["det"])}{(" · <b>⚡ orage : " + ", ".join(r["tsm"]) + "</b>") if r.get("tsm") else ""}{wline(r)}</td></tr>')
    H.append('</table><div style="font-size:11px;color:#5a6b7c;padding:6px 10px 8px">AROME couvre 2 jours, Météo-France 4, ICON et UKMO 7, ECMWF et GFS 10.</div></div>')
    H.append('<div style="background-color:#eef7ee;color:#1b2733;border-left:5px solid #1b7a34;border-radius:8px;padding:10px 14px;margin:10px 0;font-size:13px"><b>🧰 Conseils pratiques</b><ul style="margin:6px 0 0 18px;padding:0">' + "".join(f"<li>{t}</li>" for t in com["tips"]) + '</ul></div>')
    H.append('<div style="font-size:11px;color:#8a99a8;text-align:center;margin:14px 0 4px">Données Open-Meteo · analyse Claude Code · <a href="https://github.com/FredericVCT/trip-moto-septembre-2026/tree/claude/precipitation-forecast-analysis-dctml0/meteo-maison" style="color:#8a99a8">sources et scripts</a></div></div>')
    H.append('</td></tr></table></body></html>')
    open(os.path.join(HERE, "email.html"), "w").write("\n".join(H))
    print("email.html écrit")

def issued_local():
    u = datetime.datetime.strptime(d["issued_utc"], "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return u.astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return (u + datetime.timedelta(hours=2)).strftime("%d/%m/%Y %H:%M")

def summary():
    rows = compute()
    out = {"issued": issued_local(), "rows": rows}
    ps = os.path.join(HERE, "sent.json")
    print(f"Données émises le {out['issued']} (heure de Paris)")
    if MISSING: print("Modèles en erreur, ignorés : " + ", ".join(MISSING))
    print("jour        T°      P>=1mm  médiane  p90   rafales  orage  CAPE | rafales méd/≥60/≥80 dir | nuit/matin/aprem/soir (P>=0,5mm)  | modèles (mm) | orage prévu par")
    for r in rows:
        print(f"{r['day']}  {r['tmin']:>2}/{r['tmax']:<2}°  {r['p1']:>4} %  {r['med']:>5}   {r['p90']:>5}  {r['gust']:>3} km/h  {(str(r.get('storm')) + ' %') if r.get('storm') is not None else 'n.d.':>5}  {r.get('cape') if r.get('cape') is not None else '-':>4} | {'-' if r.get('gmed') is None else r['gmed']}/{'-' if r.get('w60') is None else r['w60']}%/{'-' if r.get('w80') is None else r['w80']}% {r.get('wdir') or ''} | " + "/".join(str(v) for v in r['bl'].values()) + " | " + " · ".join(r['det']) + " | " + (", ".join(r.get('tsm') or []) or "aucun") + " | rafales " + " · ".join(r.get('wdet') or []))
    fv = lambda v: "n.d." if not v else f"{VFRLAB[vfr_verdict(v)]} (VFR {v['vfr']} %, spécial {v['svfr']} %, IFR {v['ifr']} %, {v['n']} modèles)"
    if any(r.get("vfr") for r in rows):
        print("\nVol VFR à Brive LFSL (heures de jour, plafond estimé) :")
        for r in rows[:5]:
            if r.get("vfr"): print(f"  {r['day']}  matin : {fv(r['vfr'].get('matin'))} | après-midi : {fv(r['vfr'].get('aprem'))}")
    else:
        print("\nVol VFR : données absentes de raw.json (bloc omis du mail).")
    if os.path.exists(ps):
        old = json.load(open(ps)); out["prev_issued"] = old["issued"]
        orow = {r["day"]: r for r in old["rows"]}
        lines = []
        for r in rows:
            o = orow.get(r["day"])
            if not o: continue
            parts = []
            if abs(r["p1"] - o["p1"]) >= 20: parts.append(f"risque {o['p1']} % → {r['p1']} %")
            if abs(r["med"] - o["med"]) >= 2 or abs(r["p90"] - o["p90"]) >= 5: parts.append(f"cumul {o['med']} (p90 {o['p90']}) → {r['med']} (p90 {r['p90']}) mm")
            if r.get("storm") is not None and o.get("storm") is not None and abs(r["storm"] - o["storm"]) >= 20: parts.append(f"orage {o['storm']} % → {r['storm']} %")
            if bool(r.get("tsm")) != bool(o.get("tsm")): parts.append("orage prévu par " + (", ".join(r["tsm"]) if r.get("tsm") else "plus aucun modèle"))
            if r.get("gmed") is not None and o.get("gmed") is not None and abs(r["gmed"] - o["gmed"]) >= 15: parts.append(f"rafales {o['gmed']} → {r['gmed']} km/h")
            if r.get("w60") is not None and o.get("w60") is not None and abs(r["w60"] - o["w60"]) >= 20: parts.append(f"vent fort ≥ 60 km/h {o['w60']} % → {r['w60']} %")
            if abs(r["tmax"] - o["tmax"]) >= 3: parts.append(f"T max {o['tmax']} → {r['tmax']}°")
            for k, lab in (("matin", "matin"), ("aprem", "après-midi")):
                a, b = (o.get("vfr") or {}).get(k), (r.get("vfr") or {}).get(k)
                if a and b and vfr_verdict(a) != vfr_verdict(b): parts.append(f"vol VFR {lab} : {VFRLAB[vfr_verdict(a)]} → {VFRLAB[vfr_verdict(b)]}")
            if parts: lines.append(f"{r['day']} : " + " ; ".join(parts))
        out["changes"] = lines
        print(f"\nÉcarts depuis le briefing du {old['issued']} (seuils : 20 pts de pluie, d'orage ou de vent fort, 2 mm, 15 km/h de rafales, 3°) :")
        print("\n".join("  - " + l for l in lines) if lines else "  aucun écart notable")
    else:
        print("\nPas de briefing précédent (sent.json absent).")
    json.dump(out, open(os.path.join(HERE, "summary.json"), "w"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "summary"
    if cmd == "summary": summary()
    elif cmd == "render": render()
    elif cmd == "mark-sent":
        shutil.copy(os.path.join(HERE, "summary.json"), os.path.join(HERE, "sent.json")); print("sent.json mis à jour")
