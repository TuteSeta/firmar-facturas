import fitz  
from pathlib import Path
import argparse
import sys
import re
import unicodedata
import numpy as np

# ---------- Utilidades ----------
def mm_to_pt(mm: float) -> float:
    return (mm / 25.4) * 72.0

def strip_accents_lower(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.lower()

def calc_dest_rect(page, img_w, img_h, width_mm, margin_mm, pos, anchor_rect=None):
    W, H = page.rect.width, page.rect.height
    width_pt = mm_to_pt(width_mm)
    margin_pt = mm_to_pt(margin_mm)
    scale = width_pt / img_w
    h_pt = img_h * scale
    w_pt = width_pt

    if anchor_rect is not None:
        # Colocar DEBAJO y centrado respecto a la línea ancla (con margen)
        x_center = (anchor_rect.x0 + anchor_rect.x1) / 2.0
        x0 = max(margin_pt, min(x_center - w_pt / 2.0, W - w_pt - margin_pt))
        y0 = min(anchor_rect.y1 + margin_pt, H - h_pt - margin_pt)
        return fitz.Rect(x0, y0, x0 + w_pt, y0 + h_pt)

    pos = (pos or "br").lower()
    if pos not in {"br", "bl", "tr", "tl"}:
        pos = "br"

    if pos == "br":
        x1 = W - margin_pt; y1 = H - margin_pt
        return fitz.Rect(x1 - w_pt, y1 - h_pt, x1, y1)
    if pos == "bl":
        x0 = margin_pt; y1 = H - margin_pt
        return fitz.Rect(x0, y1 - h_pt, x0 + w_pt, y1)
    if pos == "tr":
        x1 = W - margin_pt; y0 = margin_pt
        return fitz.Rect(x1 - w_pt, y0, x1, y0 + h_pt)
    # "tl"
    x0 = margin_pt; y0 = margin_pt
    return fitz.Rect(x0, y0, x0 + w_pt, y0 + h_pt)

# ---------- Heurística de ancla por patrones ----------
RE_ACCOUNT_LINE = re.compile(
    r"\b\d{6,}\b.*\b(banco)\b.*\b(cta\.?\.?cte|cta cte|cuenta corriente)\b.*?\$?\s*[\d\.\,]+",
    re.IGNORECASE
)
RE_NUM_ORDENES_TOTAL = re.compile(
    r"(numero\s*de\s*orden(es)?|nro\.?\s*orden(es)?)\s*:\s*\d+.*(importe\s*total)\s*:\s*[\d\.\,]+",
    re.IGNORECASE
)

def find_anchor_by_patterns(page):
    """Devuelve el bbox (fitz.Rect) de la línea que matchea alguno de los patrones conocidos."""
    try:
        d = page.get_text("dict")
    except Exception:
        return None

    best = None
    for block in d.get("blocks", []):
        for line in block.get("lines", []):
            # Unir spans y calcular bbox de la línea
            texts = []
            x0 = y0 = x1 = y1 = None
            for span in line.get("spans", []):
                txt = span.get("text", "")
                if not isinstance(txt, str):
                    continue
                texts.append(txt)
                bx0, by0, bx1, by1 = span.get("bbox", (None, None, None, None))
                if bx0 is None:
                    continue
                if x0 is None:
                    x0, y0, x1, y1 = bx0, by0, bx1, by1
                else:
                    x0, y0 = min(x0, bx0), min(y0, by0)
                    x1, y1 = max(x1, bx1), max(y1, by1)

            line_text = " ".join(texts).strip()
            if not line_text:
                continue

            norm = strip_accents_lower(line_text)
            if RE_ACCOUNT_LINE.search(norm) or RE_NUM_ORDENES_TOTAL.search(norm):
                if x0 is not None:
                    r = fitz.Rect(x0, y0, x1, y1)
                    # Preferimos la línea más abajo (suele estar cerca del pie de totales)
                    if (best is None) or (r.y0 > best.y0):
                        best = r
    return best

def find_anchor_by_keyword(page, keyword: str):
    """Devuelve el bbox (fitz.Rect) de la línea que contiene `keyword` (case/acentos-insensible).
       Elige la coincidencia más 'abajo' en la página.
    """
    if not keyword:
        return None
    try:
        d = page.get_text("dict")
    except Exception:
        return None

    key_norm = strip_accents_lower(keyword)
    best = None
    for block in d.get("blocks", []):
        for line in block.get("lines", []):
            texts, x0 = [], None
            y0 = x1 = y1 = None
            for span in line.get("spans", []):
                txt = span.get("text", "")
                if not isinstance(txt, str): 
                    continue
                texts.append(txt)
                bx0, by0, bx1, by1 = span.get("bbox", (None, None, None, None))
                if bx0 is None:
                    continue
                if x0 is None:
                    x0, y0, x1, y1 = bx0, by0, bx1, by1
                else:
                    x0, y0 = min(x0, bx0), min(y0, by0)
                    x1, y1 = max(x1, bx1), max(y1, by1)
            line_text = " ".join(texts).strip()
            if not line_text or x0 is None:
                continue
            if key_norm in strip_accents_lower(line_text):
                r = fitz.Rect(x0, y0, x1, y1)
                if (best is None) or (r.y0 > best.y0):
                    best = r
    return best


# ---------- Detección de ocupación ----------
def _geom_intersects_content(page, rect: fitz.Rect, min_stroke_pt: float = 0.8) -> bool:
    target = fitz.Rect(rect)
    # Palabras
    try:
        for w in page.get_text("words") or []:
            if fitz.Rect(w[0], w[1], w[2], w[3]).intersects(target):
                if (w[4] or "").strip():
                    return True
    except Exception:
        pass
    # Imágenes
    try:
        rd = page.get_text("rawdict")
        for blk in rd.get("blocks", []):
            if blk.get("type", 0) == 1:
                bb = fitz.Rect(*blk.get("bbox", (0, 0, 0, 0)))
                if bb.intersects(target):
                    return True
    except Exception:
        pass
    # Dibujos (ignorar hairlines)
    try:
        for d in page.get_drawings() or []:
            width = float(d.get("width", 0.0))
            if width < min_stroke_pt:
                continue
            db = fitz.Rect(d.get("rect", (0, 0, 0, 0)))
            if db.intersects(target):
                return True
    except Exception:
        pass
    return False

def _visual_blank(page, rect: fitz.Rect, white_thresh: int, white_ratio: float,
                  pad_obs: float, dpi: int, max_ink_ratio: float) -> bool:
    r = fitz.Rect(rect)
    if pad_obs > 0:
        r = fitz.Rect(r.x0 + pad_obs, r.y0 + pad_obs, r.x1 - pad_obs, r.y1 - pad_obs)
        if r.width <= 0 or r.height <= 0:
            return False

    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=r, alpha=False)
    if pix.width == 0 or pix.height == 0:
        return False

    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    gray = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]).astype(np.uint8)
    total = gray.size
    white = (gray >= white_thresh).sum()
    ratio_white = white / float(total)
    ratio_ink = 1.0 - ratio_white
    return (ratio_white >= white_ratio) or (ratio_ink <= max_ink_ratio)

