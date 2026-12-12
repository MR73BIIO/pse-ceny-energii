#!/usr/bin/env python3
"""pse_skok7_002 — testy skoku cen 7.12.2026 na danych z ./dane_skok7/ (z pse_skok7_001).

Progi ustalone PRZED pomiarem:
  T1  OZE ponizej prognozy: niedobor (prognoza wi+pv - wykonanie wi+pv) >= 500 MW
      w >= 6 z 10 najdrozszych kwadransow 7.12 (osobno wg RCE i wg CEN).
  T2  jak daleko PL byla od 15 000 EUR/MWh: max CEN i max cena aFRR w gore 7.12, w EUR.
  T3  7.12 vs pozostale doby 2-9.12: ceny, zapas mocy, bledy prognozy OZE i popytu.

Prognoza = wersja pk5l-wp zwrocona przez API (godzinowa), wykonanie = his-wlk-cal (kwadranse).
Kwadrans laczony z godzina prognozy po business_date + godzinie z kolumny period.

Uzycie: python3 pse_skok7_002.py --kurs <EUR/PLN z NBP na 7.12> /sciezka/raport.txt
"""
import argparse
import csv
from pathlib import Path
from statistics import mean

KAT = Path("dane_skok7")
DZIEN = "2026-12-07"
PROG_MW, PROG_N, TOP = 500.0, 6, 10


def wczytaj(nazwa):
    with open(KAT / f"{nazwa}.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(v):
    return float(v) if v not in ("", None, "None") else None


def godz(period):
    return int(period.split(":")[0].split(" ")[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kurs", type=float, required=True, help="EUR/PLN, tabela A NBP")
    ap.add_argument("raport")
    a = ap.parse_args()

    rce = {(r["business_date"], r["period"]): num(r["rce_pln"]) for r in wczytaj("rce-pln")}
    crb = {(r["business_date"], r["period"]): r for r in wczytaj("crb-rozl")}
    his = {(r["business_date"], r["period"]): r for r in wczytaj("his-wlk-cal")}
    pk = {(r["business_date"], godz(r["period"])): r for r in wczytaj("pk5l-wp")}

    kw = []  # jeden rekord na kwadrans
    for (bd, per), cena in rce.items():
        h, c, p = his.get((bd, per)), crb.get((bd, per)), pk.get((bd, godz(per)))
        if not (h and c and p):
            continue
        oze = num(h["wi"]) + num(h["pv"])
        oze_f = num(p["fcst_wi_tot_gen"]) + num(p["fcst_pv_tot_gen"])
        kw.append({
            "bd": bd, "per": per, "rce": cena,
            "cen": num(c["cen_cost"]), "afrrg": num(c["ceb_sr_afrrg_cost"]),
            "niedobor_oze": oze_f - oze,
            "blad_popytu": num(h["demand"]) - num(p["grid_demand_fcst"]),
            "zapas": num(p["surplus_cap_avail_tso"]),
        })

    L = [f"pse_skok7_002 | kurs EUR/PLN {a.kurs} | polaczonych kwadransow: {len(kw)}", ""]
    d7 = [k for k in kw if k["bd"] == DZIEN]

    # T1
    L.append(f"=== T1: niedobor OZE vs prognoza w TOP{TOP} kwadransach {DZIEN} (prog {PROG_MW:.0f} MW, {PROG_N}/{TOP}) ===")
    for klucz in ("rce", "cen"):
        top = sorted(d7, key=lambda k: k[klucz] or 0, reverse=True)[:TOP]
        n = sum(1 for k in top if k["niedobor_oze"] >= PROG_MW)
        L.append(f"-- wg {klucz.upper()}: spelnia {n}/{TOP} -> {'TAK' if n >= PROG_N else 'NIE'}")
        L.append(f"   {'kwadrans':<15}{'RCE zl':>9}{'CEN zl':>9}{'niedob.OZE MW':>15}{'blad popytu MW':>16}{'zapas MW':>10}")
        for k in top:
            L.append(f"   {k['per']:<15}{k['rce']:>9.0f}{k['cen']:>9.0f}{k['niedobor_oze']:>15.0f}{k['blad_popytu']:>16.0f}{k['zapas']:>10.0f}")
    L.append("")

    # T2
    mc = max(d7, key=lambda k: k["cen"])
    ma = max((k for k in d7 if k["afrrg"] is not None), key=lambda k: k["afrrg"])
    L.append(f"=== T2: maksima {DZIEN} vs 15 000 EUR/MWh (NL) ===")
    L.append(f"max CEN       {mc['cen']:>9.0f} zl = {mc['cen']/a.kurs:>7.0f} EUR  ({mc['per']})  = {mc['cen']/a.kurs/150:.1f}% z 15 000")
    L.append(f"max aFRR gora {ma['afrrg']:>9.0f} zl = {ma['afrrg']/a.kurs:>7.0f} EUR  ({ma['per']})  = {ma['afrrg']/a.kurs/150:.1f}% z 15 000")
    L.append("")

    # T3
    L.append("=== T3: doby 2-9.12 ===")
    L.append(f"{'doba':<12}{'sr RCE':>8}{'max RCE':>9}{'max CEN':>9}{'max aFRRg':>11}{'min zapas':>11}{'sr niedob.OZE':>15}{'sr bl.popytu':>14}")
    for bd in sorted({k["bd"] for k in kw}):
        d = [k for k in kw if k["bd"] == bd]
        af = [k["afrrg"] for k in d if k["afrrg"] is not None]
        L.append(f"{bd:<12}{mean(k['rce'] for k in d):>8.0f}{max(k['rce'] for k in d):>9.0f}"
                 f"{max(k['cen'] for k in d):>9.0f}{(max(af) if af else 0):>11.0f}{min(k['zapas'] for k in d):>11.0f}"
                 f"{mean(k['niedobor_oze'] for k in d):>15.0f}{mean(k['blad_popytu'] for k in d):>14.0f}")
    L.append("")
    L.append("Uwagi: niedobor OZE > 0 = wiatr+PV ponizej prognozy; blad popytu > 0 = popyt powyzej prognozy.")
    L.append("Prognoza to wersja planu dostepna w API teraz, nie koniecznie ta z dnia przed dostawa.")

    Path(a.raport).write_text("\n".join(L), encoding="utf-8")
    print(f"Raport: {a.raport}")


if __name__ == "__main__":
    main()
