#!/usr/bin/env python3
"""Testy jednostkowe pakietu polska-europa-winiety."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import oblicz_winiety as ow  # noqa: E402
import sprawdz_odcinki as so  # noqa: E402


class TestObliczWiniety(unittest.TestCase):
    def test_chorwacja_sobota_do_soboty_8_dni(self) -> None:
        # Klasyczna pułapka: wyjazd sobota 10.07, powrót sobota 17.07 = 8 dni -> Słowenia 1 miesiąc, HR Crolibertas
        res = ow.oblicz_podroz(
            kraje=["PL", "CZ", "AT", "SI", "HR"],
            wyjazd=date(2027, 7, 10),
            powrot=date(2027, 7, 17),
            zakup=date(2027, 7, 1),
        )
        self.assertEqual(res["parametry"]["dni_kalendarzowe"], 8)
        mapa = {k["kraj"]: k for k in res["kraje"]}
        self.assertEqual(mapa["SI"]["winiety"][0]["kod"], "m")
        self.assertEqual(mapa["SI"]["winiety"][0]["wazna_od"], "2027-07-10")
        self.assertEqual(mapa["SI"]["winiety"][0]["wazna_do"], "2027-08-10")
        self.assertTrue(any("8 dni" in o for o in mapa["SI"]["ostrzezenia"]))
        self.assertEqual(mapa["AT"]["winiety"][0]["kod"], "d10")
        self.assertEqual(mapa["AT"]["winiety"][0]["wazna_do"], "2027-07-19")
        self.assertTrue(any("Crolibertas" in o for o in mapa["HR"]["ostrzezenia"]))

    def test_austria_karencja_18_dni_pozny_zakup(self) -> None:
        # Zakup 1 lipca, wyjazd 5 lipca na 16 dni z jazdą na miejscu w Austrii -> m2 zablokowana 18 dniami -> 2x10 dni
        res = ow.oblicz_podroz(
            kraje=["AT"],
            wyjazd=date(2027, 7, 5),
            powrot=date(2027, 7, 20),
            zakup=date(2027, 7, 1),
            pobyt_kraje={"AT"},
        )
        at = res["kraje"][0]
        self.assertEqual([w["kod"] for w in at["winiety"]], ["d10", "d10"])
        self.assertTrue(any("18 DNI" in o for o in at["ostrzezenia"]))

    def test_austria_karencja_18_dni_pobyt_25_dni(self) -> None:
        # 25 dni pobytu i późny zakup -> m2 wybrana, ale pojawia się jawne ostrzeżenie o blokadzie 18 dni
        res = ow.oblicz_podroz(
            kraje=["AT"],
            wyjazd=date(2027, 7, 5),
            powrot=date(2027, 7, 30),
            zakup=date(2027, 7, 1),
            pobyt_kraje={"AT"},
        )
        at = res["kraje"][0]
        self.assertEqual(at["winiety"][0]["kod"], "m2")
        self.assertTrue(any("2027-07-19" in o for o in at["ostrzezenia"]))

    def test_przelom_roku_wegry_8_9_miejsc_2026_vs_2027(self) -> None:
        res_2026 = ow.oblicz_podroz(
            kraje=["SK", "HU"],
            wyjazd=date(2026, 12, 28),
            powrot=date(2027, 1, 3),
            zakup=date(2026, 12, 27),
            pojazd="osobowe_8_9",
        )
        hu_26 = {k["kraj"]: k for k in res_2026["kraje"]}["HU"]
        self.assertTrue(any("D2" in o for o in hu_26["ostrzezenia"]))

        res_2027 = ow.oblicz_podroz(
            kraje=["SK", "HU"],
            wyjazd=date(2027, 1, 2),
            powrot=date(2027, 1, 8),
            zakup=date(2026, 12, 30),
            pojazd="osobowe_8_9",
        )
        hu_27 = {k["kraj"]: k for k in res_2027["kraje"]}["HU"]
        self.assertTrue(any("D1" in o for o in hu_27["ostrzezenia"]))

    def test_czechy_przelom_roku_24h(self) -> None:
        res = ow.oblicz_podroz(
            kraje=["CZ"],
            wyjazd=date(2027, 1, 2),
            powrot=date(2027, 1, 2),
            zakup=date(2026, 12, 30),
        )
        cz = res["kraje"][0]
        self.assertTrue(any("grudniu 2026" in o for o in cz["ostrzezenia"]))

    def test_szwajcaria_przyczepa_i_przelom_stycznia(self) -> None:
        res = ow.oblicz_podroz(
            kraje=["CH"],
            wyjazd=date(2027, 1, 25),
            powrot=date(2027, 2, 3),
            zakup=date(2027, 1, 10),
            przyczepa=True,
        )
        ch = res["kraje"][0]
        # Rocznik 2027 działa do 31.01.2028, więc pokrywa cały wyjazd styczeń-luty 2027
        self.assertEqual(len(ch["winiety"]), 1)
        self.assertEqual(ch["winiety"][0]["wazna_do"], "2028-01-31")
        self.assertTrue(any("przyczepa" in o.lower() for o in ch["ostrzezenia"]))

    def test_ostrzezenie_przestarzalych_danych(self) -> None:
        res = ow.oblicz_podroz(
            kraje=["AT"],
            wyjazd=date(2028, 7, 10),
            powrot=date(2028, 7, 17),
            zakup=date(2028, 6, 20),
        )
        self.assertIsNotNone(res["ostrzezenie_aktualnosci"])

    def test_blad_daty_powrotu_przed_wyjazdem(self) -> None:
        with self.assertRaises(ValueError):
            ow.oblicz_podroz(kraje=["AT"], wyjazd=date(2027, 7, 10), powrot=date(2027, 7, 5), zakup=date(2027, 7, 1))


class TestSprawdzOdcinki(unittest.TestCase):
    def test_drogi_i_daty_crolibertas_oraz_a4(self) -> None:
        res_przed = so.sprawdz_odcinki(drogi=["A10", "A11", "Crolibertas", "PL_A4"], data_przejazdu=date(2027, 2, 15))
        mapa_p = {o["id"]: o for o in res_przed["odcinki"]}
        self.assertEqual(mapa_p["AT_A10_TAUERN"]["oplata_eur"], 15.50)
        self.assertEqual(mapa_p["HR_CROLIBERTAS"]["status_dla_daty"], "przed_zmiana")
        self.assertEqual(mapa_p["PL_A4_KATOWICE_KRAKOW"]["status_dla_daty"], "aktywny")

        res_po = so.sprawdz_odcinki(drogi=["Crolibertas", "PL_A4"], data_przejazdu=date(2027, 7, 10))
        mapa_po = {o["id"]: o for o in res_po["odcinki"]}
        self.assertEqual(mapa_po["HR_CROLIBERTAS"]["status_dla_daty"], "aktywny")
        self.assertEqual(mapa_po["PL_A4_KATOWICE_KRAKOW"]["status_dla_daty"], "bezplatny_po_zmianie")

    def test_gpx_wykrywa_tauern_karawanki_i_flux_libre(self) -> None:
        gpx = """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test">
  <trk><trkseg>
    <trkpt lat="47.15" lon="13.48"></trkpt>
    <trkpt lat="46.49" lon="14.02"></trkpt>
    <trkpt lat="49.20" lon="0.90"></trkpt>
  </trkseg></trk>
</gpx>
"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "trasa.gpx"
            p.write_text(gpx, encoding="utf-8")
            res = so.sprawdz_odcinki(gpx_path=p, data_przejazdu=date(2027, 7, 10))
        ids = {o["id"] for o in res["odcinki"]}
        self.assertIn("AT_A10_TAUERN", ids)
        self.assertIn("AT_A11_KARAWANKEN", ids)
        self.assertIn("FR_SANEF_A13_A14", ids)

    def test_cli_json_output(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "oblicz_winiety.py"),
                "--trasa",
                "chorwacja-austria",
                "--wyjazd",
                "2027-07-10",
                "--powrot",
                "2027-07-17",
                "--zakup",
                "2027-07-01",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["sprawdzono_zasady"], "2026-12-30")
        self.assertEqual(len(data["kraje"]), 5)


if __name__ == "__main__":
    unittest.main()
