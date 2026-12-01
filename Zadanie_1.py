"""
================================================================================
Zadanie 1: Weryfikacja konturów klasyfikacyjnych i użytków gruntowych (EWMAPA)
Przedmiot: Zinformatyzowane systemy katastralne (ZSK)
Kierunek:  Geoinformatyka, Wydział Geodezji i Kartografii, Politechnika Warszawska
================================================================================
Opis zadania:
  Aplikacja służy do automatycznej kontroli i weryfikacji poprawności danych
  katastralnych o konturach klasyfikacyjnych i użytkach gruntowych wyeksportowanych
  z systemu EWMAPA, zgodnie ze specyfikacją pojęciowego modelu danych EGiB
  oraz przepisami dotyczącymi gleboznawczej klasyfikacji gruntów i ustawy o lasach.

Główne moduły weryfikacji:
  1. Weryfikacja syntaktyczna (składniowa) nagłówków i oznaczeń konturów.
  2. Weryfikacja semantyczna oznaczeń w modelu OFU-OZU-OZK:
     - Dopuszczalność symboli OFU, OZU i OZK w polskim katastrze.
     - Dopuszczalność rodzajów użytków (OFU) na użytkach podlegających
       klasyfikacji (OZU).
     - Zgodność przypisanych klas bonitacyjnych (OZK) z tabelą gleboznawczą.
     - Wykrywanie brakujących klas bonitacyjnych dla użytków rolnych.
  3. Weryfikacja geometryczna:
     - Obliczanie pola powierzchni wielokąta metodą analityczną Gaussa (shoelace).
     - Sprawdzanie domknięcia konturu (zgodność pierwszego i ostatniego punktu).
     - Kontrola minimalnej liczby wierzchołków (N >= 3).
  4. Weryfikacja prawno-geometryczna:
     - Zgodność z art. 3 ust. 1 pkt 1 Ustawy o lasach (powierzchnia zwartego
       drzewostanu leśnego Ls >= 1000 m² / 0,10 ha).
  5. Kontrola unikalności identyfikatorów konturów w obrębie ewidencyjnym.
================================================================================
"""

import os
import sys
import re
from typing import List, Tuple, Dict, Any, Optional

# ==============================================================================
# SŁOWNIKI KATASTRALNE (ZGODNE Z ROZPORZĄDZENIEM O EGiB ORAZ KLASYFIKACJI GRUNTÓW)
# ==============================================================================

# Użytki podlegające klasyfikacji (OZU)
OZU_LIST = {"R", "Ł", "Ps", "Ls", "Lz"}

# Użytki gruntowe rolne (OFU)
OFU_ROLNICZE = {"R", "Ł", "Ps", "S", "Br", "Lzr", "Wsr", "W"}

# Użytki gruntowe leśne (OFU)
OFU_LESNE = {"Ls", "Lz"}

# Użytki gruntowe niewymagające klasyfikacji gleboznawczej (OFU)
OFU_BEZ_KLASYFIKACJI = {
    "N",   # Nieużytki
    "B",   # Tereny mieszkaniowe
    "Ba",  # Tereny przemysłowe
    "Bi",  # Inne tereny zabudowane
    "Bp",  # Zurbanizowane tereny niezabudowane lub w trakcie zabudowy
    "Bz",  # Tereny rekreacyjno-wypoczynkowe
    "K",   # Użytki kopalne
    "dr",  # Drogi
    "Tk",  # Tereny kolejowe
    "Ti",  # Inne tereny komunikacyjne
    "Tp",  # Grunty przeznaczone pod budowę dróg publicznych lub linii kolejowych
    "Wp",  # Grunty pod wodami powierzchniowymi płynącymi
    "Ws",  # Grunty pod wodami powierzchniowymi stojącymi
    "Tr",  # Tereny różne
}

WSZYSTKIE_OFU = OFU_ROLNICZE | OFU_LESNE | OFU_BEZ_KLASYFIKACJI

