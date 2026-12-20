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
import uuid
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
    if not str(source).strip() or not str(backup).strip():
        raise ValueError("Bitte beide Ordner auswählen.")
    src, dest = Path(source).absolute(), Path(backup).absolute()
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

def local_copy(path, target):
    for attempt in range(3):
        try:
            before = signature(path)
            with path.open("rb") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if signature(path) != before or target.stat().st_size != int(before.split(":")[0]):
                raise RuntimeError("Datei während Download geändert")
            return before
        except (OSError, RuntimeError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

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
    with tempfile.TemporaryDirectory(prefix="pcloudocr-") as directory:
        local = Path(directory) / "input.pdf"
        output = Path(directory) / "result.pdf"
        before = local_copy(path, local)
        if pdf_status(local):
            raise RuntimeError("Datei nicht mehr zur OCR geeignet")
        result = runner(ocr_command(local, output), capture_output=True, text=True, timeout=3600)
        if result.returncode:
            raise RuntimeError((result.stderr or result.stdout or str(result.returncode))[-700:])
        if not output.exists():
            raise RuntimeError("OCR-Ausgabe fehlt")
        original = PdfReader(str(local), strict=False)
        verified = PdfReader(str(output), strict=False)
        if len(verified.pages) != len(original.pages):
            raise RuntimeError("Seitenzahl verändert")
        if not any((p.extract_text() or "").strip() for p in verified.pages):
            raise RuntimeError("Keine Texterkennung im Ergebnis")
        dest = backup / path.relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest = dest.with_name(uuid.uuid4().hex + ".pdf")
        shutil.copyfile(local, dest)
        if digest(dest) != digest(local):
            raise RuntimeError("Sicherung fehlerhaft")
        staged = path.with_name(".ocr-" + uuid.uuid4().hex + ".tmp")
        try:
            shutil.copyfile(output, staged)
            if digest(staged) != digest(output):
                raise RuntimeError("Upload-Prüfung fehlgeschlagen")
            current = Path(directory) / "current.pdf"
            if local_copy(path, current) != before or digest(current) != digest(local):
                raise RuntimeError("Original zwischenzeitlich geändert")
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
        self.window.title("pCloud OCR Manager 1.1.1")
        self.window.geometry("850x650")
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
        self.progress = ttk.Progressbar(frame, mode="determinate")
        self.progress.pack(fill="x", pady=5)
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
        self.info.set("Aktiver Modus: " + ("TEST" if self.dry_run.get() else "ECHTE OCR"))
        self.stop_event.clear()
        self.start_button.configure(state="disabled")
        self.worker = threading.Thread(target=self.process, args=(src,dest,self.dry_run.get(),self.monitor.get(),int(self.interval.get())),daemon=True)
        self.worker.start()

    def process(self, src, dest, dry, monitor, interval):
        try:
            while not self.stop_event.is_set():
                counts = {"gefunden":0,"verarbeitet":0,"übersprungen":0,"fehler":0}
                files = list(scan_pdfs(src))
                self.events.put(f"Durchlauf: {'TEST' if dry else 'ECHTE OCR'} – {len(files)} PDFs")
                for index, pdf in enumerate(files, 1):
                    self.events.put(("progress", index, len(files)))
                    if self.stop_event.is_set(): break
                    counts["gefunden"] += 1
                    relative = str(pdf.relative_to(src))
                    try:
                        before = signature(pdf)
                        key = str(src) + "|" + relative
                        if self.state.get(key) == before:
                            counts["übersprungen"] += 1
                            continue
                        with tempfile.TemporaryDirectory(prefix="pcloudocr-read-") as directory:
                            local = Path(directory) / "input.pdf"
                            local_copy(pdf, local)
                            status = pdf_status(local)
                        if status:
                            self.events.put(f"Übersprungen ({status}): {relative}")
                            if not dry:
                                self.state[key] = before
                                write_json(STATE,self.state)
                            counts["übersprungen"] += 1
                            continue
                        if dry:
                            self.events.put(f"TEST – OCR nötig: {relative}")
                            counts["übersprungen"] += 1
                            continue
                        convert(pdf,src,dest)
                        self.state[key] = signature(pdf)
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
                if isinstance(event, tuple):
                    _, index, total = event
                    self.progress.configure(maximum=max(1,total), value=index)
                    continue
                self.info.set(event)
                with (HOME / "ocr.log").open("a", encoding="utf-8") as log:
                    log.write(time.strftime("%Y-%m-%d %H:%M:%S ") + event + "\n")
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
        if self.worker and self.worker.is_alive():
            self.stop()
            messagebox.showinfo("Bitte warten", "Laufende Datei wird abgeschlossen. Danach erneut schließen.")
            return
        self.window.destroy()

    def run(self):
        self.window.mainloop()

if __name__ == "__main__":
    GUI().run()
