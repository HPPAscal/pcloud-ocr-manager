"""pCloud OCR Manager - kostenlose lokale PDF-Texterkennung."""
import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from pypdf import PdfReader

HOME = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "pCloudOCRManager"
SETTINGS = HOME / "settings.json"
STATE = HOME / "processed.json"
DEFAULT = {"source": "", "backup": "", "interval": 15, "monitor": True}

def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default.copy()

def write_json(path, value):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)

def is_under(path, root):
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False

def check_paths(source, backup):
    src, dest = Path(source).resolve(), Path(backup).resolve()
    if not src.is_dir():
        raise ValueError("pCloud-Ordner nicht erreichbar.")
    if src == dest or is_under(src, dest) or is_under(dest, src):
        raise ValueError("Sicherungsordner muss getrennt vom pCloud-Ordner sein.")
    return src, dest

def scan_pdfs(root):
    for directory, dirs, filenames in os.walk(root, followlinks=False):
        dirs[:] = [n for n in dirs if not (Path(directory) / n).is_symlink()]
        for name in filenames:
            p = Path(directory) / name
            if p.suffix.lower() == ".pdf" and not p.is_symlink():
                yield p

def signature(path):
    stat = path.stat()
    return f"{stat.st_size}:{stat.st_mtime_ns}"

def pdf_status(path):
    """Recognize searchable pages; do not modify signed or encrypted documents."""
    reader = PdfReader(str(path), strict=False)
    if reader.is_encrypted:
        return "Geschützt/verschlüsselt"
    try:
        fields = reader.get_fields() or {}
        if "/Sig" in str(reader.trailer.get("/Root", {}).get("/AcroForm", {})) or any(
            str(v.get("/FT", "")) == "/Sig" for v in fields.values()
        ):
            return "Signierte PDF"
    except Exception:
        return "Signaturstatus unklar"
    if not reader.pages:
        return "Leere PDF"
    # If all pages already have extractable text, leave the original intact.
    if all((page.extract_text() or "").strip() for page in reader.pages):
        return "Bereits durchsuchbar"
    return None

def backup_pdf(path, source_root, backup_root):
    dest = backup_root / path.relative_to(source_root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest = dest.with_name(dest.stem + "-" + str(time.time_ns()) + dest.suffix)
    shutil.copy2(path, dest)
    return dest

def ocr_command(input_path, output_path):
    # OCRmyPDF must be installed as a Windows command and have Tesseract/Ghostscript available.
    return ["ocrmypdf", "--skip-text", "--rotate-pages", "--deskew",
            "--output-type", "pdf", "-l", "deu+eng", str(input_path), str(output_path)]

def convert(path, root, backup, runner=subprocess.run):
    """Never overwrite the original before verifying OCR output and saving a backup."""
    with tempfile.TemporaryDirectory(prefix="pcloudocr-") as directory:
        output = Path(directory) / "result.pdf"
        command = ocr_command(path, output)
        result = runner(command, capture_output=True, text=True, timeout=3600)
        if result.returncode:
            raise RuntimeError((result.stderr or result.stdout or f"OCR-Fehler {result.returncode}")[-700:])
        if not output.exists() or output.stat().st_size < 100:
            raise RuntimeError("OCR-Ausgabe unvollständig")
        if not output.open("rb").read(5) == b"%PDF-":
            raise RuntimeError("Ungültige OCR-Ausgabe")
        verified = PdfReader(str(output), strict=False)
        if not verified.pages:
            raise RuntimeError("OCR-Ausgabe hat keine Seiten")
        backup_pdf(path, root, backup)
        staged = path.with_name("." + path.name + ".ocr-temp")
        try:
            shutil.copy2(output, staged)
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)