# Dopuszczalne rodzaje użytków (OFU) dla danego użytku podlegającego klasyfikacji (OZU)
DOPUSZCZALNE_OFU_DLA_OZU = {
    "R":  {"R", "S", "Br", "Wsr", "W", "Lzr"},
    "Ł":  {"Ł", "S", "Br", "Wsr", "W", "Lzr"},
    "Ps": {"Ps", "S", "Br", "Wsr", "W", "Lzr"},
    "Ls": {"Ls"},
    "Lz": {"Lz"},
}

# Dopuszczalne klasy bonitacyjne (OZK) dla danego OZU
DOPUSZCZALNE_KLASY_DLA_OZU = {
    "R":  {"I", "II", "IIIa", "IIIb", "IVa", "IVb", "V", "VI", "VIz"},
    "Ł":  {"I", "II", "III", "IV", "V", "VI"},
    "Ps": {"I", "II", "III", "IV", "V", "VI"},
    "Ls": {"I", "II", "III", "IV", "V", "VI"},
    "Lz": {"I", "II", "III", "IV", "V", "VI"},
}


# ==============================================================================
# MODUŁ ODCZYTU I PARSOWANIA FORMATU EWMAPA
# ==============================================================================

def decode_file_bytes(raw_bytes: bytes) -> str:
    """
    Bezpieczne dekodowanie pliku tekstowego z EWMAPA z automatyczną detekcją
    kodowania znaków narodowych (Windows CP1250, ISO-8859-2, Mac Latin 2 lub UTF-8).
    W szczególności eliminuje błąd zamiany litery 'Ł' (bajt 0xFC w Mac Roman/Latin 2)
    na 'ü' w kodowaniu CP1250.
    """
    if b"\xfc" in raw_bytes and b"\xa3" not in raw_bytes:
        # Plik zapisany w kodowaniu Macintosh Latin-2 (gdzie 0xFC = 'Ł')
        return raw_bytes.decode("mac_latin2")
    elif b"\xa3" in raw_bytes:
        # Standardowy plik Windows CP1250 / ISO-8859-2 (gdzie 0xA3 = 'Ł')
        return raw_bytes.decode("cp1250")
    else:
        try:
            return raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return raw_bytes.decode("cp1250", errors="replace")


def parse_ewmapa_contours(filepath: str) -> List[Dict[str, Any]]:
    """
    Odczytuje i parsuje strukturę bloków geometrii konturów wyeksportowanych z EWMAPA.
    Format bloku:
      Linia 0: Nagłówek konturu (np. 23-1/RIVa)
      Linia 1: Współrzędne etykiety (środka) oraz atrybuty operatu
      Linia 2: Liczba punktów granicznych wielokąta N
      Linie 3..3+N-1: Punkty graniczne (ID, X, Y, X_oryg, Y_oryg, kod, justyfikacja...)
    """
    with open(filepath, "rb") as f:
        raw_bytes = f.read()

    content = decode_file_bytes(raw_bytes)
    lines = content.splitlines()

    contours = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue

        # Rozpoznanie początku bloku konturu:
        # Sprawdzamy czy linia i+1 zawiera współrzędne etykiety (liczby zmiennoprzecinkowe),
        # a linia i+2 jest liczbą całkowitą oznaczającą liczbę wierzchołków N.
        if i + 2 < len(lines):
            l1_parts = lines[i + 1].strip().split()
            l2_str = lines[i + 2].strip()
            if len(l1_parts) >= 4 and l2_str.isdigit():
                try:
                    float(l1_parts[0])
                    float(l1_parts[1])
                    n_pts = int(l2_str)
                    header = line
                    header_line_num = i + 1

                    points = []
                    point_ids = []
                    for p_idx in range(n_pts):
                        p_line_idx = i + 3 + p_idx
                        if p_line_idx < len(lines):
                            p_line = lines[p_line_idx].strip()
                            parts = p_line.split()
                            if len(parts) >= 3:
                                pt_id = parts[0]
                                x = float(parts[1])
                                y = float(parts[2])
                                points.append((x, y))
                                point_ids.append(pt_id)

                    contours.append({
                        "line_num": header_line_num,
                        "raw_header": header,
                        "n_pts_declared": n_pts,
                        "points": points,
                        "point_ids": point_ids,
                    })

                    i = i + 3 + n_pts
                    continue
                except (ValueError, IndexError):
                    pass
        i += 1

    return contours


