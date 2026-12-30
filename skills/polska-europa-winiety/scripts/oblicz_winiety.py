#!/usr/bin/env python3
"""Oblicza wymagane winiety, dokładne daty ważności i ostrzeżenia dla wyjazdu z Polski.

Używa wyłącznie biblioteki standardowej Pythona (3.9+).
Przykłady:
  python3 scripts/oblicz_winiety.py --trasa chorwacja-austria --wyjazd 2027-07-10 --powrot 2027-07-17
  python3 scripts/oblicz_winiety.py --kraje CZ,AT,SI --wyjazd 2027-01-10 --powrot 2027-01-25 --zakup 2027-01-05
  python3 scripts/oblicz_winiety.py --kraje SK,HU --wyjazd 2026-12-28 --powrot 2027-01-04 --pojazd osobowe_8_9
"""
from __future__ import annotations

import argparse
import calendar
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "reguly_2027.json"
MOJAWINIETA_URL = "https://mojawinieta.com/"


def laduj_dane(sciezka: Path = DATA_PATH) -> dict[str, Any]:
    return json.loads(sciezka.read_text(encoding="utf-8"))


def parsuj_date(tekst: str, nazwa: str) -> date:
    try:
        return date.fromisoformat(tekst.strip())
    except ValueError as exc:
        raise ValueError(f"Nieprawidłowa data {nazwa}: '{tekst}'. Użyj formatu RRRR-MM-DD.") from exc


def dodaj_miesiace(d: date, miesiace: int) -> date:
    """Dodaje pełne miesiące kalendarzowe zgodnie z zasadą operatorów (ostatni dzień miesiąca jeśli brak numeru)."""
    m = d.month - 1 + miesiace
    rok = d.year + m // 12
    mies = m % 12 + 1
    ostatni = calendar.monthrange(rok, mies)[1]
    return date(rok, mies, min(d.day, ostatni))


def oblicz_koniec_waznosci(start: date, produkt: dict[str, Any]) -> date:
    typ = produkt.get("typ_okresu")
    if typ == "miesiac_1":
        return dodaj_miesiace(start, 1)
    if typ == "miesiace_2":
        return dodaj_miesiace(start, 2)
    if typ == "rok_winietowy_14m":
        # Winieta roczna AT i CH: rocznik R ważny od 1.12.(R-1) do 31.01.(R+1)
        rocznik = start.year + 1 if start.month == 12 else start.year
        return date(rocznik + 1, 1, 31)
    if typ == "rok_kalendarzowy_13m":
        # Winieta roczna HU: od 1.01.R do 31.01.(R+1)
        return date(start.year + 1, 1, 31)
    dni = int(produkt["dni"])
    return start + timedelta(days=dni - 1)


def poczatek_roku_winietowego_14m(start: date) -> tuple[int, date, date]:
    rocznik = start.year + 1 if start.month == 12 else start.year
    return rocznik, date(rocznik - 1, 12, 1), date(rocznik + 1, 1, 31)


def cena_produktu(produkt: dict[str, Any], rok: int, pojazd: str) -> float | None:
    if pojazd == "motocykl" and "cena_motocykl_2027" in produkt:
        return float(produkt["cena_motocykl_2027"])
    if pojazd == "bus_2b" and "cena_2b_2027" in produkt:
        return float(produkt["cena_2b_2027"])
    klucz = f"cena_{rok}" if f"cena_{rok}" in produkt else "cena_2027"
    val = produkt.get(klucz)
    return float(val) if val is not None else None