def rect_is_usable(page, rect: fitz.Rect,
                   white_thresh=240, white_ratio=0.985, pad_obs=3.0, dpi=180,
                   max_ink_ratio=0.004, min_stroke_pt=0.8) -> bool:
    if _geom_intersects_content(page, rect, min_stroke_pt=min_stroke_pt):
        return False
    return _visual_blank(page, rect, white_thresh, white_ratio, pad_obs, dpi, max_ink_ratio)

# ---------- Detección de celda de tabla debajo del ancla (vía vectores) ----------
def _collect_line_segments(page, min_len_pt=8.0, min_stroke_pt=0.4, include_rect_edges=True):
    """
    Devuelve listas de líneas horizontales y verticales (x0,y0,x1,y1).
    Mejora: detecta hairlines y, opcionalmente, bordes de rectángulos (tablas dibujadas como boxes).
    """
    horiz, vert = [], []
    try:
        for d in page.get_drawings() or []:
            width = float(d.get("width", 0.0))
            # OJO: no filtramos hairlines aquí; queremos justamente atraparlos como bordes de tabla
            # Solo si el ancho es 0 (algunos PDFs), ignoramos.
            if width == 0:
                pass

            items = d.get("items", []) or []
            for it in items:
                # segmentos
                if it and it[0] == "l":
                    _, p1, p2 = it
                    x0, y0 = float(p1[0]), float(p1[1])
                    x1, y1 = float(p2[0]), float(p2[1])
                    dx, dy = x1 - x0, y1 - y0
                    length = (dx*dx + dy*dy) ** 0.5
                    if length < min_len_pt:
                        continue
                    if abs(dy) <= 0.8 and abs(dx) >= min_len_pt:
                        horiz.append((min(x0, x1), y0, max(x0, x1), y1))
                    elif abs(dx) <= 0.8 and abs(dy) >= min_len_pt:
                        vert.append((x0, min(y0, y1), x1, max(y0, y1)))

            # bordes de rectángulos (muchas tablas vienen así)
            if include_rect_edges:
                rb = d.get("rect", None)
                if rb:
                    rx0, ry0, rx1, ry1 = map(float, rb)
                    if (rx1 - rx0) >= min_len_pt:
                        horiz.append((rx0, ry0, rx1, ry0))
                        horiz.append((rx0, ry1, rx1, ry1))
                    if (ry1 - ry0) >= min_len_pt:
                        vert.append((rx0, ry0, rx0, ry1))
                        vert.append((rx1, ry0, rx1, ry1))
    except Exception:
        pass
    return horiz, vert