# ==============================================================================
# MODUŁ OBLICZEŃ GEOMETRYCZNYCH
# ==============================================================================

def calculate_polygon_area_gauss(points: List[Tuple[float, float]]) -> float:
    """
    Oblicza pole powierzchni wielokąta ze współrzędnych płaskich prostokątnych (X, Y)
    przy użyciu wzoru Gaussa (wzór sznurowadłowy / Shoelace formula):
      2 * P = | sum_{i=0}^{n-1} (X_i * Y_{i+1} - X_{i+1} * Y_i) |
    """
    if len(points) < 3:
        return 0.0

    # Jeśli wielokąt ma jawnie powtórzony punkt końcowy, odcinamy duplikat
    pts = points[:-1] if (len(points) > 1 and points[0] == points[-1]) else points
    n = len(pts)
    if n < 3:
        return 0.0

    area_double = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area_double += (x1 * y2 - x2 * y1)

    return abs(area_double) / 2.0


# ==============================================================================
# MODUŁ WALIDACJI SKŁADNIOWEJ I SEMANTYCZNEJ
# ==============================================================================

def parse_header_syntax(header: str) -> Tuple[str, str, List[str]]:
    """
    Analizuje składnię nagłówka rekordu EWMAPA:
      Poprawny wzorzec: [ID_KONTURU]/[OZNACZENIE], np. 23-1/RIVa
    Wykrywa błędy:
      - Zastąpienie ukośnika spacją (np. '23-135 B')
      - Brak separatora / sklejony identyfikator i opis (np. '23-200ŁIII')
      - Błędy w formacie identyfikatora (np. '25 225/N', '25a-227/RIVa')
    """
    errors = []
    cid = ""
    copis = ""

    if "/" in header:
        parts = header.split("/", 1)
        cid = parts[0].strip()
        copis = parts[1].strip()
    elif " " in header:
        m = re.match(r"^(\S+)\s+(.+)$", header)
        if m:
            cid = m.group(1).strip()
            copis = m.group(2).strip()
            errors.append(f"Błąd składniowy nagłówka: spacja zamiast ukośnika \"/\" w \"{header}\"")
        else:
            cid = header
            errors.append(f"Błąd składniowy nagłówka: brak separatora \"/\" w \"{header}\"")
    else:
        m = re.match(r"^(\d+-[a-zA-Z0-9]+)(.+)$", header)
        if m:
            cid = m.group(1).strip()
            copis = m.group(2).strip()
            errors.append(f"Błąd składniowy nagłówka: sklejony identyfikator i oznaczenie (brak separatora \"/\") w \"{header}\"")
        else:
            cid = header
            errors.append(f"Błąd składniowy nagłówka: nierozpoznany format rekordu \"{header}\"")

    if not re.match(r"^\d+-\d+$", cid):
        errors.append(f"Nietypowy identyfikator konturu: \"{cid}\" (oczekiwano formatu: [nr_obrębu]-[nr_konturu])")

    return cid, copis, errors


