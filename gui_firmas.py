import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import ttk
import sys
import io
from pathlib import Path
from firma_optimizada import process_input_tree

# ---- Captura de logs en el Text ----
class TextLogger(io.StringIO):
    def __init__(self, text_widget):
        super().__init__()
        self.text_widget = text_widget

    def write(self, s):
        if not s:
            return
        self.text_widget.after(0, self._append, s)

    def _append(self, s):
        self.text_widget.insert(tk.END, s)
        self.text_widget.see(tk.END)

    def flush(self):
        pass

def run_process(
    txt_log,
    firma_path,
    in_dir,
    out_dir,
    pos="br",
    width_mm=40.0,
    margin_mm=10.0,
    anchor_text=None,
    only_first_page=False,
    white_thresh=235,
    white_ratio=0.96,
    pad_obs=10.0,
    dpi=180,
    max_ink_ratio=0.015,
    min_stroke_pt=1.2,
    auto_scan=True,
    step_px=10,
    force_cell_insertion=True,
    cell_line_pt=0.2,
    cell_min_len_pt=5.0,
    fallback_keyword="descripcion",
    fallback_offset_mm=10.0,
    fallback_force=True,
):
    # Redirige prints al cuadro de texto
    old_stdout = sys.stdout
    sys.stdout = TextLogger(txt_log)
    try:
        # Validaciones básicas
        firma_p = Path(firma_path or "")
        in_p = Path(in_dir or "")
        out_p = Path(out_dir or "")

        if not firma_p.exists():
            print("[ERROR] Selecciona una imagen de firma válida (.png)")
            return
        if not in_p.exists():
            print("[ERROR] Selecciona una carpeta de entrada válida con PDFs")
            return
        out_p.mkdir(parents=True, exist_ok=True)

        print("[INFO] Iniciando proceso…")
        print(f"   Firma: {firma_p}")
        print(f"   Entrada: {in_p}")
        print(f"   Salida: {out_p}")
        print("   (Puedes minimizar esta ventana. No la cierres hasta que termine.)\n")

        process_input_tree(
            firma_path=firma_p,
            in_dir=in_p,
            out_dir=out_p,
            pos=pos,
            width_mm=width_mm,
            margin_mm=margin_mm,
            anchor_text=anchor_text,
            only_first_page=only_first_page,
            white_thresh=white_thresh,
            white_ratio=white_ratio,
            pad_obs=pad_obs,
            dpi=dpi,
            max_ink_ratio=max_ink_ratio,
            min_stroke_pt=min_stroke_pt,
            auto_scan=auto_scan,
            step_px=step_px,
            force_cell_insertion=force_cell_insertion,
            cell_line_pt=cell_line_pt,
            cell_min_len_pt=cell_min_len_pt,
            fallback_keyword=fallback_keyword,
            fallback_offset_mm=fallback_offset_mm,
            fallback_force=fallback_force,
        )
        print("\n[LISTO] Proceso finalizado.")
        messagebox.showinfo("Firmas", "¡Listo! Se procesaron las facturas.\nRevisa la carpeta de salida.")
    except Exception as e:
        print(f"\n[ERROR] {e}")
        messagebox.showerror("Error", str(e))
    finally:
        sys.stdout = old_stdout