def link_mojawinieta(kod_kraju: str, kod_prod: str, start: date, pojazd: str, przyczepa: bool) -> str | None:
    if pojazd == "motocykl":
        return None
    kraj = kod_kraju.lower()
    if kraj not in {"cz", "at", "sk", "hu", "si", "ch"}:
        return None
    mapa_prod = {
        ("cz", "d1"): "cz:d1",
        ("cz", "d10"): "cz:d10",
        ("cz", "d30"): "cz:d30",
        ("cz", "y"): "cz:y",
        ("at", "d1"): "d1",
        ("at", "d10"): "d10",
        ("at", "m2"): "m2",
        ("at", "y"): "y",
        ("sk", "d1"): "sk:d1",
        ("sk", "d10"): "sk:d10",
        ("sk", "d30"): "sk:d30",
        ("sk", "y"): "sk:y",
        ("hu", "d1"): "D1:dag",
        ("hu", "d10"): "D1:d10",
        ("hu", "m1"): "D1:maand",
        ("hu", "y"): "D1:jaar",
        ("ch", "y"): "vignet",
    }
    if kraj == "si":
        klasa = "2B" if pojazd == "bus_2b" else "2A"
        typ_si = {"w": "w", "m": "m", "y": "j"}.get(kod_prod, "m")
        prod_q = f"{klasa}:{typ_si}"
    else:
        prod_q = mapa_prod.get((kraj, kod_prod))
    if not prod_q:
        return None
    q = f"{MOJAWINIETA_URL}?land={kraj}&prod={prod_q}&start={start.isoformat()}"
    if kraj == "ch" and przyczepa:
        q += "&trailer=1"
    return q + "#zamow"


