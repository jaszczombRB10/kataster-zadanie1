import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import os
import io
import re

# Import funkcji walidacyjnych z Zadanie_1
from Zadanie_1 import (
    decode_file_bytes,
    parse_ewmapa_contours,
    calculate_polygon_area_gauss,
    parse_header_syntax,
    parse_and_validate_designation,
    verify_cadastral_file,
    OFU_ROLNICZE,
    OFU_LESNE,
    OFU_BEZ_KLASYFIKACJI,
    OZU_LIST,
    DOPUSZCZALNE_OFU_DLA_OZU,
    DOPUSZCZALNE_KLASY_DLA_OZU
)

# Konfiguracja strony Streamlit
st.set_page_config(
    page_title="Weryfikator Konturów EWMAPA | ZSK PW",
    page_icon="🗺️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Stylizacja CSS dla nowoczesnego wyglądu
st.markdown("""
<style>
    .metric-card {
        background-color: #f8f9fa;
        border-radius: 8px;
        padding: 15px;
        border-left: 5px solid #1f77b4;
        box-shadow: 0 2px 4px rgba(0,0,0,0.05);
    }
    .badge-error {
        background-color: #ffebee;
        color: #c62828;
        padding: 4px 8px;
        border-radius: 4px;
        font-weight: 600;
    }
    .badge-ok {
        background-color: #e8f5e9;
        color: #2e7d32;
        padding: 4px 8px;
        border-radius: 4px;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)


def parse_and_verify_uploaded_file(file_bytes: bytes, filename: str, min_forest_area: float = 1000.0) -> dict:
    """Weryfikuje zawartość pliku przekazanego w bajtach."""
    content = decode_file_bytes(file_bytes)
    lines = content.splitlines()

    contours = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue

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

    results = []
    seen_ids = {}
    total_area = 0.0
    area_by_ofu = {}

    for c in contours:
        line_num = c["line_num"]
        raw_header = c["raw_header"]
        points = c["points"]

        all_errors = []

        cid, copis, h_errors = parse_header_syntax(raw_header)
        all_errors.extend(h_errors)

        if cid:
            if cid in seen_ids:
                all_errors.append(f"Zdublowany identyfikator konturu \"{cid}\" (poprzednio w linii {seen_ids[cid]})")
            else:
                seen_ids[cid] = line_num

        sem_res = parse_and_validate_designation(copis)
        all_errors.extend(sem_res["bledy"])

        ofu = sem_res["OFU"]
        ozu = sem_res["OZU"]
        ozk = sem_res["OZK"]

        area = calculate_polygon_area_gauss(points)
        total_area += area

        if ofu:
            area_by_ofu[ofu] = area_by_ofu.get(ofu, 0.0) + area

        is_closed = (len(points) >= 2 and points[0] == points[-1])
        if not is_closed:
            all_errors.append("Wielokąt konturu nie jest jawnie domknięty (początek != koniec)")

        unique_pts = set(points)
        if len(unique_pts) < 3:
            all_errors.append(f"Zbyt mała liczba unikalnych wierzchołków ({len(unique_pts)} < 3)")

        is_forest = (ozu == "Ls" or ofu == "Ls" or copis.startswith("Ls"))
        if is_forest and area < min_forest_area:
            all_errors.append(
                f"Niezgodność z art. 3 Ustawy o lasach: powierzchnia lasu Ls = {area:.2f} m² (< {min_forest_area:.0f} m² / 0.10 ha)"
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
            "area_ha": area / 10000.0,
            "status": status,
            "errors": all_errors,
            "points": points,
            "point_ids": c["point_ids"]
        })

    valid_count = sum(1 for r in results if r["status"] == "POPRAWNY")
    invalid_count = len(results) - valid_count

    return {
        "filepath": filename,
        "total_contours": len(results),
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "total_area_m2": total_area,
        "area_by_ofu": area_by_ofu,
        "results": results,
    }


def create_cadastral_map_plotly(results: list, color_by: str = "status") -> go.Figure:
    """Tworzy interaktywną mapę wektorową konturów w Plotly."""
    fig = go.Figure()

    # Kolory dla rodzajów użytków wg standardów kartograficznych EGiB
    ofu_colors = {
        "R": "#D7B56D",    # orne - ochra / piaskowy
        "Ł": "#81C784",    # łąki - jasnozielony
        "Ps": "#A5D6A7",   # pastwiska - trawiasty
        "Ls": "#2E7D32",   # lasy - ciemnozielony
        "Lz": "#4CAF50",   # zadrzewienia - zielony
        "Lzr": "#66BB6A",
        "S": "#FFB74D",    # sady - pomarańczowy
        "Br": "#BCAAA4",   # zagrodowa - szarobrązowy
        "B": "#EF5350",    # mieszkaniowa - czerwony
        "Ba": "#AB47BC",   # przemysłowa - fiolet
        "Bi": "#EC407A",   # inne zabudowane - róż
        "Bp": "#FFA726",
        "Bz": "#26A69A",   # rekreacja - turkus
        "dr": "#78909C",   # drogi - szaroniebieski
        "W": "#42A5F5",    # rowy - błękit
        "Wsr": "#29B6F6",  # stawy - jasnoniebieski
        "Wp": "#1E88E5",   # wody płynące - niebieski
        "Ws": "#1976D2",   # wody stojące - głęboki błękit
        "N": "#B0BEC5",    # nieużytki - szary
        "K": "#8D6E63",    # kopalne - brąz
        "Tk": "#546E7A",   # kolej
        "Ti": "#607D8B",
        "Tp": "#90A4AE",
        "Tr": "#CFD8DC",
    }

    for item in results:
        pts = item["points"]
        if not pts:
            continue

        # W EWMAPA / geodezji współrzędne to często: X (północ), Y (wschód)
        # Na wykresie kartezjańskim: Oś pozioma = Y (wschód), Oś pionowa = X (północ)
        xs = [p[1] for p in pts]
        ys = [p[0] for p in pts]

        # Domknięcie do rysowania
        if (xs[0], ys[0]) != (xs[-1], ys[-1]):
            xs.append(xs[0])
            ys.append(ys[0])

        is_error = (item["status"] == "BŁĄD")
        err_text = "<br>".join(item["errors"]) if is_error else "Brak błędów (dane poprawne)"

        hover_info = (
            f"<b>Kontur: {item['id']}</b><br>"
            f"Oznaczenie: <b>{item['opis']}</b><br>"
            f"OFU: {item['OFU']} | OZU: {item['OZU']} | OZK: {item['OZK']}<br>"
            f"Pole: {item['area_m2']:.2f} m² ({item['area_ha']:.4f} ha)<br>"
            f"Wierzchołków: {item['n_pts']}<br>"
            f"Status: <b>{'BŁĄD' if is_error else 'POPRAWNY'}</b><br>"
            f"{'<b>Uwagi:</b><br>' + err_text if is_error else ''}"
        )

        if color_by == "status":
            fill_color = "rgba(239, 83, 80, 0.45)" if is_error else "rgba(76, 175, 80, 0.35)"
            line_color = "#c62828" if is_error else "#2e7d32"
            line_width = 2.5 if is_error else 1.2
        else:
            c = ofu_colors.get(item["OFU"], "#9E9E9E")
            fill_color = f"rgba({int(c[1:3], 16)}, {int(c[3:5], 16)}, {int(c[5:7], 16)}, 0.4)"
            line_color = "#c62828" if is_error else "#37474F"
            line_width = 3.0 if is_error else 1.0

        fig.add_trace(go.Scatter(
            x=xs,
            y=ys,
            mode='lines',
            fill='toself',
            fillcolor=fill_color,
            line=dict(color=line_color, width=line_width),
            hoverinfo='text',
            hovertext=hover_info,
            name=f"{item['id']} ({item['opis']})",
            showlegend=False
        ))

    fig.update_layout(
        title="Interaktywna Mapa Konturów Klasyfikacyjnych i Użytków Gruntowych",
        xaxis=dict(title="Współrzędna Y [Wschód, m]", scaleanchor="y", scaleratio=1),
        yaxis=dict(title="Współrzędna X [Północ, m]"),
        hovermode="closest",
        margin=dict(l=20, r=20, t=50, b=20),
        height=680,
        plot_bgcolor="#fcfcfc"
    )

    return fig


# ==============================================================================
# GŁÓWNA APLIKACJA
# ==============================================================================

def main():
    st.title("🗺️ Kataster – System Kontroli Danych Klasyfikacyjnych")
    st.caption("Przedmiot: **Zinformatyzowane Systemy Katastralne (ZSK)** | Wydział Geodezji i Kartografii Politechniki Warszawskiej")

    # Pasek boczny (Sidebar)
    st.sidebar.image("https://upload.wikimedia.org/wikipedia/commons/thumb/6/66/Herb_Politechniki_Warszawskiej.svg/300px-Herb_Politechniki_Warszawskiej.svg.png", width=80)
    st.sidebar.header("Konfiguracja Weryfikacji")

    # Wybór źródła danych
    source_option = st.sidebar.radio(
        "Wybierz plik danych do analizy:",
        ["Główny plik zadania (Kontury_eksport_dz.txt)", "Plik kontrolny (kontrolny_plik.txt)", "Wgraj własny plik tekstowy"]
    )

    file_bytes = None
    selected_filename = ""

    if source_option == "Główny plik zadania (Kontury_eksport_dz.txt)":
        selected_filename = "Kontury_eksport_dz.txt"
        if os.path.exists(selected_filename):
            with open(selected_filename, "rb") as f:
                file_bytes = f.read()
    elif source_option == "Plik kontrolny (kontrolny_plik.txt)":
        selected_filename = "kontrolny_plik.txt"
        if os.path.exists(selected_filename):
            with open(selected_filename, "rb") as f:
                file_bytes = f.read()
    else:
        uploaded_file = st.sidebar.file_uploader("Wybierz plik tekstowy (.txt)", type=["txt"])
        if uploaded_file is not None:
            file_bytes = uploaded_file.read()
            selected_filename = uploaded_file.name

    min_forest_area = st.sidebar.number_input(
        "Min. powierzchnia lasu Ls [m²] (art. 3 ustawy o lasach):",
        value=1000.0,
        step=100.0,
        help="Zgodnie z art. 3 ust. 1 pkt 1 Ustawy z dnia 28 września 1991 r. o lasach zwarta powierzchnia lasu wynosi co najmniej 0,10 ha (1000 m²)."
    )

    if not file_bytes:
        st.warning("Wybierz lub wgraj poprawny plik z danymi konturów EWMAPA.")
        return

    # Przeprowadzenie analizy
    data = parse_and_verify_uploaded_file(file_bytes, selected_filename, min_forest_area=min_forest_area)
    df_results = pd.DataFrame(data["results"])

    # Statystyki w sidebarze
    st.sidebar.markdown("---")
    st.sidebar.subheader("Szybki Przegląd")
    st.sidebar.write(f"📁 **Plik:** `{selected_filename}`")
    st.sidebar.write(f"🔢 **Kontury łącznie:** `{data['total_contours']}`")
    st.sidebar.write(f"✅ **Poprawne:** `{data['valid_count']}` ({data['valid_count']/data['total_contours']*100:.1f}%)")
    st.sidebar.write(f"❌ **Z błędami:** `{data['invalid_count']}` ({data['invalid_count']/data['total_contours']*100:.1f}%)")
    st.sidebar.write(f"📐 **Powierzchnia:** `{data['total_area_m2']/10000:.2f} ha`")

    # Zakładki w głównym oknie
    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "📊 Podsumowanie i Statystyki",
        "🗺️ Interaktywna Mapa Konturów",
        "📋 Rejestr Błędów i Uwagi",
        "📑 Pełna Tabela Danych",
        "💾 Eksport i Raporty"
    ])

    # ---------------- TAB 1: PODSUMOWANIE ----------------
    with tab1:
        st.subheader("Wskaźniki Jakości Zbioru Danych Katastralnych")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Wszystkie Kontury", data["total_contours"])
        c1.metric("Łączna Powierzchnia", f"{data['total_area_m2']/10000:.4f} ha")
        
        c2.metric("Kontury Poprawne", data["valid_count"], f"{data['valid_count']/data['total_contours']*100:.1f}%")
        c3.metric("Kontury Błędne", data["invalid_count"], f"-{data['invalid_count']/data['total_contours']*100:.1f}%", delta_color="inverse")
        
        # Wykrycie małych lasów
        forest_errors = [
            r for r in data["results"]
            if any("art. 3 Ustawy o lasach" in e for e in r["errors"])
        ]
        c4.metric("Niezgodności Ls < 1000m²", len(forest_errors))

        st.markdown("---")
        col_chart1, col_chart2 = st.columns([1, 1])

        with col_chart1:
            st.markdown("##### Struktura Powierzchniowa Użytków Gruntowych (OFU)")
            df_ofu = pd.DataFrame([
                {"OFU": k, "Powierzchnia_ha": v / 10000.0, "Udzial_proc": (v / data["total_area_m2"]) * 100.0}
                for k, v in data["area_by_ofu"].items()
            ]).sort_values("Powierzchnia_ha", ascending=False)

            fig_pie = px.pie(
                df_ofu,
                names="OFU",
                values="Powierzchnia_ha",
                hole=0.4,
                title="Udział rodzajów użytków gruntowych (OFU)"
            )
            fig_pie.update_traces(textposition='inside', textinfo='percent+label')
            st.plotly_chart(fig_pie, use_container_width=True)

        with col_chart2:
            st.markdown("##### Zestawienie Powierzchni Użytków [ha]")
            fig_bar = px.bar(
                df_ofu.head(10),
                x="OFU",
                y="Powierzchnia_ha",
                text="Powierzchnia_ha",
                labels={"Powierzchnia_ha": "Powierzchnia [ha]", "OFU": "Rodzaj Użytku (OFU)"},
                color="Powierzchnia_ha",
                color_continuous_scale="Viridis",
                title="Top 10 Użytków pod względem powierzchni"
            )
            fig_bar.update_traces(texttemplate='%{text:.2f} ha', textposition='outside')
            st.plotly_chart(fig_bar, use_container_width=True)

        if forest_errors:
            st.error(f"⚠️ **Wykryto naruszenie definicji lasu (art. 3 ust. 1 pkt 1 Ustawy o lasach):**")
            for fe in forest_errors:
                st.write(f"- Kontur **{fe['id']}** ({fe['opis']}) w linii `{fe['line_num']}`: Powierzchnia = **{fe['area_m2']:.2f} m²** (mniej niż minimalne 1000 m² / 0,10 ha).")

    # ---------------- TAB 2: INTERAKTYWNA MAPA ----------------
    with tab2:
        st.subheader("Wektorowy Podgląd Przestrzenny Konturów")
        st.info("💡 **Wskazówka:** Użyj myszki, aby przybliżać (zoom), przesuwać mapę (pan) i najeżdżać kursorem na wielokąty w celu inspekcji atrybutów i błędów.")

        col_m1, col_m2 = st.columns([2, 1])
        with col_m1:
            color_mode = st.radio(
                "Sposób kolorowania konturów na mapie:",
                ["Wg Statusu (Zielony = Poprawny, Czerwony = Błąd)", "Wg Rodzaju Użytku OFU"],
                horizontal=True
            )
        with col_m2:
            filter_mode = st.selectbox(
                "Wyświetlane obiekty:",
                ["Wszystkie kontury", "Tylko kontury z błędami", "Tylko kontury poprawne"]
            )

        map_results = data["results"]
        if filter_mode == "Tylko kontury z błędami":
            map_results = [r for r in map_results if r["status"] == "BŁĄD"]
        elif filter_mode == "Tylko kontury poprawne":
            map_results = [r for r in map_results if r["status"] == "POPRAWNY"]

        mode_key = "status" if "Status" in color_mode else "ofu"
        fig_map = create_cadastral_map_plotly(map_results, color_by=mode_key)
        st.plotly_chart(fig_map, use_container_width=True)

    # ---------------- TAB 3: REJESTR BŁĘDÓW ----------------
    with tab3:
        st.subheader(f"Szczegółowy Rejestr Wykrytych Błędów ({data['invalid_count']} obiektów)")

        if data["invalid_count"] == 0:
            st.success("🎉 Wszystkie kontury w pliku są w 100% zgodne z przepisami i geometrią!")
        else:
            search_err = st.text_input("Filtruj błędy po ID lub treści błędu:", "")

            filtered_errors = [r for r in data["results"] if r["status"] == "BŁĄD"]
            if search_err:
                filtered_errors = [
                    r for r in filtered_errors
                    if search_err.lower() in r["id"].lower()
                    or search_err.lower() in r["opis"].lower()
                    or any(search_err.lower() in e.lower() for e in r["errors"])
                ]

            for idx, r in enumerate(filtered_errors, start=1):
                with st.expander(f"{idx}. Kontur: {r['id']} | Oznaczenie: \"{r['opis']}\" (Linia {r['line_num']}) – {len(r['errors'])} uwag"):
                    c_info1, c_info2 = st.columns([1, 1])
                    with c_info1:
                        st.write(f"• **Nagłówek surowy:** `{r['header']}`")
                        st.write(f"• **Rozpoznane OFU:** `{r['OFU']}` | **OZU:** `{r['OZU']}` | **OZK:** `{r['OZK']}`")
                        st.write(f"• **Pole powierzchni:** `{r['area_m2']:.2f} m²` (`{r['area_ha']:.4f} ha`)")
                        st.write(f"• **Liczba punktów:** `{r['n_pts']}`")
                    with c_info2:
                        st.markdown("**Wykryte niezgodności:**")
                        for err in r["errors"]:
                            st.markdown(f"- ❌ <span class='badge-error'>{err}</span>", unsafe_allow_html=True)

    # ---------------- TAB 4: PEŁNA TABELA ----------------
    with tab4:
        st.subheader("Pełna Baza Konturów Klasyfikacyjnych")
        status_filter = st.multiselect("Filtruj status:", ["POPRAWNY", "BŁĄD"], default=["POPRAWNY", "BŁĄD"])

        df_display = df_results[df_results["status"].isin(status_filter)].copy()
        df_display["bledy_opis"] = df_display["errors"].apply(lambda x: "; ".join(x) if x else "-")

        table_cols = ["id", "line_num", "opis", "OFU", "OZU", "OZK", "area_m2", "area_ha", "n_pts", "status", "bledy_opis"]
        st.dataframe(
            df_display[table_cols].rename(columns={
                "id": "ID Konturu",
                "line_num": "Nr Linii",
                "opis": "Oznaczenie",
                "area_m2": "Powierzchnia [m²]",
                "area_ha": "Powierzchnia [ha]",
                "n_pts": "Wierzchołki",
                "status": "Status",
                "bledy_opis": "Wykryte Niezgodności"
            }),
            use_container_width=True,
            height=500
        )

    # ---------------- TAB 5: EKSPORT I RAPORTY ----------------
    with tab5:
        st.subheader("Pobieranie Raportów i Zestawień")

        # 1. Raport tekstowy TXT
        report_txt = io.StringIO()
        report_txt.write("=" * 85 + "\n")
        report_txt.write(f"RAPORT Z KONTROLI POPRAWNOŚCI DANYCH KATASTRALNYCH (EWMAPA)\n")
        report_txt.write(f"Plik wejściowy: {selected_filename}\n")
        report_txt.write("=" * 85 + "\n")
        report_txt.write(f"Całkowita liczba konturów: {data['total_contours']}\n")
        report_txt.write(f"  - Poprawne:   {data['valid_count']} ({data['valid_count']/data['total_contours']*100:.1f}%)\n")
        report_txt.write(f"  - Z błędami:  {data['invalid_count']} ({data['invalid_count']/data['total_contours']*100:.1f}%)\n")
        report_txt.write(f"Łączna powierzchnia: {data['total_area_m2']:.2f} m² ({data['total_area_m2']/10000:.4f} ha)\n\n")

        report_txt.write("WYKAZ BŁĘDÓW:\n" + "-" * 85 + "\n")
        err_no = 1
        for r in data["results"]:
            if r["status"] == "BŁĄD":
                report_txt.write(f"{err_no:2d}. Linia {r['line_num']:4d} | ID: {r['id']:<10} | Nagłówek: \"{r['header']}\" | Pole: {r['area_m2']:.2f} m²\n")
                for e in r["errors"]:
                    report_txt.write(f"    [!] {e}\n")
                report_txt.write("-" * 85 + "\n")
                err_no += 1

        st.download_button(
            label="📥 Pobierz Oficjalny Raport Tekstowy (.txt)",
            data=report_txt.getvalue().encode("utf-8"),
            file_name=f"raport_{os.path.splitext(selected_filename)[0]}.txt",
            mime="text/plain"
        )

        # 2. Tabela CSV
        csv_buffer = io.StringIO()
        df_export = df_results[["id", "line_num", "header", "opis", "OFU", "OZU", "OZK", "area_m2", "area_ha", "n_pts", "status"]].copy()
        df_export["bledy"] = df_results["errors"].apply(lambda x: "; ".join(x))
        df_export.to_csv(csv_buffer, index=False, sep=";", encoding="utf-8-sig")

        st.download_button(
            label="📥 Pobierz Tabelę Konturów jako CSV (.csv dla Excel)",
            data=csv_buffer.getvalue().encode("utf-8-sig"),
            file_name=f"kontury_{os.path.splitext(selected_filename)[0]}.csv",
            mime="text/csv"
        )

        # 3. Poprawiony plik EWMAPA
        st.markdown("---")
        st.markdown("##### Eksport Poprawionego Pliku EWMAPA")
        st.write("Generuje plik w formacie EWMAPA, w którym automatycznie skorygowano błędy składniowe nagłówków (zamiana spacji na '/', standaryzacja łączników).")

        corrected_buffer = io.StringIO()
        with open(selected_filename if os.path.exists(selected_filename) else "Kontury_eksport_dz.txt", "rb") as f:
            raw = f.read()
        raw_lines = decode_file_bytes(raw).splitlines()

        # Generowanie poprawionej wersji
        c_map = {r["line_num"]: r for r in data["results"]}
        line_idx = 1
        for l in raw_lines:
            if line_idx in c_map:
                r_item = c_map[line_idx]
                clean_header = f"{r_item['id']}/{r_item['opis'].replace(' ', '-').replace('/', '-')}"
                corrected_buffer.write(f"                 {clean_header}\n")
            else:
                corrected_buffer.write(l + "\n")
            line_idx += 1

        st.download_button(
            label="📥 Pobierz Poprawiony Plik EWMAPA (.txt)",
            data=corrected_buffer.getvalue().encode("cp1250", errors="replace"),
            file_name=f"skorygowany_{selected_filename}",
            mime="text/plain"
        )


if __name__ == "__main__":
    main()
