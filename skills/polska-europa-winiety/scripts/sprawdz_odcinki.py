#!/usr/bin/env python3
"""Wykrywa płatne tunele (poza winietą) i odcinki bez bramek (free-flow) na podstawie pliku GPX, listy dróg lub trasy.

Używa wyłącznie biblioteki standardowej Pythona (3.9+).
Przykłady:
  python3 scripts/sprawdz_odcinki.py --drogi A10,A11,Crolibertas --data 2027-07-10
  python3 scripts/sprawdz_odcinki.py --gpx moja-trasa.gpx --data 2027-07-10
  python3 scripts/sprawdz_odcinki.py --trasa chorwacja-karawanki --data 2027-07-10
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "reguly_2027.json"


def laduj_dane(sciezka: Path = DATA_PATH) -> dict[str, Any]:
    return json.loads(sciezka.read_text(encoding="utf-8"))


def parsuj_date(tekst: str | None) -> date | None:
    if not tekst:
        return None
    try:
        return date.fromisoformat(tekst.strip())
    except ValueError as exc:
        raise ValueError(f"Nieprawidłowa data: '{tekst}'. Użyj formatu RRRR-MM-DD.") from exc


def wczytaj_punkty_gpx(sciezka: Path) -> list[tuple[float, float]]:
    if not sciezka.is_file():
        raise ValueError(f"Nie znaleziono pliku GPX: {sciezka}")
    try:
        drzewo = ET.parse(sciezka)
    except ET.ParseError as exc:
        raise ValueError(f"Uszkodzony plik GPX ({sciezka}): {exc}") from exc

    punkty: list[tuple[float, float]] = []
    for elem in drzewo.getroot().iter():
        tag = elem.tag.split("}")[-1]
        if tag in {"trkpt", "rtept", "wpt"}:
            lat_s = elem.attrib.get("lat")
            lon_s = elem.attrib.get("lon")
            if lat_s is not None and lon_s is not None:
                try:
                    punkty.append((float(lat_s), float(lon_s)))
                except ValueError:
                    continue
    if not punkty:
        raise ValueError(f"Plik GPX '{sciezka}' nie zawiera punktów trasy (trkpt/rtept/wpt).")
    return punkty


def punkt_w_bbox(lat: float, lon: float, bbox: list[float]) -> bool:
    min_lat, min_lon, max_lat, max_lon = bbox
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def normalizuj_token(t: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "", t.strip().upper().replace("-", "_").replace(" ", "_"))


def status_dla_daty(odcinek: dict[str, Any], data_przejazdu: date | None) -> tuple[str, str]:
    if not data_przejazdu:
        return "aktywny", odcinek["jak_placic"]
    od_daty = odcinek.get("od_daty")
    do_daty = odcinek.get("do_daty")
    if od_daty and data_przejazdu < date.fromisoformat(od_daty):
        return (
            "przed_zmiana",
            f"W dniu {data_przejazdu.isoformat()} jeszcze na starych zasadach (zmiana od {od_daty}): {odcinek['jak_placic']}",
        )
    if do_daty and data_przejazdu > date.fromisoformat(do_daty):
        return (
            "bezplatny_po_zmianie",
            f"W dniu {data_przejazdu.isoformat()} odcinek jest już bezpłatny dla aut osobowych do 3,5 t (koniec opłat po {do_daty}).",
        )
    return "aktywny", odcinek["jak_placic"]


def sprawdz_odcinki(
    drogi: list[str] | None = None,
    gpx_path: Path | None = None,
    trasa: str | None = None,
    data_przejazdu: date | None = None,
    dane: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if dane is None:
        dane = laduj_dane()

    odcinki = dane["odcinki_specjalne"]
    trafienia_ids: dict[str, str] = {}
    liczba_punktow_gpx = 0

    if trasa:
        if trasa not in dane["trasy_przykladowe"]:
            raise ValueError(f"Nieznana trasa '{trasa}'. Dostępne: {', '.join(sorted(dane['trasy_przykladowe']))}.")
        for oid in dane["trasy_przykladowe"][trasa]["odcinki_specjalne"]:
            trafienia_ids[oid] = f"trasa:{trasa}"

    if drogi:
        tokeny = {normalizuj_token(x) for x in drogi if x.strip()}
        for odc in odcinki:
            klucze = {normalizuj_token(d) for d in odc["drogi"]} | {normalizuj_token(odc["id"])}
            wspolne = tokeny & klucze
            if wspolne:
                trafienia_ids[odc["id"]] = "droga:" + ",".join(sorted(wspolne))

    if gpx_path is not None:
        punkty = wczytaj_punkty_gpx(gpx_path)
        liczba_punktow_gpx = len(punkty)
        for odc in odcinki:
            bbox = odc.get("bbox")
            if not bbox:
                continue
            if any(punkt_w_bbox(lat, lon, bbox) for lat, lon in punkty):
                trafienia_ids[odc["id"]] = "gpx"

    znalezione: list[dict[str, Any]] = []
    for odc in odcinki:
        if odc["id"] not in trafienia_ids:
            continue
        status, opis_daty = status_dla_daty(odc, data_przejazdu)
        rok_oplaty = data_przejazdu.year if data_przejazdu else 2027
        oplata = odc.get("oplata_2026_eur") if rok_oplaty == 2026 and "oplata_2026_eur" in odc else odc.get("oplata_2027_eur")
        znalezione.append(
            {
                "id": odc["id"],
                "kraj": odc["kraj"],
                "typ": odc["typ"],
                "nazwa": odc["nazwa"],
                "wykryto_przez": trafienia_ids[odc["id"]],
                "status_dla_daty": status,
                "oplata_eur": oplata,
                "kierunek": odc.get("kierunek"),
                "termin_platnosci": odc.get("termin_platnosci"),
                "jak_placic": opis_daty,
                "zrodlo": odc["zrodlo"],
            }
        )

    return {
        "sprawdzono_zasady": dane["sprawdzono"],
        "data_przejazdu": data_przejazdu.isoformat() if data_przejazdu else None,
        "liczba_punktow_gpx": liczba_punktow_gpx,
        "liczba_trafien": len(znalezione),
        "odcinki": znalezione,
        "uwaga": (
            "Brak trafień na tej liście nie oznacza, że cała trasa jest bezpłatna: "
            "klasyczne bramki autostradowe (np. we Włoszech, Francji, Polsce na A1/A2) obowiązują osobno."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sprawdź płatne tunele i odcinki bez bramek na podstawie GPX, listy dróg lub trasy.")
    parser.add_argument("--gpx", type=Path, help="Ścieżka do pliku GPX z trasą")
    parser.add_argument("--drogi", help="Lista dróg lub tuneli po przecinku, np. A10,A11,A13,A36,Crolibertas")
    parser.add_argument("--trasa", help="Gotowa trasa z data/reguly_2027.json")
    parser.add_argument("--data", help="Data przejazdu RRRR-MM-DD (ważna dla zmian 1.03.2027 HR i 16.03.2027 PL)")
    args = parser.parse_args(argv)

    if not args.gpx and not args.drogi and not args.trasa:
        print(json.dumps({"blad": "Podaj --gpx, --drogi lub --trasa."}, ensure_ascii=False), file=sys.stderr)
        return 2

    try:
        data_przejazdu = parsuj_date(args.data)
        drogi = [x.strip() for x in args.drogi.split(",")] if args.drogi else None
        wynik = sprawdz_odcinki(drogi=drogi, gpx_path=args.gpx, trasa=args.trasa, data_przejazdu=data_przejazdu)
    except ValueError as err:
        print(json.dumps({"blad": str(err)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2

    print(json.dumps(wynik, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