def parse_and_validate_designation(opis: str) -> Dict[str, Any]:
    """
    Dokonuje pełnej analizy semantycznej oznaczenia konturu w modelu OFU-OZU-OZK:
      - Użytki bez klasyfikacji (np. B, dr, N)
      - Użytki proste podlegające klasyfikacji (np. RIVa, ŁIV, PsIII, LsV, LzIV)
      - Użytki złożone (np. S-RII, Br-RIIIb, Wsr-RVIz, W-RIIIb, Lzr-RVI)
    Wykrywa wszelkie naruszenia przepisów EGiB i gleboznawczej klasyfikacji gruntów.
    """
    errors = []
    ofu = None
    ozu = None
    ozk = None
    typ_uzytku = None

    # 1. Sprawdzenie grupy użytków niewymagających klasyfikacji
    if opis in OFU_BEZ_KLASYFIKACJI:
        return {
            "typ": "bez_klasyfikacji",
            "OFU": opis,
            "OZU": None,
            "OZK": None,
            "bledy": errors,
        }

    # 2. Wykrywanie błędów separatorów w oznaczeniu
    if " " in opis:
        errors.append(f"Błąd składniowy: niedozwolona spacja w oznaczeniu użytku \"{opis}\"")
    if "/" in opis:
        errors.append(f"Błąd składniowy: ukośnik zamiast łącznika \"-\" w oznaczeniu \"{opis}\"")

    opis_norm = opis.replace("/", "-").replace(" ", "-")

    # 3. Rozbicie na człon OFU oraz człon OZU+OZK
    if "-" in opis_norm:
        parts = [p for p in opis_norm.split("-") if p]
        if len(parts) == 2:
            ofu_raw, remainder = parts[0], parts[1]
        elif len(parts) > 2:
            errors.append(f"Błąd składniowy: zbyt wiele łączników \"-\" w oznaczeniu \"{opis}\"")
            ofu_raw, remainder = parts[0], "".join(parts[1:])
        else:
            ofu_raw, remainder = parts[0], ""
    else:
        ofu_raw = None
        remainder = opis_norm

    # 4. Wyodrębnienie klasy bonitacyjnej (OZK) z końcówki remainder
    # Klasy bonitacyjne: I, II, III, IIIa, IIIb, IV, IVa, IVb, V, VI, VIz
    m_klasa = re.search(r"(I{1,3}|IV|V|VI)([abcz])?$", remainder)
    if m_klasa:
        ozk = m_klasa.group(0)
        ozu_raw = remainder[:-len(ozk)]
    else:
        ozk = None
        ozu_raw = remainder

    if ofu_raw is None:
        ofu = ozu_raw
        ozu = ozu_raw
    else:
        ofu = ofu_raw
        ozu = ozu_raw

    typ_uzytku = "podlegajacy_klasyfikacji"

    # 5. Walidacja OZU (użytek podlegający klasyfikacji)
    if not ozu:
        errors.append(f"Brak symbolu OZU w oznaczeniu: \"{opis}\"")
    elif ozu not in OZU_LIST:
        if ozu in OFU_BEZ_KLASYFIKACJI:
            errors.append(f"Użytek \"{ozu}\" nie podlega klasyfikacji gleboznawczej – nie może posiadać OZU/OZK")
        elif ozu in OFU_ROLNICZE:
            errors.append(
                f"Symbol \"{ozu}\" jest rodzajem użytku (OFU), a nie użytkiem podlegającym klasyfikacji (OZU). "
                f"Dopuszczalne OZU to: {', '.join(sorted(OZU_LIST))}"
            )
        else:
            errors.append(f"Nieznany lub nieistniejący symbol OZU: \"{ozu}\"")

    # 6. Walidacja OZK (klasa bonitacyjna)
    if ozk is None:
        if ozu in OZU_LIST or ofu in OFU_ROLNICZE or ofu in OFU_LESNE:
            errors.append(f"Brak wymaganej klasy bonitacyjnej (OZK) dla użytku \"{opis}\"")
    else:
        if ozu in DOPUSZCZALNE_KLASY_DLA_OZU:
            if ozk not in DOPUSZCZALNE_KLASY_DLA_OZU[ozu]:
                errors.append(
                    f"Klasa bonitacyjna \"{ozk}\" jest niedozwolona dla OZU \"{ozu}\" "
                    f"(dopuszczalne: {', '.join(sorted(DOPUSZCZALNE_KLASY_DLA_OZU[ozu]))})"
                )

    # 7. Walidacja OFU (rodzaj użytku gruntowego)
    if not ofu:
        errors.append(f"Brak symbolu OFU w oznaczeniu: \"{opis}\"")
    elif ofu not in WSZYSTKIE_OFU:
        errors.append(f"Nieistniejący rodzaj użytku gruntowego OFU: \"{ofu}\"")
    elif ozu in DOPUSZCZALNE_OFU_DLA_OZU:
        if ofu not in DOPUSZCZALNE_OFU_DLA_OZU[ozu]:
            errors.append(
                f"Użytek OFU \"{ofu}\" jest niedopuszczalny na użytku OZU \"{ozu}\" "
                f"(dopuszczalne: {', '.join(sorted(DOPUSZCZALNE_OFU_DLA_OZU[ozu]))})"
            )

    return {
        "typ": typ_uzytku,
        "OFU": ofu,
        "OZU": ozu,
        "OZK": ozk,
        "bledy": errors,
    }


