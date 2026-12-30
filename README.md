# Polska → Europa: skill AI do winiet i opłat drogowych (2026–2027)

Darmowy pakiet (skill) dla **ChatGPT**, **Claude**, **Claude Code** i **Codex**, który przelicza trasę samochodową z Polski po Europie na podstawie aktualnego, datowanego pliku zasad (`data/reguly_2027.json`) i lokalnych skryptów w czystym Pythonie — zamiast zgadywania z pamięci modelu.

Pełny kalkulator w przeglądarce oraz instrukcja krok po kroku: **[https://mojawinieta.com/oplaty-drogowe-europa/](https://mojawinieta.com/oplaty-drogowe-europa/)**.

## Co zawiera pakiet

- `skills/polska-europa-winiety/SKILL.md` — instrukcja dla agenta AI (pytania o trasę i daty, twardy zakaz płatności bez zgody, obowiązek podawania źródeł i daty kontroli).
- `skills/polska-europa-winiety/data/reguly_2027.json` — zestaw zasad dla 11 krajów (PL, CZ, AT, SK, HU, SI, CH, HR, DE, IT, FR), sprawdzony **30 grudnia 2026 r.** u oficjalnych operatorów.
- `skills/polska-europa-winiety/scripts/oblicz_winiety.py` — wylicza potrzebne winiety, pierwszą i ostatnią datę ważności, sprawdza 18-dniową karencję w Austrii, zmiany na 2027 r. (Czechy 24 h, Węgry D1 dla 8–9 miejsc) i limit dni zakupu naprzód.
- `skills/polska-europa-winiety/scripts/sprawdz_odcinki.py` — wykrywa płatne tunele (Brenner, Tauern, Arlberg, Karawanki, Pyhrn) oraz odcinki bez bramek (Chorwacja Crolibertas od 1.03.2027, Francja Flux Libre, Włochy Free Flow, Polska A4 Katowice–Kraków do 15.03.2027) z pliku GPX, listy dróg lub gotowej trasy.
- `skills/polska-europa-winiety/tests/test_skill.py` — testy jednostkowe przypadków granicznych (przełom roku, późny zakup, 8 dni sobota–sobota, GPX, błędne daty).

## Uruchomienie bez AI (Python 3.9+, zero zależności)

```bash
python3 skills/polska-europa-winiety/scripts/oblicz_winiety.py \
  --trasa chorwacja-austria --wyjazd 2027-07-10 --powrot 2027-07-17 --zakup 2027-07-01

python3 skills/polska-europa-winiety/scripts/sprawdz_odcinki.py \
  --drogi A10,A11,Crolibertas --data 2027-07-10

python3 -m unittest discover -s skills/polska-europa-winiety/tests -v
```

## Prywatność i bezpieczeństwo

- Skrypty działają wyłącznie lokalnie na Twoim komputerze i nie wysyłają żadnych zapytań sieciowych ani numerów rejestracyjnych.
- Skill nie składa zamówień, nie wypełnia formularzy płatniczych i nie dokonuje płatności bez Twojego wyraźnego potwierdzenia dla konkretnej pozycji.
- Jeśli dane w pakiecie są starsze niż 90 dni lub wyjazd przypada po 2027 r., skrypt sam wypisuje ostrzeżenie o konieczności sprawdzenia aktualnych stawek u operatorów.

## Licencja

MIT — zobacz plik `LICENSE`.
