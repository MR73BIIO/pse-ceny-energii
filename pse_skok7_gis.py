#!/usr/bin/env python3
"""pse_skok7_gis_008 — warstwa GIS jednostek z komunikatow PSE (3.12 i 9.12.2026) + kontrola jakosci.

Dwa niezalezne zrodla wspolrzednych:
  Wikidata (SPARQL)  - elektrownie w PL z P625 (wspolrzedne) i P2109 (moc zainstalowana)
  OpenStreetMap      - Nominatim: wyszukanie po pelnej nazwie (1 zapytanie/s), kandydat = nazwa zawiera klucz
Dopasowanie po kluczu nazwy. Kontrole jakosci:
  Q0 zrodlo OSM niedostepne (Nominatim) - warstwa tylko z Wikidata
  Q1 brak dopasowania w zrodle
  Q2 wiele kandydatow (niejednoznacznosc nazwy) - wybrany pierwszy, reszta w raporcie
  Q3 punkt poza obrysem PL (bbox 14.07-24.15 E, 49.00-54.84 N)
  Q4 odleglosc Wikidata <-> OSM > 2 km
  Q5 brak mocy w Wikidata albo jednostka mocy inna niz MW
  Q6 ubytek z komunikatu (MW) wiekszy niz moc zainstalowana w Wikidata - sprzecznosc zrodel
  Q7 obiekt OSM nie ma ani klasy power/plant, ani tagu plant:output:electricity
  Q8 moc Wikidata vs OSM rozni sie o > 10% (prog ustalony po pierwszym przegladzie danych)

Wynik: gis/jednostki_skok7.geojson (EPSG:4326, wsp. z Wikidata, a gdy brak - z OSM)
       raport txt pod sciezka z argumentu.
Uzycie: python3 pse_skok7_gis_001.py /sciezka/raport.txt
"""
import json
import math
import sys
import time
from pathlib import Path

import requests

UA = {"User-Agent": "MR73BIIO-pse-ceny-energii/0.1 (ruszczak11@gmail.com)"}

# klucz nazwy, pelna nazwa z komunikatu, status, data komunikatu, zrodlo informacji, ubytek MW (jesli podany)
JEDNOSTKI = [
    ("Żerań", "Elektrociepłownia Żerań", "ubytek nieplanowy 488 MW (noc 8/9.12)", "2026-12-09", "Globenergia 9.12.2026", 488),
    ("Siekierki", "Elektrociepłownia Siekierki", "ubytek nieplanowy", "2026-12-09", "Globenergia 9.12.2026", None),
    ("Opole", "Elektrownia Opole", "ubytek nieplanowy", "2026-12-09", "Globenergia 9.12.2026", None),
    ("Bełchatów", "Elektrownia Bełchatów", "postoj planowy (bloki 7 i 14 - 3.12)", "2026-12-03/09", "Globenergia 3.12 i 9.12.2026", None),
    ("Kozienice", "Elektrownia Kozienice", "postoj planowy", "2026-12-09", "Globenergia 9.12.2026", None),
    ("Łagisza", "Elektrownia Łagisza", "postoj planowy", "2026-12-09", "Globenergia 9.12.2026", None),
    ("Turów", "Elektrownia Turów", "remonty biezace bloki 2 i 3, ograniczenie mocy", "2026-12-03", "Globenergia 3.12.2026", None),
]

BBOX = (14.07, 49.00, 24.15, 54.84)
PROG_KM = 2.0

SPARQL = """
SELECT ?item ?label ?coord ?cap ?unitLabel WHERE {
  ?item wdt:P31/wdt:P279* wd:Q159719 ; wdt:P17 wd:Q36 ; wdt:P625 ?coord .
  ?item rdfs:label ?label . FILTER(lang(?label) = "pl")
  OPTIONAL { ?item p:P2109/psv:P2109 [ wikibase:quantityAmount ?cap ; wikibase:quantityUnit ?unit ] .
             ?unit rdfs:label ?unitLabel . FILTER(lang(?unitLabel) = "en") }
}"""

NOMINATIM = "https://nominatim.openstreetmap.org/search"


