#!/usr/bin/env python3
"""pse_skok7_001 — sonda danych PSE pod skok cen 7.12.2026.

Krok 1 z 2: tylko pobranie i opis danych (bez wniosków).
Pobiera dla dób 2026-12-02..2026-12-09:
  rce-pln     - rynkowa cena energii (kwadranse)
  crb-rozl    - ceny rozliczeniowe rynku bilansujacego (CEN)
  his-wlk-cal - wielkosci podstawowe KSE (zapotrzebowanie, wiatr, PV, ...)
  pk5l-wp     - plan koordynacyjny (prognozy, rezerwa mocy)
Zapisuje CSV do ./dane_skok7/ i raport kolumn + podstawowe statystyki do pliku txt.

Uzycie: python3 pse_skok7_001.py /sciezka/do/raportu.txt
"""
import csv
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import requests

API = "https://api.raporty.pse.pl/api"
ENDPOINTY = ["rce-pln", "crb-rozl", "his-wlk-cal", "pk5l-wp"]
OD, DO = date(2026, 12, 2), date(2026, 12, 9)
KATALOG = Path("dane_skok7")


def pobierz(endpoint: str, doba: date) -> list[dict]:
    url = f"{API}/{endpoint}"
    params = {"$filter": f"business_date eq '{doba.isoformat()}'"}
    wiersze = []
    while url:
        r = requests.get(url, params=params, timeout=60)
        r.raise_for_status()
        js = r.json()
        wiersze.extend(js.get("value", []))
        url = js.get("nextLink")
        params = None  # nextLink ma juz filtr w sobie
        time.sleep(0.3)
    return wiersze


def liczbowe(wiersze: list[dict]) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for w in wiersze:
        for k, v in w.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.setdefault(k, []).append(float(v))
    return out


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Podaj sciezke raportu .txt")
    raport = Path(sys.argv[1])
    KATALOG.mkdir(exist_ok=True)
    linie = [f"pse_skok7_001 | doby {OD}..{DO}", ""]

    for ep in ENDPOINTY:
        wszystkie: list[dict] = []
        d = OD
        while d <= DO:
            try:
                w = pobierz(ep, d)
            except requests.HTTPError as e:
                linie.append(f"[{ep}] {d}: BLAD HTTP {e.response.status_code}")
                w = []
            wszystkie.extend(w)
            d += timedelta(days=1)

        linie.append(f"=== {ep}: {len(wszystkie)} wierszy ===")
        if not wszystkie:
            linie.append("")
            continue

        kolumny = list(dict.fromkeys(k for w in wszystkie for k in w))
        with open(KATALOG / f"{ep}.csv", "w", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, fieldnames=kolumny)
            wr.writeheader()
            wr.writerows(wszystkie)

        linie.append("kolumny: " + ", ".join(kolumny))
        linie.append("przyklad: " + str(wszystkie[0]))
        for k, vals in liczbowe(wszystkie).items():
            linie.append(f"  {k:<28} min {min(vals):>12.2f}  max {max(vals):>12.2f}  n {len(vals)}")
        linie.append("")

    raport.write_text("\n".join(linie), encoding="utf-8")
    print(f"Raport: {raport}")


if __name__ == "__main__":
    main()