def _find_cell_below_anchor(page, anchor_rect, page_margin_pt=mm_to_pt(8),
                            cell_line_pt=0.2, cell_min_len_pt=5.0):
    W, H = page.rect.width, page.rect.height
    horiz, vert = _collect_line_segments(page,
                                         min_len_pt=cell_min_len_pt,
                                         min_stroke_pt=cell_line_pt,
                                         include_rect_edges=True)
    # ... resto igual hasta el if not y_top_candidates ...
    y_top_candidates = [y for (x0,y,x1,_) in horiz if y > anchor_rect.y1 + mm_to_pt(2)]
    if not y_top_candidates:
        # --- FALLBACK: banda genérica bajo el ancla, así siempre devolvemos algo razonable ---
        y_top = min(H - mm_to_pt(20), anchor_rect.y1 + mm_to_pt(6))
        y_bottom = min(H - mm_to_pt(12), y_top + mm_to_pt(50))
    else:
        y_top = min(y_top_candidates)
        y_bottom_candidates = [y for (x0,y,x1,_) in horiz if y > y_top + mm_to_pt(4)]
        if not y_bottom_candidates:
            y_bottom = min(H - mm_to_pt(12), y_top + mm_to_pt(60))
        else:
            y_bottom = min(y_bottom_candidates)

    # columnas como antes...
    x_candidates = []
    for (x0,y0,x1,y1) in vert:
        if (y0 <= y_top+1) and (y1 >= y_bottom-1):
            x_candidates.append(x0)
    x_candidates = sorted(set(x_candidates))

    if len(x_candidates) >= 2:
        ax = (anchor_rect.x0 + anchor_rect.x1) / 2.0
        best_pair, best_gap = None, None
        for i in range(len(x_candidates)-1):
            xL, xR = x_candidates[i], x_candidates[i+1]
            if xL + 4 <= ax <= xR - 4:
                gap = (xR - xL)
                if best_gap is None or gap < best_gap:
                    best_gap = gap
                    best_pair = (xL, xR)
        if best_pair is None:
            centers = [((x_candidates[i]+x_candidates[i+1])/2.0, (x_candidates[i], x_candidates[i+1]))
                       for i in range(len(x_candidates)-1)]
            centers.sort(key=lambda t: abs(t[0] - ax))
            best_pair = centers[0][1]
        x_left, x_right = best_pair
    else:
        x_left  = mm_to_pt(8)
        x_right = W - mm_to_pt(8)

    cell = fitz.Rect(x_left, y_top, x_right, y_bottom)
    pad = mm_to_pt(3)
    cell_interior = fitz.Rect(cell.x0 + pad, cell.y0 + pad, cell.x1 - pad, cell.y1 - pad)
    if cell_interior.width <= 6 or cell_interior.height <= 6:
        return None
    return cell_interior