def wikidata():
    r = requests.get("https://query.wikidata.org/sparql",
                     params={"query": SPARQL, "format": "json"}, headers=UA, timeout=180)
    r.raise_for_status()
    out = {}
    for b in r.json()["results"]["bindings"]:
        qid = b["item"]["value"].rsplit("/", 1)[1]
        lon, lat = b["coord"]["value"].removeprefix("Point(").removesuffix(")").split()
        rec = out.setdefault(qid, {"qid": qid, "nazwa": b["label"]["value"],
                                   "lon": float(lon), "lat": float(lat), "moc": None, "jedn": None})
        if "cap" in b and rec["moc"] is None:
            rec["moc"], rec["jedn"] = float(b["cap"]["value"]), b.get("unitLabel", {}).get("value")
    return list(out.values())


def osm(jednostki, log):
    """Zwraca {klucz: [kandydaci power=plant]} albo None, gdy Nominatim niedostepny."""
    out, bledy = {}, 0
    for j in jednostki:
        klucz, pelna = j[0], j[1]
        try:
            r = requests.get(NOMINATIM, headers=UA, timeout=60,
                             params={"q": pelna, "format": "jsonv2", "countrycodes": "pl",
                                     "limit": 10, "extratags": 1})
            r.raise_for_status()
            wyniki = r.json()
        except (requests.RequestException, ValueError) as e:
            log.append(f"OSM: {pelna} -> {type(e).__name__}")
            bledy += 1
            out[klucz] = []
            time.sleep(1.1)
            continue
        log.append(f"OSM: {pelna} -> wynikow {len(wyniki)}")
        for w in wyniki:
            log.append(f"     {w.get('category')}/{w.get('type')} | {w.get('osm_type')}/{w.get('osm_id')} | "
                       f"{w.get('name')} | {w.get('display_name', '')[:80]}")
        el = [w for w in wyniki
              if klucz.lower() in (w.get("name") or w.get("display_name", "")).lower()]
        out[klucz] = [{"osm_id": f"{w['osm_type']}/{w['osm_id']}",
                       "klasa": f"{w.get('category')}/{w.get('type')}",
                       "nazwa": w.get("name") or w.get("display_name", "").split(",")[0],
                       "lon": float(w["lon"]), "lat": float(w["lat"]),
                       "moc_osm": (w.get("extratags") or {}).get("plant:output:electricity")}
                      for w in el]
        time.sleep(1.1)
    return None if bledy == len(jednostki) else out


def mw(tekst):
    """'795 MW' -> 795.0, '1.2 GW' -> 1200.0; inne -> None."""
    try:
        liczba, *jedn = str(tekst).replace(",", ".").split()
        mnoznik = {"mw": 1, "gw": 1000, "kw": 0.001}.get((jedn[0] if jedn else "mw").lower())
        return float(liczba) * mnoznik if mnoznik else None
    except (ValueError, TypeError):
        return None