class GUI:
    def __init__(self):
        HOME.mkdir(parents=True, exist_ok=True)
        self.settings = {**DEFAULT, **read_json(SETTINGS, {})}
        self.state = read_json(STATE, {})
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.window = tk.Tk()
        self.window.title("pCloud OCR Manager 1.0")
        self.window.geometry("760x555")
        self.source = tk.StringVar(value=self.settings["source"])
        self.backup = tk.StringVar(value=self.settings["backup"])
        self.monitor = tk.BooleanVar(value=self.settings["monitor"])
        self.dry_run = tk.BooleanVar(value=True)
        self.interval = tk.StringVar(value=str(self.settings["interval"]))
        frame = ttk.Frame(self.window, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="pCloud OCR Manager", font=("Segoe UI", 19, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Kostenlose PDF-OCR | Deutsch + Englisch | inklusive Unterordner").pack(anchor="w", pady=(1, 16))
        self.path_row(frame, "pCloud-Laufwerk / Ordner", self.source)
        self.path_row(frame, "Original-Sicherung (separater lokaler Ordner)", self.backup)
        ttk.Checkbutton(frame, text="Testmodus: keine Originale verändern", variable=self.dry_run).pack(anchor="w", pady=4)
        ttk.Checkbutton(frame, text="Automatisch alle 15 Minuten / eingestelltes Intervall prüfen", variable=self.monitor).pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(anchor="w", pady=9)
        ttk.Label(row, text="Intervall in Minuten:").pack(side="left")
        ttk.Combobox(row, textvariable=self.interval, state="readonly", values=("5","15","30","60"), width=7).pack(side="left", padx=8)
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=6)
        self.start_button = ttk.Button(row, text="OCR starten", command=self.start)
        self.start_button.pack(side="left")
        ttk.Button(row, text="Stoppen", command=self.stop).pack(side="left", padx=7)
        ttk.Button(row, text="Einstellungen speichern", command=self.save).pack(side="left")
        self.info = tk.StringVar(value="Bitte zunächst den Testmodus verwenden.")
        ttk.Label(frame, textvariable=self.info).pack(anchor="w", pady=8)
        self.log = tk.Text(frame, state="disabled", height=12, font=("Consolas", 9))
        self.log.pack(fill="both", expand=True)
        ttk.Label(frame, text="Die OCR-Programme müssen installiert sein. Details im GitHub-README.", foreground="#666").pack(anchor="w", pady=8)
        self.window.after(200, self.poll)
        self.window.protocol("WM_DELETE_WINDOW", self.close)

    def path_row(self, frame, text, var):
        ttk.Label(frame, text=text).pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(2, 10))
        ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Ordner wählen", command=lambda: self.choose(var)).pack(side="left", padx=8)

    def choose(self, var):
        location = filedialog.askdirectory(initialdir=var.get() or str(Path.home()))
        if location: var.set(location)

    def save(self):
        self.settings = {"source":self.source.get(), "backup":self.backup.get(),
                         "monitor":self.monitor.get(), "interval":int(self.interval.get())}
        write_json(SETTINGS, self.settings)

    def start(self):
        if self.worker and self.worker.is_alive(): return
        try:
            src, dest = check_paths(self.source.get(), self.backup.get())
            if not self.dry_run.get():
                if not shutil.which("ocrmypdf"):
                    raise ValueError("OCRmyPDF fehlt. Bitte zuerst nach README installieren.")
                if not messagebox.askyesno("Originale ersetzen?", "Nach erfolgreicher OCR werden PDFs gesichert und am Originalort ersetzt. Fortfahren?"):
                    return
            self.save()
        except Exception as exc:
            messagebox.showerror("Fehler", str(exc))
            return
        self.stop_event.clear()
        self.start_button.configure(state="disabled")
        self.worker = threading.Thread(target=self.process, args=(src,dest,self.dry_run.get(),self.monitor.get(),int(self.interval.get())),daemon=True)
        self.worker.start()

    def process(self, src, dest, dry, monitor, interval):
        try:
            while not self.stop_event.is_set():
                counts = {"gefunden":0,"verarbeitet":0,"übersprungen":0,"fehler":0}
                for pdf in scan_pdfs(src):
                    if self.stop_event.is_set(): break
                    counts["gefunden"] += 1
                    relative = str(pdf.relative_to(src))
                    try:
                        before = signature(pdf)
                        if self.state.get(relative) == before:
                            counts["übersprungen"] += 1
                            continue
                        status = pdf_status(pdf)
                        if status:
                            self.events.put(f"Übersprungen ({status}): {relative}")
                            if not dry:
                                self.state[relative] = before
                                write_json(STATE,self.state)
                            counts["übersprungen"] += 1
                            continue
                        if dry:
                            self.events.put(f"TEST – OCR nötig: {relative}")
                            counts["übersprungen"] += 1
                            continue
                        convert(pdf,src,dest)
                        self.state[relative] = signature(pdf)
                        write_json(STATE,self.state)
                        counts["verarbeitet"] += 1
                        self.events.put(f"OCR erfolgreich: {relative}")
                    except Exception as exc:
                        counts["fehler"] += 1
                        self.events.put(f"FEHLER: {relative}: {exc}")
                self.events.put(f"Durchlauf: {counts}")
                if not monitor or self.stop_event.wait(interval*60): break
        finally:
            self.events.put(None)

    def poll(self):
        try:
            while True:
                event = self.events.get_nowait()
                if event is None:
                    self.start_button.configure(state="normal")
                    continue
                self.info.set(event)
                self.log.configure(state="normal")
                self.log.insert("end", event + "\n")
                self.log.see("end")
                self.log.configure(state="disabled")
        except queue.Empty:
            pass
        self.window.after(200,self.poll)

    def stop(self):
        self.stop_event.set()
        self.info.set("Stopp angefordert; laufende Datei wird abgeschlossen.")

    def close(self):
        self.stop_event.set()
        self.window.destroy()

    def run(self):
        self.window.mainloop()

if __name__ == "__main__":
    GUI().run()
