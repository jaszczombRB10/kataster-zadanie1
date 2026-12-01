/**
 * Weryfikator konturów klasyfikacyjnych i użytków gruntowych (EWMAPA)
 * Przedmiot: Zinformatyzowane systemy katastralne (ZSK), WGiK PW
 * Logika w 100% spójna z Zadanie_1.py oraz app.py
 */

(function (root) {
    "use strict";

    // =========================================================================
    // SŁOWNIKI KATASTRALNE (EGiB 2021 + Gleboznawcza Klasyfikacja Gruntów)
    // =========================================================================

    const OZU_LIST = new Set(["R", "Ł", "Ps", "Ls", "Lz"]);
    const OFU_ROLNICZE = new Set(["R", "Ł", "Ps", "S", "Br", "Lzr", "Wsr", "W"]);
    const OFU_LESNE = new Set(["Ls", "Lz"]);
    const OFU_BEZ_KLASYFIKACJI = new Set([
        "N", "B", "Ba", "Bi", "Bp", "Bz", "K",
        "dr", "Tk", "Ti", "Tp", "Wp", "Ws", "Tr"
    ]);
    const WSZYSTKIE_OFU = new Set([
        ...OFU_ROLNICZE,
        ...OFU_LESNE,
        ...OFU_BEZ_KLASYFIKACJI
    ]);

    const DOPUSZCZALNE_OFU_DLA_OZU = {
        "R":  new Set(["R", "S", "Br", "Wsr", "W", "Lzr"]),
        "Ł":  new Set(["Ł", "S", "Br", "Wsr", "W", "Lzr"]),
        "Ps": new Set(["Ps", "S", "Br", "Wsr", "W", "Lzr"]),
        "Ls": new Set(["Ls"]),
        "Lz": new Set(["Lz"])
    };

    const DOPUSZCZALNE_KLASY_DLA_OZU = {
        "R":  new Set(["I", "II", "IIIa", "IIIb", "IVa", "IVb", "V", "VI", "VIz"]),
        "Ł":  new Set(["I", "II", "III", "IV", "V", "VI"]),
        "Ps": new Set(["I", "II", "III", "IV", "V", "VI"]),
        "Ls": new Set(["I", "II", "III", "IV", "V", "VI"]),
        "Lz": new Set(["I", "II", "III", "IV", "V", "VI"])
    };

    // Mapa bajtów Macintosh Latin 2 (x-mac-ce) -> Unicode dla znaków polskich i typowych
    const MAC_LATIN2_POLISH = {
        0x84: "Ą", 0x88: "ą",
        0x8C: "Ć", 0x8D: "ć",
        0xA2: "Ę", 0xAB: "ę",
        0xFC: "Ł", 0xB8: "ł",
        0xC1: "Ń", 0xC4: "ń",
        0xEE: "Ó", 0x97: "ó",
        0xE5: "Ś", 0xE6: "ś",
        0xEA: "Ź", 0xEB: "ź",
        0xFB: "Ź", 0xFD: "Ż",
        0xFF: "ż"
    };

    // Kodowanie Unicode -> Windows-1250 dla eksportu pliku EWMAPA
    const POLISH_TO_CP1250 = {
        "Ą": 0xA5, "ą": 0xB9,
        "Ć": 0xC6, "ć": 0xE6,
        "Ę": 0xCA, "ę": 0xEA,
        "Ł": 0xA3, "ł": 0xB3,
        "Ń": 0xD1, "ń": 0xF1,
        "Ó": 0xD3, "ó": 0xF3,
        "Ś": 0x8C, "ś": 0x9C,
        "Ź": 0x8F, "ź": 0x9F,
        "Ż": 0xAF, "ż": 0xBF
    };

    // =========================================================================
    // DEKODOWANIE I PARSOWANIE EWMAPA
    // =========================================================================

    function decodeFileBytes(uint8Array) {
        let hasFC = false;
        let hasA3 = false;
        for (let i = 0; i < uint8Array.length; i++) {
            if (uint8Array[i] === 0xFC) hasFC = true;
            if (uint8Array[i] === 0xA3) hasA3 = true;
            if (hasFC && hasA3) break;
        }

        if (hasFC && !hasA3) {
            // Plik zapisany w kodowaniu Mac Latin 2 (gdzie 0xFC = 'Ł')
            const chunks = [];
            for (let i = 0; i < uint8Array.length; i++) {
                const b = uint8Array[i];
                if (b < 0x80) {
                    chunks.push(String.fromCharCode(b));
                } else if (MAC_LATIN2_POLISH[b]) {
                    chunks.push(MAC_LATIN2_POLISH[b]);
                } else {
                    chunks.push(String.fromCharCode(b));
                }
            }
            return chunks.join("");
        }

        if (hasA3) {
            return new TextDecoder("windows-1250").decode(uint8Array);
        }

        try {
            return new TextDecoder("utf-8", { fatal: true }).decode(uint8Array);
        } catch (_err) {
            return new TextDecoder("windows-1250").decode(uint8Array);
        }
    }

    function encodeCp1250(str) {
        const bytes = new Uint8Array(str.length);
        for (let i = 0; i < str.length; i++) {
            const ch = str[i];
            const code = ch.charCodeAt(0);
            if (code < 0x80) {
                bytes[i] = code;
            } else if (POLISH_TO_CP1250[ch] !== undefined) {
                bytes[i] = POLISH_TO_CP1250[ch];
            } else {
                bytes[i] = 0x3F; // '?'
            }
        }
        return bytes;
    }

    function parseEwmapaContours(content) {
        const lines = content.split(/\r?\n/);
        const contours = [];
        let i = 0;

        while (i < lines.length) {
            const line = lines[i].trim();
            if (!line) {
                i += 1;
                continue;
            }

            if (i + 2 < lines.length) {
                const l1Parts = lines[i + 1].trim().split(/\s+/);
                const l2Str = lines[i + 2].trim();
                if (l1Parts.length >= 4 && /^\d+$/.test(l2Str)) {
                    const fx0 = Number(l1Parts[0]);
                    const fx1 = Number(l1Parts[1]);
                    if (Number.isFinite(fx0) && Number.isFinite(fx1)) {
                        const nPts = parseInt(l2Str, 10);
                        const header = line;
                        const headerLineNum = i + 1;
                        const points = [];
                        const pointIds = [];

                        for (let pIdx = 0; pIdx < nPts; pIdx++) {
                            const pLineIdx = i + 3 + pIdx;
                            if (pLineIdx < lines.length) {
                                const pLine = lines[pLineIdx].trim();
                                const parts = pLine.split(/\s+/);
                                if (parts.length >= 3) {
                                    const ptId = parts[0];
                                    const x = parseFloat(parts[1]);
                                    const y = parseFloat(parts[2]);
                                    if (Number.isFinite(x) && Number.isFinite(y)) {
                                        points.push([x, y]);
                                        pointIds.push(ptId);
                                    }
                                }
                            }
                        }

                        contours.push({
                            line_num: headerLineNum,
                            raw_header: header,
                            n_pts_declared: nPts,
                            points,
                            point_ids: pointIds
                        });

                        i = i + 3 + nPts;
                        continue;
                    }
                }
            }
            i += 1;
        }

        return contours;
    }

    // =========================================================================
    // OBLICZENIA GEOMETRYCZNE (WZÓR GAUSSA)
    // =========================================================================

    function calculatePolygonAreaGauss(points) {
        if (points.length < 3) return 0.0;
        const first = points[0];
        const last = points[points.length - 1];
        const isClosedDup = points.length > 1 && first[0] === last[0] && first[1] === last[1];
        const pts = isClosedDup ? points.slice(0, -1) : points;
        const n = pts.length;
        if (n < 3) return 0.0;

        let areaDouble = 0.0;
        for (let i = 0; i < n; i++) {
            const [x1, y1] = pts[i];
            const [x2, y2] = pts[(i + 1) % n];
            areaDouble += (x1 * y2 - x2 * y1);
        }
        return Math.abs(areaDouble) / 2.0;
    }

    // =========================================================================
    // WALIDACJA SKŁADNIOWA I SEMANTYCZNA (OFU-OZU-OZK)
    // =========================================================================

    function parseHeaderSyntax(header) {
        const errors = [];
        let cid = "";
        let copis = "";

        const slashIdx = header.indexOf("/");
        if (slashIdx !== -1) {
            cid = header.slice(0, slashIdx).trim();
            copis = header.slice(slashIdx + 1).trim();
        } else if (header.includes(" ")) {
            const m = header.match(/^(\S+)\s+(.+)$/);
            if (m) {
                cid = m[1].trim();
                copis = m[2].trim();
                errors.push(`Błąd składniowy nagłówka: spacja zamiast ukośnika "/" w "${header}"`);
            } else {
                cid = header;
                errors.push(`Błąd składniowy nagłówka: brak separatora "/" w "${header}"`);
            }
        } else {
            const m = header.match(/^(\d+-[a-zA-Z0-9]+)(.+)$/);
            if (m) {
                cid = m[1].trim();
                copis = m[2].trim();
                errors.push(`Błąd składniowy nagłówka: sklejony identyfikator i oznaczenie (brak separatora "/") w "${header}"`);
            } else {
                cid = header;
                errors.push(`Błąd składniowy nagłówka: nierozpoznany format rekordu "${header}"`);
            }
        }

        if (!/^\d+-\d+$/.test(cid)) {
            errors.push(`Nietypowy identyfikator konturu: "${cid}" (oczekiwano formatu: [nr_obrębu]-[nr_konturu])`);
        }

        return { cid, copis, errors };
    }

    function parseAndValidateDesignation(opis) {
        const errors = [];
        let ofu = null;
        let ozu = null;
        let ozk = null;

        if (OFU_BEZ_KLASYFIKACJI.has(opis)) {
            return {
                typ: "bez_klasyfikacji",
                OFU: opis,
                OZU: null,
                OZK: null,
                bledy: errors
            };
        }

        if (opis.includes(" ")) {
            errors.push(`Błąd składniowy: niedozwolona spacja w oznaczeniu użytku "${opis}"`);
        }
        if (opis.includes("/")) {
            errors.push(`Błąd składniowy: ukośnik zamiast łącznika "-" w oznaczeniu "${opis}"`);
        }

        const opisNorm = opis.replace(/\//g, "-").replace(/ /g, "-");

        let ofuRaw = null;
        let remainder = opisNorm;

        if (opisNorm.includes("-")) {
            const parts = opisNorm.split("-").filter(Boolean);
            if (parts.length === 2) {
                ofuRaw = parts[0];
                remainder = parts[1];
            } else if (parts.length > 2) {
                errors.push(`Błąd składniowy: zbyt wiele łączników "-" w oznaczeniu "${opis}"`);
                ofuRaw = parts[0];
                remainder = parts.slice(1).join("");
            } else if (parts.length === 1) {
                ofuRaw = parts[0];
                remainder = "";
            }
        }

        // Wyodrębnienie klasy bonitacyjnej OZK z końcówki
        const mKlasa = remainder.match(/(I{1,3}|IV|V|VI)([abcz])?$/);
        let ozuRaw;
        if (mKlasa) {
            ozk = mKlasa[0];
            ozuRaw = remainder.slice(0, remainder.length - ozk.length);
        } else {
            ozk = null;
            ozuRaw = remainder;
        }

        if (ofuRaw === null) {
            ofu = ozuRaw;
            ozu = ozuRaw;
        } else {
            ofu = ofuRaw;
            ozu = ozuRaw;
        }

        // Walidacja OZU
        if (!ozu) {
            errors.push(`Brak symbolu OZU w oznaczeniu: "${opis}"`);
        } else if (!OZU_LIST.has(ozu)) {
            if (OFU_BEZ_KLASYFIKACJI.has(ozu)) {
                errors.push(`Użytek "${ozu}" nie podlega klasyfikacji gleboznawczej – nie może posiadać OZU/OZK`);
            } else if (OFU_ROLNICZE.has(ozu)) {
                errors.push(
                    `Symbol "${ozu}" jest rodzajem użytku (OFU), a nie użytkiem podlegającym klasyfikacji (OZU). ` +
                    `Dopuszczalne OZU to: ${[...OZU_LIST].sort().join(", ")}`
                );
            } else {
                errors.push(`Nieznany lub nieistniejący symbol OZU: "${ozu}"`);
            }
        }

        // Walidacja OZK
        if (ozk === null) {
            if (OZU_LIST.has(ozu) || OFU_ROLNICZE.has(ofu) || OFU_LESNE.has(ofu)) {
                errors.push(`Brak wymaganej klasy bonitacyjnej (OZK) dla użytku "${opis}"`);
            }
        } else if (DOPUSZCZALNE_KLASY_DLA_OZU[ozu]) {
            if (!DOPUSZCZALNE_KLASY_DLA_OZU[ozu].has(ozk)) {
                errors.push(
                    `Klasa bonitacyjna "${ozk}" jest niedozwolona dla OZU "${ozu}" ` +
                    `(dopuszczalne: ${[...DOPUSZCZALNE_KLASY_DLA_OZU[ozu]].sort().join(", ")})`
                );
            }
        }

        // Walidacja OFU
        if (!ofu) {
            errors.push(`Brak symbolu OFU w oznaczeniu: "${opis}"`);
        } else if (!WSZYSTKIE_OFU.has(ofu)) {
            errors.push(`Nieistniejący rodzaj użytku gruntowego OFU: "${ofu}"`);
        } else if (DOPUSZCZALNE_OFU_DLA_OZU[ozu]) {
            if (!DOPUSZCZALNE_OFU_DLA_OZU[ozu].has(ofu)) {
                errors.push(
                    `Użytek OFU "${ofu}" jest niedopuszczalny na użytku OZU "${ozu}" ` +
                    `(dopuszczalne: ${[...DOPUSZCZALNE_OFU_DLA_OZU[ozu]].sort().join(", ")})`
                );
            }
        }

        return {
            typ: "podlegajacy_klasyfikacji",
            OFU: ofu,
            OZU: ozu,
            OZK: ozk,
            bledy: errors
        };
    }

    function verifyCadastralBytes(uint8Array, filename, minForestArea = 1000.0) {
        const content = decodeFileBytes(uint8Array);
        const rawContours = parseEwmapaContours(content);

        const results = [];
        const seenIds = new Map();
        let totalArea = 0.0;
        const areaByOfu = {};

        for (const c of rawContours) {
            const lineNum = c.line_num;
            const rawHeader = c.raw_header;
            const points = c.points;

            const allErrors = [];

            const { cid, copis, errors: hErrors } = parseHeaderSyntax(rawHeader);
            allErrors.push(...hErrors);

            if (cid) {
                if (seenIds.has(cid)) {
                    allErrors.push(
                        `Zdublowany identyfikator konturu "${cid}" (poprzednio wystąpił w linii ${seenIds.get(cid)})`
                    );
                } else {
                    seenIds.set(cid, lineNum);
                }
            }

            const semRes = parseAndValidateDesignation(copis);
            allErrors.push(...semRes.bledy);

            const ofu = semRes.OFU;
            const ozu = semRes.OZU;
            const ozk = semRes.OZK;

            const area = calculatePolygonAreaGauss(points);
            totalArea += area;

            if (ofu) {
                areaByOfu[ofu] = (areaByOfu[ofu] || 0.0) + area;
            }

            const isClosed = points.length >= 2 &&
                points[0][0] === points[points.length - 1][0] &&
                points[0][1] === points[points.length - 1][1];
            if (!isClosed) {
                allErrors.push("Wielokąt konturu nie jest jawnie domknięty (pierwszy wierzchołek != ostatni)");
            }

            const uniquePts = new Set(points.map((p) => `${p[0]},${p[1]}`));
            if (uniquePts.size < 3) {
                allErrors.push(`Zbyt mała liczba unikalnych wierzchołków wielokąta (${uniquePts.size} < 3)`);
            }

            const isForest = (ozu === "Ls" || ofu === "Ls" || copis.startsWith("Ls"));
            if (isForest && area < minForestArea) {
                allErrors.push(
                    `Niezgodność z art. 3 ust. 1 pkt 1 Ustawy o lasach: kontur leśny (Ls) posiada powierzchnię ` +
                    `${area.toFixed(2)} m² (< ${minForestArea.toFixed(0)} m² / ${(minForestArea / 10000).toFixed(2)} ha)`
                );
            }

            const status = allErrors.length > 0 ? "BŁĄD" : "POPRAWNY";

            results.push({
                line_num: lineNum,
                header: rawHeader,
                id: cid,
                opis: copis,
                OFU: ofu,
                OZU: ozu,
                OZK: ozk,
                n_pts: points.length,
                area_m2: area,
                area_ha: area / 10000.0,
                status,
                errors: allErrors,
                points,
                point_ids: c.point_ids
            });
        }

        const validCount = results.filter((r) => r.status === "POPRAWNY").length;
        const invalidCount = results.length - validCount;

        return {
            filepath: filename,
            rawContent: content,
            total_contours: results.length,
            valid_count: validCount,
            invalid_count: invalidCount,
            total_area_m2: totalArea,
            area_by_ofu: areaByOfu,
            results
        };
    }

    // =========================================================================
    // EKSPOZYCJA DLA NODE.JS (TESTY SPÓJNOŚCI)
    // =========================================================================

    if (typeof module !== "undefined" && module.exports) {
        module.exports = {
            decodeFileBytes,
            encodeCp1250,
            parseEwmapaContours,
            calculatePolygonAreaGauss,
            parseHeaderSyntax,
            parseAndValidateDesignation,
            verifyCadastralBytes
        };
    }

    // Jeśli nie jesteśmy w przeglądarce (np. import w Node.js), nie inicjujemy DOM
    if (typeof document === "undefined") {
        return;
    }

    // =========================================================================
    // WARSTWA INTERFEJSU UŻYTKOWNIKA I WIZUALIZACJI (PLOTLY.JS)
    // =========================================================================

    const OFU_COLORS = {
        "R": "#D7B56D",
        "Ł": "#81C784",
        "Ps": "#A5D6A7",
        "Ls": "#2E7D32",
        "Lz": "#4CAF50",
        "Lzr": "#66BB6A",
        "S": "#FFB74D",
        "Br": "#BCAAA4",
        "B": "#EF5350",
        "Ba": "#AB47BC",
        "Bi": "#EC407A",
        "Bp": "#FFA726",
        "Bz": "#26A69A",
        "dr": "#78909C",
        "W": "#42A5F5",
        "Wsr": "#29B6F6",
        "Wp": "#1E88E5",
        "Ws": "#1976D2",
        "N": "#B0BEC5",
        "K": "#8D6E63",
        "Tk": "#546E7A",
        "Ti": "#607D8B",
        "Tp": "#90A4AE",
        "Tr": "#CFD8DC"
    };

    const state = {
        currentBytes: null,
        currentFilename: "Kontury_eksport_dz.txt",
        minForestArea: 1000.0,
        data: null,
        sortKey: "line_num",
        sortAsc: true
    };

    function escapeHtml(text) {
        return String(text ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function hexToRgba(hex, alpha) {
        const clean = hex.replace("#", "");
        const r = parseInt(clean.slice(0, 2), 16);
        const g = parseInt(clean.slice(2, 4), 16);
        const b = parseInt(clean.slice(4, 6), 16);
        return `rgba(${r}, ${g}, ${b}, ${alpha})`;
    }

    function showBanner(msg, type = "info") {
        const el = document.getElementById("status-banner");
        if (!msg) {
            el.style.display = "none";
            return;
        }
        el.className = `alert alert-${type}`;
        el.textContent = msg;
        el.style.display = "block";
    }

    async function loadBuiltInFile(filename) {
        try {
            showBanner(`Wczytywanie pliku ${filename}...`, "info");
            const resp = await fetch(`./data/${encodeURIComponent(filename)}`);
            if (!resp.ok) {
                throw new Error(`HTTP ${resp.status}`);
            }
            const buf = await resp.arrayBuffer();
            state.currentBytes = new Uint8Array(buf);
            state.currentFilename = filename;
            showBanner("");
            runAnalysis();
        } catch (err) {
            showBanner(
                `Nie udało się automatycznie wczytać pliku "${filename}" (${err.message}). ` +
                `Jeśli otwierasz stronę lokalnie z file://, użyj opcji „Wgraj własny plik (.txt)” lub uruchom lokalny serwer HTTP.`,
                "error"
            );
        }
    }

    function runAnalysis() {
        if (!state.currentBytes) return;
        state.data = verifyCadastralBytes(state.currentBytes, state.currentFilename, state.minForestArea);
        renderAll();
    }

    function renderAll() {
        if (!state.data) return;
        renderQuickStats();
        renderSummaryAndCharts();
        renderMap();
        renderErrorsList();
        renderTable();
    }

    function renderQuickStats() {
        const d = state.data;
        const total = d.total_contours || 1;
        document.getElementById("qs-file").textContent = d.filepath;
        document.getElementById("qs-total").textContent = d.total_contours;
        document.getElementById("qs-valid").textContent = `${d.valid_count} (${(d.valid_count / total * 100).toFixed(1)}%)`;
        document.getElementById("qs-invalid").textContent = `${d.invalid_count} (${(d.invalid_count / total * 100).toFixed(1)}%)`;
        document.getElementById("qs-area").textContent = `${(d.total_area_m2 / 10000).toFixed(2)} ha`;
    }

    function renderSummaryAndCharts() {
        const d = state.data;
        const total = d.total_contours || 1;

        document.getElementById("kpi-total").textContent = d.total_contours;
        document.getElementById("kpi-area-sub").textContent = `Łącznie ${(d.total_area_m2 / 10000).toFixed(4)} ha`;
        document.getElementById("kpi-valid").textContent = d.valid_count;
        document.getElementById("kpi-valid-pct").textContent = `${(d.valid_count / total * 100).toFixed(1)}% zbioru`;
        document.getElementById("kpi-invalid").textContent = d.invalid_count;
        document.getElementById("kpi-invalid-pct").textContent = `${(d.invalid_count / total * 100).toFixed(1)}% do korekty`;

        const forestErrors = d.results.filter((r) =>
            r.errors.some((e) => e.includes("Ustawy o lasach"))
        );
        document.getElementById("kpi-forest").textContent = forestErrors.length;

        const forestAlert = document.getElementById("forest-alert");
        if (forestErrors.length > 0) {
            const itemsHtml = forestErrors.map((fe) =>
                `<li>Kontur <strong>${escapeHtml(fe.id)}</strong> (<code>${escapeHtml(fe.opis)}</code>, linia ${fe.line_num}): powierzchnia = <strong>${fe.area_m2.toFixed(2)} m²</strong> (poniżej progu ${state.minForestArea} m²).</li>`
            ).join("");
            forestAlert.innerHTML = `<strong>⚠️ Wykryto naruszenie definicji lasu (art. 3 ust. 1 pkt 1 Ustawy o lasach):</strong><ul>${itemsHtml}</ul>`;
            forestAlert.style.display = "block";
        } else {
            forestAlert.style.display = "none";
        }

        if (typeof Plotly === "undefined") return;

        const ofuEntries = Object.entries(d.area_by_ofu)
            .map(([ofu, areaM2]) => ({ ofu, areaHa: areaM2 / 10000.0 }))
            .sort((a, b) => b.areaHa - a.areaHa);

        Plotly.newPlot("chart-pie", [{
            type: "pie",
            labels: ofuEntries.map((x) => x.ofu),
            values: ofuEntries.map((x) => x.areaHa),
            hole: 0.42,
            textinfo: "percent+label",
            textposition: "inside",
            hovertemplate: "<b>%{label}</b><br>%{value:.4f} ha (%{percent})<extra></extra>"
        }], {
            margin: { l: 10, r: 10, t: 20, b: 10 },
            showlegend: true
        }, { responsive: true });

        const top10 = ofuEntries.slice(0, 10);
        Plotly.newPlot("chart-bar", [{
            type: "bar",
            x: top10.map((x) => x.ofu),
            y: top10.map((x) => x.areaHa),
            text: top10.map((x) => `${x.areaHa.toFixed(2)} ha`),
            textposition: "outside",
            marker: {
                color: top10.map((x) => OFU_COLORS[x.ofu] || "#3b82f6")
            },
            hovertemplate: "<b>OFU: %{x}</b><br>Powierzchnia: %{y:.4f} ha<extra></extra>"
        }], {
            margin: { l: 50, r: 20, t: 25, b: 45 },
            xaxis: { title: "Rodzaj użytku (OFU)" },
            yaxis: { title: "Powierzchnia [ha]" }
        }, { responsive: true });
    }

    function renderMap() {
        if (!state.data || typeof Plotly === "undefined") return;

        const colorMode = document.querySelector('input[name="map-color"]:checked')?.value || "status";
        const filterMode = document.getElementById("map-filter").value;

        let mapResults = state.data.results;
        if (filterMode === "errors") {
            mapResults = mapResults.filter((r) => r.status === "BŁĄD");
        } else if (filterMode === "valid") {
            mapResults = mapResults.filter((r) => r.status === "POPRAWNY");
        }

        const traces = [];
        for (const item of mapResults) {
            const pts = item.points;
            if (!pts || pts.length === 0) continue;

            // W EWMAPA: pts[i] = [X (Północ), Y (Wschód)] -> na wykresie X = Y (wschód), Y = X (północ)
            const xs = pts.map((p) => p[1]);
            const ys = pts.map((p) => p[0]);

            if (xs[0] !== xs[xs.length - 1] || ys[0] !== ys[ys.length - 1]) {
                xs.push(xs[0]);
                ys.push(ys[0]);
            }

            const isError = item.status === "BŁĄD";
            const errText = isError ? item.errors.map(escapeHtml).join("<br>") : "";

            const hoverInfo =
                `<b>Kontur: ${escapeHtml(item.id)}</b><br>` +
                `Oznaczenie: <b>${escapeHtml(item.opis)}</b><br>` +
                `OFU: ${escapeHtml(item.OFU)} | OZU: ${escapeHtml(item.OZU ?? "—")} | OZK: ${escapeHtml(item.OZK ?? "—")}<br>` +
                `Pole: ${item.area_m2.toFixed(2)} m² (${item.area_ha.toFixed(4)} ha)<br>` +
                `Wierzchołków: ${item.n_pts}<br>` +
                `Status: <b>${item.status}</b>` +
                (isError ? `<br><b>Uwagi:</b><br>${errText}` : "");

            let fillColor, lineColor, lineWidth;
            if (colorMode === "status") {
                fillColor = isError ? "rgba(239, 83, 80, 0.45)" : "rgba(76, 175, 80, 0.35)";
                lineColor = isError ? "#c62828" : "#2e7d32";
                lineWidth = isError ? 2.5 : 1.2;
            } else {
                const hex = OFU_COLORS[item.OFU] || "#9E9E9E";
                fillColor = hexToRgba(hex, 0.45);
                lineColor = isError ? "#c62828" : "#37474F";
                lineWidth = isError ? 3.0 : 1.0;
            }

            traces.push({
                type: "scatter",
                mode: "lines",
                x: xs,
                y: ys,
                fill: "toself",
                fillcolor: fillColor,
                line: { color: lineColor, width: lineWidth },
                hoverinfo: "text",
                hovertext: hoverInfo,
                name: `${item.id} (${item.opis})`,
                showlegend: false
            });
        }

        Plotly.newPlot("map-plot", traces, {
            title: "Interaktywna Mapa Konturów Klasyfikacyjnych i Użytków Gruntowych (PL-2000)",
            xaxis: { title: "Współrzędna Y [Wschód, m]", scaleanchor: "y", scaleratio: 1 },
            yaxis: { title: "Współrzędna X [Północ, m]" },
            hovermode: "closest",
            margin: { l: 65, r: 20, t: 50, b: 50 },
            plot_bgcolor: "#fcfcfc"
        }, { responsive: true });
    }

    function renderErrorsList() {
        const d = state.data;
        const container = document.getElementById("errors-container");
        const heading = document.getElementById("errors-heading");
        const query = document.getElementById("error-search").value.trim().toLowerCase();

        heading.textContent = `Szczegółowy Rejestr Wykrytych Błędów (${d.invalid_count} obiektów)`;

        if (d.invalid_count === 0) {
            container.innerHTML = `<div class="alert alert-ok">🎉 Wszystkie kontury w pliku są w 100% zgodne z przepisami i geometrią!</div>`;
            return;
        }

        let errs = d.results.filter((r) => r.status === "BŁĄD");
        if (query) {
            errs = errs.filter((r) =>
                r.id.toLowerCase().includes(query) ||
                r.opis.toLowerCase().includes(query) ||
                r.header.toLowerCase().includes(query) ||
                r.errors.some((e) => e.toLowerCase().includes(query))
            );
        }

        if (errs.length === 0) {
            container.innerHTML = `<div class="alert alert-info">Brak błędów pasujących do filtra „${escapeHtml(query)}”.</div>`;
            return;
        }

        container.innerHTML = errs.map((r, idx) => `
            <details class="err-item">
                <summary>
                    <span>${idx + 1}. Kontur: <strong>${escapeHtml(r.id)}</strong> | Oznaczenie: <code>${escapeHtml(r.opis)}</code> (Linia ${r.line_num})</span>
                    <span class="badge badge-err">${r.errors.length} uwag</span>
                </summary>
                <div class="err-body">
                    <div>
                        <div><strong>Nagłówek surowy:</strong> <code>${escapeHtml(r.header)}</code></div>
                        <div><strong>OFU:</strong> <code>${escapeHtml(r.OFU ?? "—")}</code> | <strong>OZU:</strong> <code>${escapeHtml(r.OZU ?? "—")}</code> | <strong>OZK:</strong> <code>${escapeHtml(r.OZK ?? "—")}</code></div>
                        <div><strong>Pole powierzchni:</strong> ${r.area_m2.toFixed(2)} m² (${r.area_ha.toFixed(4)} ha)</div>
                        <div><strong>Liczba punktów:</strong> ${r.n_pts}</div>
                    </div>
                    <div>
                        <strong>Wykryte niezgodności:</strong><br>
                        ${r.errors.map((e) => `<div class="err-msg-badge">❌ ${escapeHtml(e)}</div>`).join("<br>")}
                    </div>
                </div>
            </details>
        `).join("");
    }

    function renderTable() {
        const d = state.data;
        const showValid = document.getElementById("chk-valid").checked;
        const showErr = document.getElementById("chk-err").checked;
        const query = document.getElementById("table-search").value.trim().toLowerCase();

        let rows = d.results.filter((r) =>
            (r.status === "POPRAWNY" && showValid) ||
            (r.status === "BŁĄD" && showErr)
        );

        if (query) {
            rows = rows.filter((r) =>
                r.id.toLowerCase().includes(query) ||
                r.opis.toLowerCase().includes(query) ||
                (r.OFU && r.OFU.toLowerCase().includes(query)) ||
                (r.OZU && r.OZU.toLowerCase().includes(query)) ||
                (r.OZK && r.OZK.toLowerCase().includes(query))
            );
        }

        const key = state.sortKey;
        const dir = state.sortAsc ? 1 : -1;
        rows.sort((a, b) => {
            const va = a[key] ?? "";
            const vb = b[key] ?? "";
            if (typeof va === "number" && typeof vb === "number") {
                return (va - vb) * dir;
            }
            return String(va).localeCompare(String(vb), "pl") * dir;
        });

        const tbody = document.getElementById("table-body");
        tbody.innerHTML = rows.map((r) => `
            <tr class="${r.status === "BŁĄD" ? "row-err" : ""}">
                <td><strong>${escapeHtml(r.id)}</strong></td>
                <td>${r.line_num}</td>
                <td><code>${escapeHtml(r.opis)}</code></td>
                <td>${escapeHtml(r.OFU ?? "—")}</td>
                <td>${escapeHtml(r.OZU ?? "—")}</td>
                <td>${escapeHtml(r.OZK ?? "—")}</td>
                <td>${r.area_m2.toFixed(2)}</td>
                <td>${r.area_ha.toFixed(4)}</td>
                <td>${r.n_pts}</td>
                <td><span class="badge ${r.status === "BŁĄD" ? "badge-err" : "badge-ok"}">${r.status}</span></td>
                <td>${r.errors.length ? escapeHtml(r.errors.join("; ")) : "—"}</td>
            </tr>
        `).join("");
    }

    function downloadBlob(data, filename, mimeType) {
        const blob = new Blob([data], { type: mimeType });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    function baseNameNoExt(filename) {
        return filename.replace(/\.[^.]+$/, "");
    }

    function initEvents() {
        // Tabs
        document.querySelectorAll(".tab-btn").forEach((btn) => {
            btn.addEventListener("click", () => {
                document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
                document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
                btn.classList.add("active");
                document.getElementById(btn.dataset.tab).classList.add("active");

                if (btn.dataset.tab === "tab-map" && typeof Plotly !== "undefined") {
                    Plotly.Plots.resize("map-plot");
                }
                if (btn.dataset.tab === "tab-summary" && typeof Plotly !== "undefined") {
                    Plotly.Plots.resize("chart-pie");
                    Plotly.Plots.resize("chart-bar");
                }
            });
        });

        // Source radios
        const dropzone = document.getElementById("dropzone");
        document.querySelectorAll('input[name="source"]').forEach((radio) => {
            radio.addEventListener("change", () => {
                document.querySelectorAll(".radio-option").forEach((el) => el.classList.remove("active"));
                radio.closest(".radio-option").classList.add("active");

                if (radio.value === "upload") {
                    dropzone.style.display = "block";
                } else {
                    dropzone.style.display = "none";
                    loadBuiltInFile(radio.value);
                }
            });
        });

        // File upload + drag & drop
        const fileInput = document.getElementById("file-input");
        const handleFile = async (file) => {
            if (!file) return;
            const buf = await file.arrayBuffer();
            state.currentBytes = new Uint8Array(buf);
            state.currentFilename = file.name;
            showBanner("");
            runAnalysis();
        };

        fileInput.addEventListener("change", (e) => handleFile(e.target.files[0]));
        dropzone.addEventListener("dragover", (e) => {
            e.preventDefault();
            dropzone.classList.add("dragover");
        });
        dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
        dropzone.addEventListener("drop", (e) => {
            e.preventDefault();
            dropzone.classList.remove("dragover");
            if (e.dataTransfer.files && e.dataTransfer.files[0]) {
                handleFile(e.dataTransfer.files[0]);
            }
        });

        // Min forest area threshold
        document.getElementById("min-forest-area").addEventListener("input", (e) => {
            const val = parseFloat(e.target.value);
            state.minForestArea = Number.isFinite(val) ? val : 1000.0;
            runAnalysis();
        });

        // Map controls
        document.querySelectorAll('input[name="map-color"]').forEach((r) => {
            r.addEventListener("change", renderMap);
        });
        document.getElementById("map-filter").addEventListener("change", renderMap);

        // Search & table filters
        document.getElementById("error-search").addEventListener("input", renderErrorsList);
        document.getElementById("chk-valid").addEventListener("change", renderTable);
        document.getElementById("chk-err").addEventListener("change", renderTable);
        document.getElementById("table-search").addEventListener("input", renderTable);

        // Table sorting
        document.querySelectorAll("thead th[data-sort]").forEach((th) => {
            th.addEventListener("click", () => {
                const key = th.dataset.sort;
                if (state.sortKey === key) {
                    state.sortAsc = !state.sortAsc;
                } else {
                    state.sortKey = key;
                    state.sortAsc = true;
                }
                renderTable();
            });
        });

        // Downloads
        document.getElementById("btn-dl-txt").addEventListener("click", () => {
            if (!state.data) return;
            const d = state.data;
            const lines = [];
            lines.push("=".repeat(85));
            lines.push("RAPORT Z KONTROLI POPRAWNOŚCI DANYCH KATASTRALNYCH (EWMAPA)");
            lines.push(`Plik wejściowy: ${d.filepath}`);
            lines.push("=".repeat(85));
            lines.push(`Całkowita liczba wczytanych konturów: ${d.total_contours}`);
            lines.push(`  - Kontury w 100% poprawne:          ${d.valid_count} (${(d.valid_count / d.total_contours * 100).toFixed(1)}%)`);
            lines.push(`  - Kontury zawierające błędy/uwagi:  ${d.invalid_count} (${(d.invalid_count / d.total_contours * 100).toFixed(1)}%)`);
            lines.push(`Łączna powierzchnia konturów:         ${d.total_area_m2.toFixed(2)} m² (${(d.total_area_m2 / 10000).toFixed(4)} ha)`);
            lines.push("-".repeat(85));
            lines.push("\nSZCZEGÓŁOWY WYKAZ BŁĘDÓW:\n" + "-".repeat(85));

            let errNo = 1;
            for (const r of d.results) {
                if (r.status === "BŁĄD") {
                    lines.push(`${String(errNo).padStart(2, " ")}. Linia ${String(r.line_num).padStart(4, " ")} | ID: ${r.id} | Nagłówek: "${r.header}" | Pole: ${r.area_m2.toFixed(2)} m²`);
                    lines.push(`    OFU: ${r.OFU ?? "None"} | OZU: ${r.OZU ?? "None"} | OZK: ${r.OZK ?? "None"}`);
                    for (const e of r.errors) {
                        lines.push(`    [!] ${e}`);
                    }
                    lines.push("-".repeat(85));
                    errNo += 1;
                }
            }
            downloadBlob(lines.join("\n"), `raport_${baseNameNoExt(d.filepath)}.txt`, "text/plain;charset=utf-8");
        });

        document.getElementById("btn-dl-csv").addEventListener("click", () => {
            if (!state.data) return;
            const d = state.data;
            const sep = ";";
            const csvEscape = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
            const header = ["id", "line_num", "header", "opis", "OFU", "OZU", "OZK", "area_m2", "area_ha", "n_pts", "status", "bledy"].join(sep);
            const body = d.results.map((r) => [
                csvEscape(r.id),
                r.line_num,
                csvEscape(r.header),
                csvEscape(r.opis),
                csvEscape(r.OFU ?? ""),
                csvEscape(r.OZU ?? ""),
                csvEscape(r.OZK ?? ""),
                r.area_m2.toFixed(2),
                r.area_ha.toFixed(4),
                r.n_pts,
                csvEscape(r.status),
                csvEscape(r.errors.join("; "))
            ].join(sep));
            const csvContent = "\uFEFF" + header + "\n" + body.join("\n");
            downloadBlob(csvContent, `kontury_${baseNameNoExt(d.filepath)}.csv`, "text/csv;charset=utf-8");
        });

        document.getElementById("btn-dl-ewmapa").addEventListener("click", () => {
            if (!state.data) return;
            const d = state.data;
            const rawLines = d.rawContent.split(/\r?\n/);
            const cMap = new Map(d.results.map((r) => [r.line_num, r]));
            const outLines = rawLines.map((line, idx) => {
                const lineNum = idx + 1;
                if (cMap.has(lineNum)) {
                    const r = cMap.get(lineNum);
                    const cleanHeader = `${r.id}/${r.opis.replace(/ /g, "-").replace(/\//g, "-")}`;
                    return `                 ${cleanHeader}`;
                }
                return line;
            });
            const cp1250Bytes = encodeCp1250(outLines.join("\r\n"));
            downloadBlob(cp1250Bytes, `skorygowany_${d.filepath}`, "text/plain");
        });
    }

    document.addEventListener("DOMContentLoaded", () => {
        initEvents();
        loadBuiltInFile("Kontury_eksport_dz.txt");
    });

})(typeof window !== "undefined" ? window : globalThis);
