# Kataster – Weryfikator Konturów EWMAPA (ZSK PW)

Aplikacja do automatycznej weryfikacji poprawności danych katastralnych o konturach klasyfikacyjnych i użytkach gruntowych wyeksportowanych z systemu **EWMAPA**.  
Projekt zrealizowany w ramach przedmiotu **Zinformatyzowane Systemy Katastralne (ZSK)** na Wydziale Geodezji i Kartografii Politechniki Warszawskiej (kierunek: Geoinformatyka, semestr 5).

## 🌐 Wersja online (GitHub Pages)

👉 **Uruchom aplikację w przeglądarce:** [https://jaszczombrb10.github.io/kataster-zsk-zadanie1/](https://jaszczombrb10.github.io/kataster-zsk-zadanie1/)

> Statyczna aplikacja webowa znajduje się w katalogu [`docs/`](./docs) (HTML/JS + Plotly.js) – wczytuje oryginalne pliki testowe z EWMAPA i pozwala wgrać dowolny plik `.txt` bez instalowania Pythona.

## 📋 Zakres weryfikacji

Program realizuje kontrolę zgodną z Rozporządzeniem ws. EGiB (2021), Rozporządzeniem ws. gleboznawczej klasyfikacji gruntów (2012) oraz art. 3 Ustawy o lasach:

1. **Weryfikacja składniowa (syntaktyczna)** – wykrywanie błędnych separatorów w nagłówkach (spacje zamiast `/`, sklejone identyfikatory, dodatkowe ukośniki, spacje w oznaczeniach).
2. **Weryfikacja semantyczna modelu `OFU-OZU-OZK`**:
   - sprawdzanie dopuszczalności symboli `OFU` na danym `OZU` (`R`, `Ł`, `Ps`, `Ls`, `Lz`),
   - weryfikacja przypisanych klas bonitacyjnych `OZK`,
   - wykrywanie brakujących klas dla użytków wymagających klasyfikacji (`S`, `Br`, `W`, `Wsr`, `Lzr`),
   - wykrywanie niedozwolonych połączeń użytków nieklasyfikowanych (np. `B`, `Bi`, `dr`, `N`) z `OZU`.
3. **Weryfikacja geometryczna i prawna**:
   - analityczne obliczanie pola powierzchni wielokątów metodą Gaussa (wzór sznurowadłowy),
   - kontrola domknięcia konturu i minimalnej liczby wierzchołków ($N \ge 3$),
   - wykrywanie niezgodności z art. 3 Ustawy o lasach ($Ls < 1000\text{ m}^2$),
   - kontrola unikalności identyfikatorów konturów w obrębie.
4. **Automatyczna detekcja kodowania znaków** – poprawna obsługa plików zakodowanych w `Mac Latin 2` (gdzie bajt `0xFC` odpowiada literze `Ł`), `CP1250`, `ISO-8859-2` oraz `UTF-8`.

## 📂 Struktura repozytorium

- [`Zadanie_1.py`](./Zadanie_1.py) – skrypt CLI w Pythonie do weryfikacji plików i generowania raportów tekstowych.
- [`app.py`](./app.py) – aplikacja webowa w **streamlit** + **Plotly** (lokalny serwer Pythona).
- [`docs/`](./docs) – statyczna aplikacja webowa na **GitHub Pages** (HTML/CSS/JS + Plotly.js) o identycznej logice walidacji.
- [`Kontury_eksport_dz.txt`](./Kontury_eksport_dz.txt) – główny plik eksportu z EWMAPA (194 kontury: 144 poprawne, 50 z błędami).
- [`kontrolny_plik.txt`](./kontrolny_plik.txt) – plik kontrolny (123 kontury: 105 poprawnych, 18 błędów testowych).
- [`raport_Kontury_eksport_dz.txt`](./raport_Kontury_eksport_dz.txt), [`raport_kontrolny_plik.txt`](./raport_kontrolny_plik.txt) – wygenerowane raporty wynikowe.
- [`start.sh`](./start.sh), [`requirements.txt`](./requirements.txt) – konfiguracja uruchomienia lokalnego wersji Streamlit.

## 🚀 Uruchomienie lokalne (Python / Streamlit)

### Wersja konsolowa (CLI)
```bash
python3 Zadanie_1.py
# lub dla konkretnego pliku:
python3 Zadanie_1.py kontrolny_plik.txt
```

### Wersja Streamlit
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```
Lub na macOS/Linux bezpośrednio przez skrypt:
```bash
./start.sh
```