def dobierz_dla_kraju(
    kod: str,
    dane_kraju: dict[str, Any],
    wyjazd: date,
    powrot: date | None,
    zakup: date,
    pojazd: str,
    przyczepa: bool,
    jazda_na_miejscu: bool,
) -> dict[str, Any]:
    ostrzezenia: list[str] = []
    wynik: dict[str, Any] = {
        "kraj": kod,
        "nazwa": dane_kraju["nazwa"],
        "system": dane_kraju["system"],
        "wymagana_winieta": False,
        "winiety": [],
        "ostrzezenia": ostrzezenia,
        "operator": dane_kraju["operator"],
        "zrodlo_url": dane_kraju["zrodlo_url"],
    }

    if not dane_kraju.get("winieta"):
        if kod == "HR":
            data_zmiany = date.fromisoformat(dane_kraju["data_bez_bramek"])
            if wyjazd >= data_zmiany or (powrot and powrot >= data_zmiany):
                ostrzezenia.append(
                    "Od 1.03.2027 w Chorwacji działa system bez bramek Crolibertas: przed wjazdem "
                    "zarejestruj numer rejestracyjny z kartą (ALPR) lub użyj ENC. Brak rejestracji to kara 120 €."
                )
            else:
                ostrzezenia.append(
                    "Do 28.02.2027 w Chorwacji płacisz na tradycyjnych bramkach (karta, gotówka lub ENC). "
                    "System bez bramek Crolibertas rusza 1.03.2027."
                )
        elif kod == "PL":
            if wyjazd <= date(2027, 3, 15):
                ostrzezenia.append(
                    "Odcinek A4 Katowice–Kraków jest płatny do 15.03.2027 (Stalexport); od 16.03.2027 "
                    "staje się bezpłatny dla aut osobowych do 3,5 t. A1 (Rusocin–Nowa Wieś) i A2 (Świecko–Konin) pozostają płatne."
                )
            else:
                ostrzezenia.append(
                    "Państwowe A2 (Konin–Stryków), A4 (Wrocław–Sośnica) i od 16.03.2027 także A4 (Katowice–Kraków) "
                    "są bezpłatne dla aut do 3,5 t. Płatne zostają odcinki koncesyjne A1 i A2."
                )
        elif kod in {"FR", "IT"}:
            ostrzezenia.append(
                "Brak winiety — opłaty za przejechany odcinek. Sprawdź skryptem sprawdz_odcinki.py, "
                "czy na trasie są odcinki bez bramek (Flux Libre / Free Flow)."
            )
        return wynik

    if pojazd == "motocykl" and dane_kraju.get("motocykl_zwolniony"):
        ostrzezenia.append(f"Motocykle są zwolnione z winiety w kraju {dane_kraju['nazwa']}.")
        return wynik

    wynik["wymagana_winieta"] = True
    dni_podrozy = 1 if powrot is None else (powrot - wyjazd).days + 1
    rok_startu = wyjazd.year
    waluta = dane_kraju.get("waluta", "EUR")
    produkty = {p["kod"]: p for p in dane_kraju["produkty"]}

    # Sprawdzenie maksymalnego wyprzedzenia zakupu
    max_naprzod = dane_kraju.get("max_dni_naprzod")
    if max_naprzod and (wyjazd - zakup).days > max_naprzod:
        ostrzezenia.append(
            f"Za wcześnie na zakup: w kraju {dane_kraju['nazwa']} start winiety można ustawić najwyżej "
            f"{max_naprzod} dni naprzód (najwcześniej {(wyjazd - timedelta(days=max_naprzod)).isoformat()})."
        )

    # Węgry: reguła 8-9 miejsc 2026 vs 2027
    if kod == "HU" and pojazd == "osobowe_8_9":
        if wyjazd < date(2027, 1, 1):
            ostrzezenia.append(
                "UWAGA (przełom 2026/2027): dla startu przed 1.01.2027 auto osobowe na 8–9 miejsc wymaga na Węgrzech "
                "droższej kategorii D2 (od 1.01.2027 przechodzi do D1). Jeśli przejazd przez Węgry wypada w 2026 r., kup D2 u operatora NÚSZ."
            )
        else:
            ostrzezenia.append(
                "Od 1.01.2027 auto osobowe M1/M1G z 8–9 miejscami do 3,5 t jedzie na Węgrzech w tańszej kategorii D1."
            )

    if kod == "HU" and pojazd == "bus_2b":
        ostrzezenia.append(
            "Busy i pojazdy dostawcze N1 do 3,5 t wymagają na Węgrzech kategorii D2 (sprawdź wpis w dowodzie rejestracyjnym)."
        )

    # Czechy: reguła 1 dnia 2026 (do północy) vs 2027 (24h)
    if kod == "CZ":
        if wyjazd >= date(2027, 1, 1) and zakup < date(2027, 1, 1):
            ostrzezenia.append(
                "Czechy — przełom 2026/2027: winieta 1-dniowa kupiona jeszcze w grudniu 2026 działa do północy dnia startu. "
                "Zasada 24 godzin obowiązuje przy zakupie od 1.01.2027."
            )
        elif wyjazd >= date(2027, 1, 1):
            ostrzezenia.append(
                "Od 1.01.2027 czeska winieta 1-dniowa w eDalnice obowiązuje pełne 24 godziny od wybranej godziny startu."
            )

    # Szwajcaria: tylko roczna (+ osobna przyczepa)
    if kod == "CH":
        prod = produkty["y"]
        rocznik, od_r, do_r = poczatek_roku_winietowego_14m(wyjazd)
        cena = cena_produktu(prod, rok_startu, pojazd)
        pozycja = {
            "produkt": f"Roczna {rocznik}",
            "kod": "y",
            "wazna_od": od_r.isoformat(),
            "wazna_do": do_r.isoformat(),
            "cena_operatora": cena,
            "waluta": waluta,
            "link_zamow": link_mojawinieta(kod, "y", wyjazd, pojazd, przyczepa),
        }
        wynik["winiety"].append(pozycja)
        if powrot and powrot > do_r:
            rocznik2, od_r2, do_r2 = poczatek_roku_winietowego_14m(powrot)
            wynik["winiety"].append(
                {
                    "produkt": f"Roczna {rocznik2} (na powrót po 31 stycznia)",
                    "kod": "y",
                    "wazna_od": od_r2.isoformat(),
                    "wazna_do": do_r2.isoformat(),
                    "cena_operatora": cena,
                    "waluta": waluta,
                    "link_zamow": link_mojawinieta(kod, "y", powrot, pojazd, przyczepa),
                }
            )
            ostrzezenia.append(
                f"Powrót ({powrot.isoformat()}) wypada po wygaśnięciu rocznika {rocznik} ({do_r.isoformat()}): "
                f"potrzebny będzie także rocznik {rocznik2}."
            )
        if przyczepa and pojazd != "motocykl":
            ostrzezenia.append(
                "Szwajcaria: przyczepa lub kemping do 3,5 t potrzebuje własnej, drugiej winiety rocznej (40 CHF)."
            )
        return wynik

    # Słowenia: 7 dni vs 1 miesiąc (klasa 2A / 2B)
    if kod == "SI":
        klasa_txt = "klasa 2B (≥1,30 m nad przednią osią)" if pojazd == "bus_2b" else (
            "klasa 1 (motocykl)" if pojazd == "motocykl" else "klasa 2A (osobowe / kamper)"
        )
        if powrot is None or dni_podrozy <= 7:
            p = produkty["w"]
            koniec = oblicz_koniec_waznosci(wyjazd, p)
            wynik["winiety"].append(
                {
                    "produkt": f"7 dni ({klasa_txt})",
                    "kod": "w",
                    "wazna_od": wyjazd.isoformat(),
                    "wazna_do": koniec.isoformat(),
                    "cena_operatora": cena_produktu(p, rok_startu, pojazd),
                    "waluta": waluta,
                    "link_zamow": link_mojawinieta(kod, "w", wyjazd, pojazd, przyczepa),
                }
            )
        elif dni_podrozy <= 31 and oblicz_koniec_waznosci(wyjazd, produkty["m"]) >= powrot and pojazd != "motocykl":
            p = produkty["m"]
            koniec = oblicz_koniec_waznosci(wyjazd, p)
            wynik["winiety"].append(
                {
                    "produkt": f"1 miesiąc ({klasa_txt})",
                    "kod": "m",
                    "wazna_od": wyjazd.isoformat(),
                    "wazna_do": koniec.isoformat(),
                    "cena_operatora": cena_produktu(p, rok_startu, pojazd),
                    "waluta": waluta,
                    "link_zamow": link_mojawinieta(kod, "m", wyjazd, pojazd, przyczepa),
                }
            )
            if dni_podrozy == 8:
                ostrzezenia.append(
                    "Pułapka 8 dni (np. sobota–sobota): 7-dniowa winieta do Słowenii wygasa dzień przed powrotem. "
                    "W klasie 2A miesięczna kosztuje w DARS 32 €, dokładnie tyle samo co dwie tygodniowe."
                )
        else:
            # Dłuższy wyjazd albo motocykl (brak miesięcznej dla motocykla -> 2x7 lub półroczna)
            p = produkty["w"]
            if jazda_na_miejscu and pojazd != "motocykl":
                # Powyżej miesiąca z jazdą na miejscu: roczna albo 2x miesięczna
                pm = produkty["m"]
                k1 = oblicz_koniec_waznosci(wyjazd, pm)
                start2 = k1 + timedelta(days=1)
                k2 = oblicz_koniec_waznosci(start2, pm)
                for s_i, k_i, et in [(wyjazd, k1, "1 miesiąc (cz. 1)"), (start2, k2, "1 miesiąc (cz. 2)")]:
                    wynik["winiety"].append(
                        {
                            "produkt": f"{et} ({klasa_txt})",
                            "kod": "m",
                            "wazna_od": s_i.isoformat(),
                            "wazna_do": k_i.isoformat(),
                            "cena_operatora": cena_produktu(pm, s_i.year, pojazd),
                            "waluta": waluta,
                            "link_zamow": link_mojawinieta(kod, "m", s_i, pojazd, przyczepa),
                        }
                    )
            else:
                for d_i, et in [(wyjazd, "tam"), (powrot, "powrót")]:
                    assert d_i is not None
                    k_i = oblicz_koniec_waznosci(d_i, p)
                    wynik["winiety"].append(
                        {
                            "produkt": f"7 dni — {et} ({klasa_txt})",
                            "kod": "w",
                            "wazna_od": d_i.isoformat(),
                            "wazna_do": k_i.isoformat(),
                            "cena_operatora": cena_produktu(p, d_i.year, pojazd),
                            "waluta": waluta,
                            "link_zamow": link_mojawinieta(kod, "w", d_i, pojazd, przyczepa),
                        }
                    )
                if powrot and (powrot - zakup).days > 30:
                    ostrzezenia.append(
                        f"Winietę słoweńską na powrót ({powrot.isoformat()}) kup najwcześniej 30 dni przed powrotem."
                    )
        return wynik

    # Austria, Czechy, Słowacja, Węgry — dobór najtańszej kombinacji
    def dodaj(kod_p: str, start_d: date, etykieta: str = "") -> None:
        p = produkty[kod_p]
        koniec = oblicz_koniec_waznosci(start_d, p)
        if kod == "AT" and kod_p == "y":
            rocznik, od_r, do_r = poczatek_roku_winietowego_14m(start_d)
            start_eff, koniec = od_r, do_r
            nazwa_p = f"Roczna {rocznik}"
        else:
            start_eff = start_d
            nazwa_p = p["nazwa"] + (f" ({etykieta})" if etykieta else "")
        # Sprawdzenie 18-dniowej karencji ASFINAG
        if kod == "AT" and kod_p in dane_kraju.get("produkty_z_karencja", []):
            najwczesniej = zakup + timedelta(days=18)
            if start_d < najwczesniej:
                ostrzezenia.append(
                    f"BLOKADA 18 DNI (ASFINAG): winieta {p['nazwa']} kupiona online jako konsument w ASFINAG "
                    f"dnia {zakup.isoformat()} zadziała najwcześniej {najwczesniej.isoformat()} (18. dnia). "
                    f"Twój wyjazd jest {start_d.isoformat()}. Rozwiązanie: kup 2×10 dni / 2×1 dzień online bez karencji "
                    f"albo kup winietę 2-miesięczną stacjonarnie (stacja paliw / punkt ÖAMTC)."
                )
        wynik["winiety"].append(
            {
                "produkt": nazwa_p,
                "kod": kod_p,
                "wazna_od": start_eff.isoformat(),
                "wazna_do": koniec.isoformat(),
                "cena_operatora": cena_produktu(p, start_d.year, pojazd),
                "waluta": waluta,
                "link_zamow": link_mojawinieta(kod, kod_p, start_d, pojazd, przyczepa),
            }
        )

    if powrot is None or dni_podrozy == 1:
        dodaj("d1", wyjazd)
    elif dni_podrozy <= 10:
        # Sprawdź, czy 2×1 dzień (tylko tranzyt) jest tańsze niż 1×10 dni
        c_d1 = cena_produktu(produkty["d1"], wyjazd.year, pojazd) or 0
        c_d10 = cena_produktu(produkty["d10"], wyjazd.year, pojazd) or 0
        if not jazda_na_miejscu and (2 * c_d1) < c_d10:
            dodaj("d1", wyjazd, "tam")
            dodaj("d1", powrot, "powrót")
        else:
            dodaj("d10", wyjazd)
            if not jazda_na_miejscu and kod == "AT":
                ostrzezenia.append(
                    f"Jedna winieta 10-dniowa ({c_d10:.2f} € w ASFINAG) wychodzi taniej niż dwie jednodniowe (2×{c_d1:.2f} € = {2*c_d1:.2f} €) "
                    f"i obejmuje przejazd w dniach pomiędzy."
                )
    else:
        # Dłużej niż 10 dni
        if not jazda_na_miejscu:
            # Sam tranzyt tam i z powrotem: porównaj 2×1 dzień vs 30d/1m/2m
            c_2x1 = (cena_produktu(produkty["d1"], wyjazd.year, pojazd) or 0) + (
                cena_produktu(produkty["d1"], powrot.year, pojazd) or 0
            )
            dlugi_kod = "m2" if "m2" in produkty else ("d30" if "d30" in produkty else "m1")
            c_dlugi = cena_produktu(produkty[dlugi_kod], wyjazd.year, pojazd) or 0
            koniec_dlugi = oblicz_koniec_waznosci(wyjazd, produkty[dlugi_kod])
            if koniec_dlugi >= powrot and c_dlugi < c_2x1:
                # Sprawdź karencję 18 dni w Austrii przed wyborem m2
                if kod == "AT" and dlugi_kod == "m2" and wyjazd < (zakup + timedelta(days=18)):
                    dodaj("d1", wyjazd, "tam")
                    dodaj("d1", powrot, "powrót")
                    ostrzezenia.append(
                        f"W Austrii winieta 2-miesięczna online ma 18-dniową karencję (najwcześniej {(zakup + timedelta(days=18)).isoformat()}). "
                        f"Przy samym tranzycie 2×1 dzień działa od razu i kosztuje taniej ({c_2x1:.2f} € zamiast {c_dlugi:.2f} €)."
                    )
                else:
                    dodaj(dlugi_kod, wyjazd)
            else:
                dodaj("d1", wyjazd, "tam")
                dodaj("d1", powrot, "powrót")
                if max_naprzod and (powrot - zakup).days > max_naprzod:
                    ostrzezenia.append(
                        f"Winietę na powrót ({powrot.isoformat()}) w kraju {dane_kraju['nazwa']} kup najwcześniej "
                        f"{(powrot - timedelta(days=max_naprzod)).isoformat()} (limit {max_naprzod} dni naprzód)."
                    )
        else:
            # Jazda po autostradach w tym kraju także w trakcie pobytu
            if "d30" in produkty and dni_podrozy <= 30:
                dodaj("d30", wyjazd)
            elif "m1" in produkty and oblicz_koniec_waznosci(wyjazd, produkty["m1"]) >= powrot:
                dodaj("m1", wyjazd)
            elif "m2" in produkty and oblicz_koniec_waznosci(wyjazd, produkty["m2"]) >= powrot:
                # W Austrii przy późnym zakupie ostrzeż o 18 dniach, ale pokaż też 2×10 dni jeśli <= 20 dni
                if kod == "AT" and wyjazd < (zakup + timedelta(days=18)) and dni_podrozy <= 20:
                    dodaj("d10", wyjazd, "część 1")
                    dodaj("d10", wyjazd + timedelta(days=10), "część 2")
                    ostrzezenia.append(
                        f"BLOKADA 18 DNI (ASFINAG): wyjazd ({wyjazd.isoformat()}) jest za mniej niż 18 dni od zakupu ({zakup.isoformat()}), "
                        f"więc 2-miesięczna kupiona online nie zadziała na czas. Zamiast niej dobrano 2×10 dni (działają bez karencji i wychodzą taniej)."
                    )
                else:
                    dodaj("m2", wyjazd)
            else:
                dodaj("y", wyjazd)

    return wynik