# ---------- Escaneo bajo el ancla ----------
def scan_below_anchor(page, anchor_rect, slot_w, slot_h,
                      margin_top_pt=6.0, bottom_pad_pt=8.0,
                      step_px=6,
                      white_thresh=240, white_ratio=0.985, pad_obs=3.0, dpi=180,
                      max_ink_ratio=0.004, min_stroke_pt=0.8):
    """Busca el primer hueco libre del tamaño slot_w x slot_h por debajo del ancla."""
    W, H = page.rect.width, page.rect.height
    y_start = min(anchor_rect.y1 + margin_top_pt, H - slot_h - bottom_pad_pt)
    y_end = H - bottom_pad_pt - slot_h
    xs = np.arange(mm_to_pt(10), W - mm_to_pt(10) - slot_w, step_px)
    ys = np.arange(y_start, y_end, step_px)

    for y in ys:
        for x in xs:
            r = fitz.Rect(x, y, x + slot_w, y + slot_h)
            if rect_is_usable(page, r, white_thresh, white_ratio, pad_obs, dpi, max_ink_ratio, min_stroke_pt):
                return r
    return None

# ---------- Proceso principal ----------
def process_all_pdfs(firma_path: Path, in_dir: Path, out_dir: Path,
                     pos: str, width_mm: float, margin_mm: float,
                     anchor_text: str = None, only_first_page: bool = False,
                     # chequeo visual/geométrico
                     white_thresh: int = 240, white_ratio: float = 0.985,
                     pad_obs: float = 3.0, dpi: int = 180,
                     max_ink_ratio: float = 0.004, min_stroke_pt: float = 0.8,
                     # escaneo
                     auto_scan: bool = True, step_px: int = 6,
                     force_cell_insertion: bool = False,
                     cell_line_pt: float = 0.2,
                     cell_min_len_pt: float = 5.0,
                     fallback_keyword: str = "descripcion",
                     fallback_offset_mm: float = 8.0,
                     fallback_force: bool = False):

    out_dir.mkdir(parents=True, exist_ok=True)

    pix = fitz.Pixmap(str(firma_path))
    img_w, img_h = pix.width, pix.height

    pdf_files = sorted(in_dir.glob("*.pdf"))
    if not pdf_files:
        print(f"No se encontraron PDFs en: {in_dir}")
        return

    for pdf_file in pdf_files:
        try:
            doc = fitz.open(pdf_file)
        except Exception as e:
            print(f"[ERROR] No pude abrir {pdf_file.name}: {e}")
            continue

        changed = False
        for pno, page in enumerate(doc):
            if only_first_page and pno > 0:
                break

            # 1) Intentar encontrar ancla por patrones
            anchor_rect = find_anchor_by_patterns(page)

            # 2) Fallback: usar --anchor si lo dieron
            if anchor_rect is None and anchor_text:
                hits = page.search_for(anchor_text)
                anchor_rect = hits[0] if hits else None

            # 3) Calcular rect destino
            dest = calc_dest_rect(page, img_w, img_h, width_mm, margin_mm, pos, anchor_rect)

            # 4) Intentar debajo directo
            if rect_is_usable(page, dest, white_thresh, white_ratio, pad_obs, dpi, max_ink_ratio, min_stroke_pt):
                target = dest
            else:
                # 5) Barrer debajo del ancla (si hay ancla) o en la mitad inferior
                if auto_scan:
                    if anchor_rect is not None:
                        # 5.a) INTENTO 1: colocar dentro de la CELDA debajo del ancla (vectorial)
                        cell_rect = _find_cell_below_anchor(page, anchor_rect,
                                    cell_line_pt=cell_line_pt,
                                    cell_min_len_pt=cell_min_len_pt)
                        target = None
                        if cell_rect is not None:
                            # colocar la firma centrada abajo dentro de la celda (con shrink-to-cell inline)
                            slot_w, slot_h = dest.width, dest.height

                            def _fit_into(cell_rect: fitz.Rect, w: float, h: float, min_scale: float = 0.65):
                                # ¿Cabe sin escalar?
                                if cell_rect.width >= w and cell_rect.height >= h:
                                    x0 = cell_rect.x0 + (cell_rect.width - w) / 2.0
                                    y0 = cell_rect.y1 - h
                                    return fitz.Rect(x0, y0, x0 + w, y0 + h), 1.0
                                # Intentar escalar proporcionalmente
                                s = min(cell_rect.width / w, cell_rect.height / h)
                                if s < min_scale:
                                    return None, None
                                nw, nh = w * s, h * s
                                x0 = cell_rect.x0 + (cell_rect.width - nw) / 2.0
                                y0 = cell_rect.y1 - nh
                                return fitz.Rect(x0, y0, x0 + nw, y0 + nh), s

                            cand, scale = _fit_into(cell_rect, slot_w, slot_h, min_scale=0.65)
                            if cand is not None:
                                # chequeo más laxo dentro de celda
                                if rect_is_usable(
                                    page, cand,
                                    white_thresh=white_thresh,
                                    white_ratio=max(0.92, white_ratio),
                                    pad_obs=max(pad_obs, mm_to_pt(2.5)),
                                    dpi=dpi,
                                    max_ink_ratio=max(max_ink_ratio, 0.025),
                                    min_stroke_pt=min_stroke_pt
                                ):
                                    target = cand
                                elif force_cell_insertion:
                                    print(f"[INFO] {pdf_file.name} pág {pno+1}: usando celda debajo del ancla"
                                          f"{' con shrink x%.2f' % scale if scale and scale < 1 else ''} aunque parezca ocupada")
                                    target = cand
                        # 5.b) Fallback: barrer debajo del ancla (tu lógica actual)
                        if target is None:
                            target = scan_below_anchor(
                                page, anchor_rect, dest.width, dest.height,
                                margin_top_pt=mm_to_pt(4),
                                step_px=step_px,
                                white_thresh=white_thresh, white_ratio=white_ratio,
                                pad_obs=pad_obs, dpi=dpi,
                                max_ink_ratio=max_ink_ratio, min_stroke_pt=min_stroke_pt
                            )
                    else:
                        # Barrido genérico (mitad inferior)
                        H = page.rect.height
                        fake_anchor = fitz.Rect(0, H * 0.55, 10, H * 0.55 + 10)
                        target = scan_below_anchor(
                            page, fake_anchor, dest.width, dest.height,
                            margin_top_pt=mm_to_pt(2),
                            step_px=step_px,
                            white_thresh=white_thresh, white_ratio=white_ratio,
                            pad_obs=pad_obs, dpi=dpi,
                            max_ink_ratio=max_ink_ratio, min_stroke_pt=min_stroke_pt
                        )
                else:
                    target = None

            if target is None:
                # === Fallback: buscar "descripcion" y firmar debajo ===
                kw_rect = find_anchor_by_keyword(page, fallback_keyword)
                if kw_rect is not None:
                    # construir rect destino como si fuera ancla, y luego desplazarlo extra en Y
                    dest_fb = calc_dest_rect(page, img_w, img_h, width_mm, margin_mm, pos, anchor_rect=kw_rect)
                    # desplazar hacia abajo fallback_offset_mm
                    off = mm_to_pt(fallback_offset_mm)
                    H = page.rect.height
                    shift = min(off, max(0, (H - dest_fb.y1 - mm_to_pt(4))))
                    dest_fb = fitz.Rect(dest_fb.x0, dest_fb.y0 + shift, dest_fb.x1, dest_fb.y1 + shift)

                    # chequeo visual estándar; si no pasa y piden forzar, igual insertamos
                    if rect_is_usable(page, dest_fb, white_thresh, white_ratio, pad_obs, dpi, max_ink_ratio, min_stroke_pt) or fallback_force:
                        target = dest_fb
                        print(f"[INFO] {pdf_file.name} pág {pno+1}: usando fallback '{fallback_keyword}' {('forzado' if fallback_force else '')}")
                    else:
                        # intentar un pequeño corrimiento adicional (barrido fino local) antes de rendirse
                        local = scan_below_anchor(
                            page, dest_fb, dest_fb.width, dest_fb.height,
                            margin_top_pt=mm_to_pt(2),
                            step_px=max(3, step_px // 2),
                            white_thresh=white_thresh, white_ratio=white_ratio,
                            pad_obs=pad_obs, dpi=dpi,
                            max_ink_ratio=max_ink_ratio,
                            min_stroke_pt=min_stroke_pt
                        )
                        if local is not None:
                            target = local

                if target is None:
                    print(f"[AVISO] {pdf_file.name} pág {pno+1}: no se encontró hueco libre debajo del ancla. Página omitida.")
                    continue

            try:
                page.insert_image(target, filename=str(firma_path), keep_proportion=False)
                changed = True
            except Exception as e:
                print(f"[ERROR] Insertando imagen en {pdf_file.name} pág {pno+1}: {e}")

        out_path = out_dir / pdf_file.name
        try:
            doc.save(out_path, deflate=True, garbage=3)
            print(f"[OK] {'Firmado' if changed else 'Exportado sin cambios'}: {pdf_file.name}")
        except Exception as e:
            print(f"[ERROR] Guardando {pdf_file.name}: {e}")
        finally:
            doc.close()

def main():
    parser = argparse.ArgumentParser(description="Firmar PDFs colocando la firma justo DEBAJO de la línea objetivo, sin superponer contenido.")
    parser.add_argument("--firma", required=True)
    parser.add_argument("--input", default="facturas")
    parser.add_argument("--output", default="firmadas")
    parser.add_argument("--pos", default="br")
    parser.add_argument("--width-mm", type=float, default=45.0)
    parser.add_argument("--margin-mm", type=float, default=10.0)
    parser.add_argument("--anchor", default=None)
    parser.add_argument("--first-page-only", action="store_true")

    # Sensibilidad / tolerancias
    parser.add_argument("--white-thresh", type=int, default=240)
    parser.add_argument("--white-ratio", type=float, default=0.985)
    parser.add_argument("--pad-obs", type=float, default=3.0)
    parser.add_argument("--dpi", type=int, default=180)
    parser.add_argument("--max-ink-ratio", type=float, default=0.004)
    parser.add_argument("--min-stroke-pt", type=float, default=0.8)

    # Escaneo
    parser.add_argument("--auto-scan", action="store_true")
    parser.add_argument("--step-px", type=int, default=6)

    # --- en main(), junto al resto de add_argument ---
    parser.add_argument("--force-cell-insertion", action="store_true")
    
    # en main(), junto al resto
    parser.add_argument("--cell-line-pt", type=float, default=0.2, help="Grosor mínimo de trazo para detectar líneas de tabla (hairlines).")
    parser.add_argument("--cell-min-len-pt", type=float, default=5.0, help="Longitud mínima del segmento para considerarlo línea de tabla.")

    parser.add_argument("--fallback-keyword", default="descripcion",
                    help="Palabra clave de fallback; si no hay hueco, firmar debajo de esta palabra.")
    parser.add_argument("--fallback-offset-mm", type=float, default=8.0,
                    help="Desplazamiento vertical extra debajo del ancla de fallback (mm).")
    parser.add_argument("--fallback-force", action="store_true",
                    help="Forzar inserción en fallback aunque el chequeo visual no apruebe.")
    
    args = parser.parse_args()

    firma_path = Path(args.firma).resolve()
    in_dir = Path(args.input).resolve()
    out_dir = Path(args.output).resolve()
    if not firma_path.exists():
        print(f"[ERROR] No existe la imagen de firma: {firma_path}"); sys.exit(1)
    if not in_dir.exists():
        print(f"[ERROR] No existe la carpeta de entrada: {in_dir}"); sys.exit(1)

    process_input_tree(
        firma_path=firma_path, in_dir=in_dir, out_dir=out_dir,
        pos=args.pos, width_mm=args.width_mm, margin_mm=args.margin_mm,
        anchor_text=args.anchor, only_first_page=args.first_page_only,
        white_thresh=args.white_thresh, white_ratio=args.white_ratio,
        pad_obs=args.pad_obs, dpi=args.dpi,
        max_ink_ratio=args.max_ink_ratio, min_stroke_pt=args.min_stroke_pt,
        auto_scan=args.auto_scan, step_px=args.step_px, 
        force_cell_insertion=args.force_cell_insertion,cell_line_pt=args.cell_line_pt,          
        cell_min_len_pt=args.cell_min_len_pt, fallback_keyword=args.fallback_keyword,
        fallback_offset_mm=args.fallback_offset_mm,
        fallback_force=args.fallback_force
    )
    
def process_input_tree(
    firma_path: Path, in_dir: Path, out_dir: Path,
    # parámetros que ya usas abajo:
    pos: str, width_mm: float, margin_mm: float,
    anchor_text: str, only_first_page: bool,
    white_thresh: int, white_ratio: float, pad_obs: float, dpi: int,
    max_ink_ratio: float, min_stroke_pt: float,
    auto_scan: bool, step_px: int,
    force_cell_insertion: bool, cell_line_pt: float, cell_min_len_pt: float,
    fallback_keyword: str, fallback_offset_mm: float, fallback_force: bool,
):
    """
    Procesa:
      a) PDFs en la carpeta raíz `in_dir` -> se guardan en `out_dir`
      b) Cada subcarpeta directa dentro de `in_dir` -> se crea en `out_dir`
         una subcarpeta con el mismo nombre + ' firmadas', y se firman allí
         todos los PDFs de esa subcarpeta.
    """
    # Asegurar carpeta de salida raíz
    out_dir.mkdir(parents=True, exist_ok=True)

    # a) PDFs directamente en la carpeta raíz
    process_all_pdfs(
        firma_path=firma_path, in_dir=in_dir, out_dir=out_dir,
        pos=pos, width_mm=width_mm, margin_mm=margin_mm,
        anchor_text=anchor_text, only_first_page=only_first_page,
        white_thresh=white_thresh, white_ratio=white_ratio,
        pad_obs=pad_obs, dpi=dpi,
        max_ink_ratio=max_ink_ratio, min_stroke_pt=min_stroke_pt,
        auto_scan=auto_scan, step_px=step_px,
        force_cell_insertion=force_cell_insertion,
        cell_line_pt=cell_line_pt, cell_min_len_pt=cell_min_len_pt,
        fallback_keyword=fallback_keyword,
        fallback_offset_mm=fallback_offset_mm,
        fallback_force=fallback_force
    )

    # b) Subcarpetas directas
    for child in sorted(in_dir.iterdir()):
        if child.is_dir():
            out_child = out_dir / f"{child.name} firmadas"
            print(f"[INFO] Procesando subcarpeta: {child.name} -> {out_child.name}")
            process_all_pdfs(
                firma_path=firma_path, in_dir=child, out_dir=out_child,
                pos=pos, width_mm=width_mm, margin_mm=margin_mm,
                anchor_text=anchor_text, only_first_page=only_first_page,
                white_thresh=white_thresh, white_ratio=white_ratio,
                pad_obs=pad_obs, dpi=dpi,
                max_ink_ratio=max_ink_ratio, min_stroke_pt=min_stroke_pt,
                auto_scan=auto_scan, step_px=step_px,
                force_cell_insertion=force_cell_insertion,
                cell_line_pt=cell_line_pt, cell_min_len_pt=cell_min_len_pt,
                fallback_keyword=fallback_keyword,
                fallback_offset_mm=fallback_offset_mm,
                fallback_force=fallback_force
            )

if __name__ == "__main__":
    main()