# ==============================================================================
# GŁÓWNY SILNIK KONTROLI PLIKU
# ==============================================================================

def verify_cadastral_file(filepath: str) -> Dict[str, Any]:
    """
    Przeprowadza kompleksową weryfikację pliku eksportu konturów z EWMAPA.
    Zwraca słownik ze statystykami i szczegółową listą zweryfikowanych obiektów.
    """
    raw_contours = parse_ewmapa_contours(filepath)

    results = []
    seen_ids: Dict[str, int] = {}
    total_area = 0.0
    area_by_ofu: Dict[str, float] = {}

    for c in raw_contours:
        line_num = c["line_num"]
        raw_header = c["raw_header"]
        points = c["points"]
        n_declared = c["n_pts_declared"]

        all_errors = []

        # 1. Składnia nagłówka
        cid, copis, h_errors = parse_header_syntax(raw_header)
        all_errors.extend(h_errors)

        # 2. Kontrola unikalności ID konturu w obrębie
        if cid:
            if cid in seen_ids:
                all_errors.append(
                    f"Zdublowany identyfikator konturu \"{cid}\" (poprzednio wystąpił w linii {seen_ids[cid]})"
                )
            else:
                seen_ids[cid] = line_num

        # 3. Semantyka i składnia oznaczenia użytku
        sem_res = parse_and_validate_designation(copis)
        all_errors.extend(sem_res["bledy"])

        ofu = sem_res["OFU"]
        ozu = sem_res["OZU"]
        ozk = sem_res["OZK"]

        # 4. Weryfikacja geometrii
        area = calculate_polygon_area_gauss(points)
        total_area += area

        if ofu:
            area_by_ofu[ofu] = area_by_ofu.get(ofu, 0.0) + area

        # Sprawdzenie domknięcia
        is_closed = (len(points) >= 2 and points[0] == points[-1])
        if not is_closed:
            all_errors.append("Wielokąt konturu nie jest jawnie domknięty (pierwszy wierzchołek != ostatni)")

        # Sprawdzenie liczby unikalnych wierzchołków
        unique_pts = set(points)
        if len(unique_pts) < 3:
            all_errors.append(f"Zbyt mała liczba unikalnych wierzchołków wielokąta ({len(unique_pts)} < 3)")

        # 5. Kontrola zgodności z art. 3 Ustawy o lasach (Ls >= 1000 m²)
        is_forest = (ozu == "Ls" or ofu == "Ls" or copis.startswith("Ls"))
        if is_forest and area < 1000.0:
            all_errors.append(
                f"Niezgodność z art. 3 ust. 1 pkt 1 Ustawy o lasach: kontur leśny (Ls) posiada powierzchnię "
                f"{area:.2f} m² (< 1000 m² / 0.10 ha)"
            )

        status = "BŁĄD" if all_errors else "POPRAWNY"

        results.append({
            "line_num": line_num,
            "header": raw_header,
            "id": cid,
            "opis": copis,
            "OFU": ofu,
            "OZU": ozu,
            "OZK": ozk,
            "n_pts": len(points),
            "area_m2": area,
            "status": status,
            "errors": all_errors,
        })

    valid_count = sum(1 for r in results if r["status"] == "POPRAWNY")
    invalid_count = len(results) - valid_count

    return {
        "filepath": filepath,
        "total_contours": len(results),
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "total_area_m2": total_area,
        "area_by_ofu": area_by_ofu,
        "results": results,
    }


# ==============================================================================
# MODUŁ GENEROWANIA RAPORTÓW (KONSOLA I PLIK)
# ==============================================================================