def main():
    root = tk.Tk()
    root.title("Firmar Facturas (Automático)")

    # Ventana fija y sencilla
    root.geometry("650x520")
    root.resizable(False, False)

    # ====== Campos ======
    frm = ttk.Frame(root, padding=12)
    frm.pack(fill="both", expand=True)

    # Firma
    ttk.Label(frm, text="Imagen de firma (.png):").grid(row=0, column=0, sticky="w")
    firma_var = tk.StringVar()
    ent_firma = ttk.Entry(frm, textvariable=firma_var, width=60)
    ent_firma.grid(row=0, column=1, sticky="we", padx=6)
    def pick_firma():
        f = filedialog.askopenfilename(
            title="Elegir imagen de firma",
            filetypes=[("PNG", "*.png"), ("Imagen", "*.png;*.jpg;*.jpeg")]
        )
        if f: firma_var.set(f)
    ttk.Button(frm, text="Elegir…", command=pick_firma).grid(row=0, column=2)

    # Carpeta entrada
    ttk.Label(frm, text="Carpeta con PDFs (entrada):").grid(row=1, column=0, sticky="w")
    in_var = tk.StringVar()
    ent_in = ttk.Entry(frm, textvariable=in_var, width=60)
    ent_in.grid(row=1, column=1, sticky="we", padx=6)
    def pick_in():
        d = filedialog.askdirectory(title="Elegir carpeta de entrada (PDFs)")
        if d: in_var.set(d)
    ttk.Button(frm, text="Elegir…", command=pick_in).grid(row=1, column=2)

    # Carpeta salida
    ttk.Label(frm, text="Carpeta de salida:").grid(row=2, column=0, sticky="w")
    out_var = tk.StringVar()
    ent_out = ttk.Entry(frm, textvariable=out_var, width=60)
    ent_out.grid(row=2, column=1, sticky="we", padx=6)
    def pick_out():
        d = filedialog.askdirectory(title="Elegir carpeta de salida")
        if d: out_var.set(d)
    ttk.Button(frm, text="Elegir…", command=pick_out).grid(row=2, column=2)

   
    frm2 = ttk.LabelFrame(frm, text="Opciones (deja estos valores si no sabes)", padding=10)
    frm2.grid(row=3, column=0, columnspan=3, sticky="we", pady=(10, 8))

    # ancho firma / sensibilidad (dos campos útiles)
    ttk.Label(frm2, text="Ancho firma (mm):").grid(row=0, column=0, sticky="w")
    width_var = tk.StringVar(value="40")
    ttk.Entry(frm2, textvariable=width_var, width=7).grid(row=0, column=1, sticky="w", padx=(4, 16))

    ttk.Label(frm2, text="Tolerancia blanco (235–255):").grid(row=0, column=2, sticky="w")
    wth_var = tk.StringVar(value="235")
    ttk.Entry(frm2, textvariable=wth_var, width=7).grid(row=0, column=3, sticky="w", padx=(4, 16))

    # checkboxes clave
    autoscan_var = tk.BooleanVar(value=True)
    force_cell_var = tk.BooleanVar(value=True)
    fallback_force_var = tk.BooleanVar(value=True)

    ttk.Checkbutton(frm2, text="Auto-scan debajo del ancla", variable=autoscan_var).grid(row=1, column=0, columnspan=2, sticky="w")
    ttk.Checkbutton(frm2, text="Forzar dentro de celda", variable=force_cell_var).grid(row=1, column=2, columnspan=2, sticky="w")
    ttk.Checkbutton(frm2, text="Forzar fallback si no hay hueco", variable=fallback_force_var).grid(row=2, column=0, columnspan=3, sticky="w")

    # Botón Iniciar
    btn_frame = ttk.Frame(frm)
    btn_frame.grid(row=4, column=0, columnspan=3, sticky="we", pady=(6, 6))
    btn_frame.columnconfigure(0, weight=1)

    txt = tk.Text(frm, height=14, wrap="word")
    txt.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=(6, 0))
    frm.rowconfigure(5, weight=1)

    def start():
        firma = firma_var.get().strip()
        in_d = in_var.get().strip()
        out_d = out_var.get().strip()

        # Conversión segura de dos campos numéricos expuestos
        try:
            width_mm = float(width_var.get().strip().replace(",", "."))
        except:
            width_mm = 40.0
        try:
            white_thresh = int(wth_var.get().strip())
        except:
            white_thresh = 235

        # Deshabilita mientras corre
        btn["state"] = "disabled"

        def work():
            try:
                run_process(
                    txt_log=txt,
                    firma_path=firma,
                    in_dir=in_d,
                    out_dir=out_d,
                    # Defaults iguales a tu comando:
                    pos="br",
                    width_mm=width_mm,
                    margin_mm=10.0,
                    anchor_text=None,
                    only_first_page=False,
                    white_thresh=white_thresh,
                    white_ratio=0.96,
                    pad_obs=10.0,
                    dpi=180,
                    max_ink_ratio=0.015,
                    min_stroke_pt=1.2,
                    auto_scan=autoscan_var.get(),
                    step_px=10,
                    force_cell_insertion=force_cell_var.get(),
                    cell_line_pt=0.2,
                    cell_min_len_pt=5.0,
                    fallback_keyword="descripcion",
                    fallback_offset_mm=10.0,
                    fallback_force=fallback_force_var.get(),
                )
            finally:
                btn["state"] = "normal"

        threading.Thread(target=work, daemon=True).start()

    btn = ttk.Button(btn_frame, text="Iniciar", command=start)
    btn.grid(row=0, column=0, sticky="e")

    root.mainloop()

if __name__ == "__main__":
    main()