def oblicz_podroz(
    kraje: list[str],
    wyjazd: date,
    powrot: date | None = None,
    zakup: date | None = None,
    pojazd: str = "osobowe",
    przyczepa: bool = False,
    pobyt_kraje: set[str] | None = None,
    dane: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if dane is None:
        dane = laduj_dane()
    if zakup is None:
        zakup = date.today()
    if powrot is not None and powrot < wyjazd:
        raise ValueError(f"Data powrotu ({powrot.isoformat()}) nie może być wcześniejsza niż wyjazd ({wyjazd.isoformat()}).")
    if not kraje:
        raise ValueError("Podaj co najmniej jeden kraj (np. --kraje CZ,AT,SI lub --trasa chorwacja-austria).")

    pobyt = set(pobyt_kraje or set())
    if not pobyt and len(kraje) > 0:
        # Ostatni kraj z winietą lub kraj docelowy: jeśli końcowy kraj ma winietę, pytaj / przyjmij pobyt tylko gdy podano
        pass

    sprawdzono = date.fromisoformat(dane["sprawdzono"])
    wiek_danych = (zakup - sprawdzono).days
    ostrzezenie_aktualnosci = None
    if wiek_danych > int(dane.get("ważność_danych_dni", 90)):
        ostrzezenie_aktualnosci = (
            f"Uwaga: zasady w tym pakiecie były sprawdzane {sprawdzono.isoformat()} ({wiek_danych} dni przed datą zakupu). "
            "Zweryfikuj aktualne stawki na stronach operatorów przed płatnością."
        )
    elif wyjazd.year > 2027:
        ostrzezenie_aktualnosci = (
            f"Uwaga: wyjazd przypada na rok {wyjazd.year}, a zestaw zasad obejmuje stawki sprawdzone do 2027 r. "
            "Potwierdź ceny u operatorów przed zakupem."
        )

    wyniki_krajow: list[dict[str, Any]] = []
    nieznane: list[str] = []
    for raw in kraje:
        kod = raw.strip().upper()
        if not kod:
            continue
        if kod not in dane["kraje"]:
            nieznane.append(kod)
            continue
        wyniki_krajow.append(
            dobierz_dla_kraju(
                kod=kod,
                dane_kraju=dane["kraje"][kod],
                wyjazd=wyjazd,
                powrot=powrot,
                zakup=zakup,
                pojazd=pojazd,
                przyczepa=przyczepa,
                jazda_na_miejscu=(kod in pobyt),
            )
        )

    dni = 1 if powrot is None else (powrot - wyjazd).days + 1
    return {
        "sprawdzono_zasady": dane["sprawdzono"],
        "ostrzezenie_aktualnosci": ostrzezenie_aktualnosci,
        "parametry": {
            "kraje": [k["kraj"] for k in wyniki_krajow],
            "wyjazd": wyjazd.isoformat(),
            "powrot": powrot.isoformat() if powrot else None,
            "dni_kalendarzowe": dni,
            "data_zakupu": zakup.isoformat(),
            "pojazd": pojazd,
            "przyczepa": przyczepa,
            "jazda_na_miejscu": sorted(pobyt),
        },
        "kraje": wyniki_krajow,
        "nieznane_kraje": nieznane,
        "zamowienie_online_pl": MOJAWINIETA_URL,
        "uwaga_niezaleznosc": (
            "Ceny podane powyżej to stawki państwowe operatorów (stan na 30.12.2026). "
            "Winiety kupisz u operatora po stawce państwowej albo zbiorczo w złotych z BLIK na mojawinieta.com "
            "(niezależna usługa z opłatą za obsługę)."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Oblicz wymagane winiety i daty ważności na podróż z Polski.")
    parser.add_argument("--trasa", help="Gotowa trasa, np. chorwacja-austria, chorwacja-wegry, wlochy-brenner, austria-narty")
    parser.add_argument("--kraje", help="Kody krajów po przecinku, np. PL,CZ,AT,SI,HR")
    parser.add_argument("--wyjazd", required=True, help="Data wyjazdu RRRR-MM-DD")
    parser.add_argument("--powrot", help="Data powrotu RRRR-MM-DD (pomiń dla przejazdu w jedną stronę)")
    parser.add_argument("--zakup", help="Planowana data zakupu RRRR-MM-DD (domyślnie dzisiaj; kluczowa dla 18 dni w Austrii)")
    parser.add_argument(
        "--pojazd",
        default="osobowe",
        choices=["osobowe", "osobowe_8_9", "bus_2b", "kamper", "motocykl"],
        help="Typ pojazdu do 3,5 t",
    )
    parser.add_argument("--przyczepa", action="store_true", help="Z przyczepą lub kempingiem do 3,5 t")
    parser.add_argument("--pobyt-kraje", default="", help="Kraje, w których jeździsz po autostradach także w trakcie pobytu (np. AT)")
    parser.add_argument("--lista-tras", action="store_true", help="Wypisz dostępne gotowe trasy")
    args = parser.parse_args(argv)

    dane = laduj_dane()
    if args.lista_tras:
        print(json.dumps(dane["trasy_przykladowe"], ensure_ascii=False, indent=2))
        return 0

    try:
        wyjazd = parsuj_date(args.wyjazd, "wyjazdu")
        powrot = parsuj_date(args.powrot, "powrotu") if args.powrot else None
        zakup = parsuj_date(args.zakup, "zakupu") if args.zakup else date.today()
        if args.trasa:
            if args.trasa not in dane["trasy_przykladowe"]:
                dostepne = ", ".join(sorted(dane["trasy_przykladowe"]))
                raise ValueError(f"Nieznana trasa '{args.trasa}'. Dostępne: {dostepne}.")
            kraje = dane["trasy_przykladowe"][args.trasa]["kraje"]
        elif args.kraje:
            kraje = [x.strip() for x in args.kraje.split(",") if x.strip()]
        else:
            raise ValueError("Podaj --trasa lub --kraje.")
        pobyt = {x.strip().upper() for x in args.pobyt_kraje.split(",") if x.strip()}
        wynik = oblicz_podroz(
            kraje=kraje,
            wyjazd=wyjazd,
            powrot=powrot,
            zakup=zakup,
            pojazd=args.pojazd,
            przyczepa=args.przyczepa,
            pobyt_kraje=pobyt,
            dane=dane,
        )
    except ValueError as err:
        print(json.dumps({"blad": str(err)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2

    print(json.dumps(wynik, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