def km(a, b):
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dp, dl = p2 - p1, math.radians(b["lon"] - a["lon"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def w_pl(p):
    return BBOX[0] <= p["lon"] <= BBOX[2] and BBOX[1] <= p["lat"] <= BBOX[3]


def kandydaci(zbior, klucz, pelna):
    k, p = klucz.lower(), pelna.lower()
    # kolejnosc: dokladnie nazwa z komunikatu, potem nazwy z "elektr", potem reszta
    traf = [x for x in zbior if k in x["nazwa"].lower()]
    return sorted(traf, key=lambda x: (x["nazwa"].lower() != p, x.get("klasa", "power/plant") != "power/plant",
                                       "elektr" not in x["nazwa"].lower(), x["nazwa"]))


def main():
    if len(sys.argv) != 2:
        sys.exit("Podaj sciezke raportu .txt")
    log = []
    wd = wikidata()
    om = osm(JEDNOSTKI, log)
    osm_brak = om is None
    om = om or {}
    L = [f"pse_skok7_gis_008 | Wikidata: {len(wd)} elektrowni z wsp. | OSM: "
         + ("NIEDOSTEPNE (Q0)" if osm_brak else "Nominatim, kandydaci po nazwie")] + log + [""]
    cechy, licz = [], {"Q0": int(osm_brak), "Q1": 0, "Q2": 0, "Q3": 0, "Q4": 0, "Q5": 0, "Q6": 0, "Q7": 0, "Q8": 0}

    for klucz, pelna, status, data, zrodlo, ubytek in JEDNOSTKI:
        kw, ko = kandydaci(wd, klucz, pelna), kandydaci(om.get(klucz, []), klucz, pelna)
        flagi = []
        w = kw[0] if kw else None
        o = ko[0] if ko else None
        L.append(f"=== {klucz} | {status} | {data}")
        for nazwa_zr, lista in (("Wikidata", kw), ("OSM", ko)):
            if nazwa_zr == "OSM" and osm_brak:
                continue
            if not lista:
                flagi.append(f"Q1 brak w {nazwa_zr}")
            elif len(lista) > 1:
                flagi.append(f"Q2 {len(lista)} kandydatow w {nazwa_zr}")
                for x in lista:
                    L.append(f"   {nazwa_zr} kandydat: {x['nazwa']} ({x.get('qid') or x.get('osm_id')})")
        for nazwa_zr, p in (("Wikidata", w), ("OSM", o)):
            if p and not w_pl(p):
                flagi.append(f"Q3 {nazwa_zr} poza obrysem PL")
        d = round(km(w, o), 2) if (w and o) else None
        if d is not None and d > PROG_KM:
            flagi.append(f"Q4 Wikidata-OSM {d} km")
        if w and (w["moc"] is None or (w["jedn"] or "").lower() not in ("megawatt",)):
            flagi.append(f"Q5 moc Wikidata: {w['moc']} {w['jedn']}")
        if o and o["klasa"] != "power/plant" and not o["moc_osm"]:
            flagi.append(f"Q7 klasa OSM {o['klasa']}, brak tagu mocy")
        moc_o = mw(o["moc_osm"]) if o else None
        if w and w["moc"] and moc_o:
            roz = (moc_o - w["moc"]) / w["moc"] * 100
            if abs(roz) > 10:
                flagi.append(f"Q8 moc WD {w['moc']:.0f} vs OSM {moc_o:.0f} MW ({roz:+.0f}%)")
        if w and ubytek and w["moc"] is not None and ubytek > w["moc"]:
            flagi.append(f"Q6 ubytek {ubytek} MW > moc Wikidata {w['moc']:.0f} MW")
        for fl in flagi:
            licz[fl[:2]] += 1

        geo = w or o
        L.append(f"   Wikidata: {w['nazwa']} {w['qid']} {w['lat']:.5f},{w['lon']:.5f} moc {w['moc']} {w['jedn']}" if w else "   Wikidata: -")
        L.append(f"   OSM:      {o['nazwa']} {o['osm_id']} [{o['klasa']}] {o['lat']:.5f},{o['lon']:.5f} moc {o['moc_osm']}" if o else "   OSM: -")
        L.append(f"   odleglosc WD-OSM: {d} km | flagi: {', '.join(flagi) or 'brak'}")
        L.append("")
        if geo:
            cechy.append({"type": "Feature",
                          "geometry": {"type": "Point", "coordinates": [geo["lon"], geo["lat"]]},
                          "properties": {"klucz": klucz, "nazwa_komunikat": pelna, "status": status, "data": data, "zrodlo_info": zrodlo,
                                         "wsp_zrodlo": "Wikidata" if w else "OSM",
                                         "wd_qid": w and w["qid"], "wd_nazwa": w and w["nazwa"],
                                         "wd_moc": w and w["moc"], "ubytek_mw": ubytek, "wd_jedn": w and w["jedn"],
                                         "osm_id": o and o["osm_id"], "osm_klasa": o and o["klasa"], "osm_nazwa": o and o["nazwa"],
                                         "osm_moc": o and o["moc_osm"], "odl_wd_osm_km": d,
                                         "qa_flagi": "; ".join(flagi)}})

    Path("gis").mkdir(exist_ok=True)
    Path("gis/jednostki_skok7.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": cechy}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    L.append(f"PODSUMOWANIE: jednostek {len(JEDNOSTKI)}, na mapie {len(cechy)} | " +
             " ".join(f"{k}:{v}" for k, v in licz.items()))
    L.append("Wynik: gis/jednostki_skok7.geojson (EPSG:4326)")
    Path(sys.argv[1]).write_text("\n".join(L), encoding="utf-8")
    print(f"Raport: {sys.argv[1]}")


if __name__ == "__main__":
    main()