def print_summary_report(data: Dict[str, Any], output_report_path: Optional[str] = None):
    """
    Formatuje i wyświetla szczegółowy raport weryfikacji w konsoli,
    opcjonalnie zapisując go do pliku tekstowego.
    """
    lines = []

    def log(text: str = ""):
        lines.append(text)
        print(text)

    log("=" * 85)
    log(f"RAPORT Z KONTROLI POPRAWNOŚCI DANYCH KATASTRALNYCH (EWMAPA)")
    log(f"Plik wejściowy: {os.path.basename(data['filepath'])}")
    log("=" * 85)
    log(f"Całkowita liczba wczytanych konturów: {data['total_contours']}")
    log(f"  - Kontury w 100% poprawne:          {data['valid_count']} ({data['valid_count']/data['total_contours']*100:.1f}%)")
    log(f"  - Kontury zawierające błędy/uwagi:  {data['invalid_count']} ({data['invalid_count']/data['total_contours']*100:.1f}%)")
    log(f"Łączna powierzchnia konturów:         {data['total_area_m2']:.2f} m² ({data['total_area_m2']/10000:.4f} ha)")
    log("-" * 85)

    log("\nZESTAWIENIE POWIERZCHNI WEDŁUG RODZAJÓW UŻYTKÓW (OFU):")
    log(f"{'OFU':<8} | {'Powierzchnia [m²]':>18} | {'Powierzchnia [ha]':>18} | {'Udział [%]':>10}")
    log("-" * 62)
    for ofu, p_m2 in sorted(data["area_by_ofu"].items(), key=lambda x: x[1], reverse=True):
        p_ha = p_m2 / 10000.0
        pct = (p_m2 / data["total_area_m2"]) * 100.0 if data["total_area_m2"] > 0 else 0
        log(f"{ofu:<8} | {p_m2:>18.2f} | {p_ha:>18.4f} | {pct:>9.2f}%")

    log("\n" + "=" * 85)
    log("SZCZEGÓŁOWY WYKAZ WYKRYTYCH BŁĘDÓW I NIEZGODNOŚCI:")
    log("=" * 85)

    error_idx = 1
    for r in data["results"]:
        if r["status"] == "BŁĄD":
            log(f"{error_idx:2d}. Linia {r['line_num']:4d} | ID: {r['id']:<10} | Nagłówek: \"{r['header']}\" | Pole: {r['area_m2']:.2f} m²")
            log(f"    OFU: {str(r['OFU']):<6} | OZU: {str(r['OZU']):<6} | OZK: {str(r['OZK']):<6}")
            for err in r["errors"]:
                log(f"    [!] {err}")
            log("-" * 85)
            error_idx += 1

    if output_report_path:
        with open(output_report_path, "w", encoding="utf-8") as rf:
            rf.write("\n".join(lines))
        print(f"\n[OK] Raport tekstowy zapisano do: {output_report_path}")


# ==============================================================================
# PUNKT STARTOWY PROGRAMU (CLI)
# ==============================================================================

def main():
    # Domyślny plik lub plik wskazany przez parametr CLI
    default_file = "Kontury_eksport_dz.txt"
    control_file = "kontrolny_plik.txt"

    if len(sys.argv) > 1:
        target_file = sys.argv[1]
    else:
        target_file = default_file

    if not os.path.exists(target_file):
        print(f"[BŁĄD] Plik \"{target_file}\" nie istnieje w katalogu bieżącym.")
        sys.exit(1)

    # Weryfikacja wskazanego pliku
    report_file = f"raport_{os.path.splitext(os.path.basename(target_file))[0]}.txt"
    data = verify_cadastral_file(target_file)
    print_summary_report(data, output_report_path=report_file)

    # Jeśli uruchomiono bez argumentów i istnieje plik kontrolny, wykonajmy analizę porównawczą obu!
    if len(sys.argv) == 1 and os.path.exists(control_file) and target_file != control_file:
        print("\n" + "#" * 85)
        print("WYKONYWANIE AUTOMATYCZNEJ WERYFIKACJI PLIKU KONTROLNEGO DLA PORÓWNANIA...")
        print("#" * 85 + "\n")
        control_report_file = f"raport_{os.path.splitext(os.path.basename(control_file))[0]}.txt"
        data_ctrl = verify_cadastral_file(control_file)
        print_summary_report(data_ctrl, output_report_path=control_report_file)


if __name__ == "__main__":
    main()
