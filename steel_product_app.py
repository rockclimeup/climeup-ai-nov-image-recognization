"""Desktop photograph-to-Excel application."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import json
from queue import Queue, Empty
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk

from photo_classifier import PROMPTS
from hsn_review import OPTIONS
from object_detector import PROMPT
from product_pipeline import ROOT, NoDetectionsError, analyze_image, analyze_objects, apply_review, export_report, accepted_prediction
from shared_report import report_path as shared_report_path, load_records as load_shared_records, save_report as save_shared_report, pending_export
from excel_launcher import launch_excel_direct


class Application:
    def __init__(self, window, auto_process=True):
        self.window = window
        self.auto_process = auto_process
        self.report_path = None
        self.errors = []
        self.report_retry_handle = None
        self.report_locked = False
        self.window.title("Steel Product AI | Shared report | Name lookup | >50% predictions")
        self.window.geometry("1180x820")
        self.window.minsize(960, 700)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.events = Queue()
        self.busy = False
        self.closing = False
        self.paths = []
        self.records = []
        self.crop = None
        self.image = None
        self.scale = 1
        self.drag_start = None
        self.rectangle = None
        self.path = None
        self.photo = None
        self.status = tk.StringVar(value="Upload photos to detect products and prepare Excel automatically.")
        self.label = tk.StringVar(value=list(PROMPTS)[0])
        self.material = tk.StringVar(value="Unknown")
        self.reviewed = tk.BooleanVar(value=False)
        self.threshold = tk.DoubleVar(value=0.5)
        self.detector_prompt = tk.StringVar(value=PROMPT)

        outer = ttk.Frame(window, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Steel Product AI", font=("Segoe UI", 23, "bold")).pack(anchor="w")
        toolbar = ttk.Frame(outer)
        toolbar.pack(fill="x", pady=12)
        self.upload_button = ttk.Button(toolbar, text="Upload photos", command=self.choose)
        self.upload_button.pack(side="left", padx=(0, 8))
        self.open_button = ttk.Button(toolbar, text="Open Excel report", command=self.open_report, state="disabled")
        self.open_button.pack(side="left", padx=(0, 8))
        self.save_button = ttk.Button(toolbar, text="Save Excel…", command=self.export, state="disabled")
        self.save_button.pack(side="left", padx=(0, 8))
        self.options_button = ttk.Menubutton(toolbar, text="Review & options")
        self.options_button.pack(side="right")
        self.options_menu = tk.Menu(self.options_button, tearoff=False)
        self.options_button.configure(menu=self.options_menu)
        for title, action in [
            ("Review selected product", self.toggle_review),
            ("Detection settings", self.settings_dialog),
            ("Reprocess uploaded photos", self.reprocess),
            ("Classify whole images", self.analyze_all),
            ("Save an Excel copy…", self.export),
            ("Open report folder", self.open_report_folder),
            ("Retry saving report", self.save_automatic_report),
            ("View processing issues", self.show_errors),
        ]:
            self.options_menu.add_command(label=title, command=action)
        self.controls = [self.upload_button, self.options_button]
        self.progress = ttk.Progressbar(outer, mode="indeterminate")
        ttk.Label(outer, textvariable=self.status, wraplength=1100).pack(anchor="w", pady=(0, 8))
        self.progress.pack(fill="x", pady=(0, 8))
        body = ttk.Panedwindow(outer, orient="horizontal")
        body.pack(fill="both", expand=True)
        left, right = ttk.Frame(body), ttk.Frame(body, padding=(14, 0, 0, 0))
        body.add(left, weight=1)
        body.add(right, weight=1)
        self.files = tk.Listbox(left, height=4, exportselection=False)
        self.files.pack(fill="x")
        self.files.bind("<<ListboxSelect>>", self.preview)
        self.canvas = tk.Canvas(left, width=490, height=340, background="#EEF3F8", highlightthickness=0)
        self.canvas.pack(pady=8)
        self.canvas.bind("<ButtonPress-1>", self.start_crop)
        self.canvas.bind("<B1-Motion>", self.move_crop)
        self.canvas.bind("<ButtonRelease-1>", self.end_crop)
        ttk.Label(left, text="Drag around a missed component to analyze it automatically.", wraplength=490).pack(anchor="w")
        self.table = ttk.Treeview(right, columns=("image", "class", "score"), show="headings", height=9, selectmode="browse")
        for name, title, width in [("image", "Image", 190), ("class", "Prediction", 140), ("score", "Score", 65)]:
            self.table.heading(name, text=title)
            self.table.column(name, width=width)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.show_record)
        self.summary = tk.StringVar(value="")
        ttk.Label(right, textvariable=self.summary, wraplength=500).pack(fill="x", pady=8)
        self.review_panel = ttk.LabelFrame(right, text="Optional product review", padding=8)
        editor = ttk.Frame(self.review_panel)
        editor.pack(fill="x")
        ttk.Label(editor, text="Product class").grid(row=0, column=0, sticky="w")
        ttk.Combobox(editor, textvariable=self.label, values=list(PROMPTS), state="readonly", width=24).grid(row=0, column=1, padx=6)
        ttk.Label(editor, text="Known material").grid(row=1, column=0, sticky="w", pady=5)
        ttk.Combobox(editor, textvariable=self.material, values=["Unknown", "Iron or steel", "Other"], state="readonly", width=24).grid(row=1, column=1, padx=6)
        ttk.Checkbutton(editor, text="I reviewed identity and required specifications", variable=self.reviewed).grid(row=2, column=0, columnspan=2, sticky="w")
        self.review_button = ttk.Button(editor, text="Apply review to selected result", command=self.save_review)
        self.review_button.grid(row=3, column=0, columnspan=2, sticky="w", pady=6)
        self.controls.append(self.review_button)
        verify_button = ttk.Button(editor, text="Record technical / HSN review", command=self.hsn_dialog)
        verify_button.grid(row=4, column=0, columnspan=2, sticky="w", pady=4)
        self.controls.append(verify_button)
        remove_button = ttk.Button(editor, text="Remove selected result", command=self.remove_result)
        remove_button.grid(row=5, column=0, columnspan=2, sticky="w", pady=4)
        self.controls.append(remove_button)
        details_frame = ttk.Frame(self.review_panel)
        details_frame.pack(fill="both", expand=True)
        self.details = tk.Text(details_frame, height=12, wrap="word", font=("Segoe UI", 10))
        scrollbar = ttk.Scrollbar(details_frame, orient="vertical", command=self.details.yview)
        scrollbar.pack(side="right", fill="y")
        self.details.configure(yscrollcommand=scrollbar.set)
        self.details.pack(side="left", fill="both", expand=True)
        self.details.configure(state="disabled")
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_handle = window.after(100, self.poll)
        self.restore_report()

    def restore_report(self):
        output=shared_report_path(ROOT)
        try:
            records=load_shared_records(output)
        except Exception as error:
            self.errors.append('Report history: '+str(error))
            self.status.set('Report history could not be read. See processing issues.')
            return
        if not records:return
        self.records=records
        self.report_path=output
        self.refresh_result_table()
        self.paths=list(dict.fromkeys(Path(record['Input path']) for record in records if record.get('Input path')))
        for path in self.paths:self.files.insert('end',path.name)
        self.save_button.state(['!disabled'])
        if output.is_file():self.open_button.state(['!disabled'])
        self.status.set(f'Restored {len(records)} saved results. New uploads update {output}.')
        if pending_export(output):
            self.open_button.state(['disabled'])
            self.schedule_report_retry()
            self.status.set('Saved results restored; Excel export is pending. Retrying automatically.')

    def schedule_report_retry(self):
        if not self.closing and self.report_retry_handle is None:
            self.report_retry_handle=self.window.after(3000,self.retry_report)

    def retry_report(self):
        self.report_retry_handle=None
        if self.closing:return
        if self.busy:
            self.schedule_report_retry()
        else:
            self.save_automatic_report(merge=True)

    def record_issue(self, issue):
        self.errors.append(issue)
        try:
            path=ROOT/'outputs/processing_issues.jsonl'
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('a',encoding='utf-8') as handle:
                handle.write(json.dumps({'issue':issue},ensure_ascii=False)+'\n')
        except OSError:
            pass

    def refresh_result_table(self):
        self.table.delete(*self.table.get_children())
        for index,record in enumerate(self.records):
            score=record.get('CLIP score')
            self.table.insert('', 'end', iid=str(index),values=(record.get('Image',''),record.get('Predicted class',''),f'{score:.1%}' if isinstance(score,(int,float)) else 'Imported'))

    def choose(self):
        if self.busy:
            return
        paths = filedialog.askopenfilenames(filetypes=[
            ("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.gif *.avif *.ppm"),
            ("All files", "*.*"),
        ])
        if not paths:
            return
        uploaded = list(map(Path, paths))
        if self.auto_process:
            for path in uploaded:
                if not any(path.resolve() == existing.resolve() for existing in self.paths):
                    self.paths.append(path)
            self.report_path = shared_report_path(ROOT)
            self.open_button.state(["disabled"])
            self.save_button.state(["disabled"])
        else:
            self.paths = uploaded
        self.files.delete(0, "end")
        for path in self.paths:
            self.files.insert("end", path.name)
        first = next(index for index, path in enumerate(self.paths) if path.resolve() == uploaded[0].resolve())
        self.files.selection_set(first)
        self.preview()
        if self.auto_process:
            # Keep previous records and re-export the same workbook. Only the
            # newly uploaded batch needs model inference.
            self.submit([(path, None) for path in uploaded], detect=True)

    def preview(self, event=None):
        selection = self.files.curselection()
        if not selection:
            return
        self.path = self.paths[selection[0]]
        self.image = None
        self.canvas.delete("all")
        self.crop = None
        self.rectangle = None
        try:
            with Image.open(self.path) as source:
                self.image = ImageOps.exif_transpose(source).convert("RGB")
            small = ImageOps.contain(self.image, (490, 340))
            self.scale_x = self.image.width / small.width
            self.scale_y = self.image.height / small.height
            self.preview_size = small.size
            self.photo = ImageTk.PhotoImage(small)
            self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
            self.draw_detections()
            if not self.busy:
                self.status.set(f"Loaded {self.path.name}.")
        except Exception as error:
            self.status.set(f"Image could not be opened: {error}")

    def reset_crop(self):
        self.crop = None
        if self.rectangle:
            self.canvas.delete(self.rectangle)
            self.rectangle = None
        self.status.set("Whole image selected.")

    def start_crop(self, event):
        if self.image is None or self.busy:
            return
        self.reset_crop()
        self.drag_start = (max(0, min(event.x, self.preview_size[0])), max(0, min(event.y, self.preview_size[1])))

    def move_crop(self, event):
        if self.drag_start is None or self.busy:
            return
        if self.rectangle:
            self.canvas.delete(self.rectangle)
        self.rectangle = self.canvas.create_rectangle(*self.drag_start, min(max(event.x, 0), self.preview_size[0]), min(max(event.y, 0), self.preview_size[1]), outline="#EA580C", width=3)

    def end_crop(self, event):
        if self.drag_start is None or self.busy:
            return
        x, y = self.drag_start
        end_x = min(max(event.x, 0), self.preview_size[0])
        end_y = min(max(event.y, 0), self.preview_size[1])
        self.drag_start = None
        if abs(end_x - x) < 3 or abs(end_y - y) < 3:
            self.reset_crop()
            return
        self.crop = (round(min(x, end_x) * self.scale_x), round(min(y, end_y) * self.scale_y),
                     round(max(x, end_x) * self.scale_x), round(max(y, end_y) * self.scale_y))
        self.status.set(f"Selected region {self.crop} in {self.path.name}.")
        if self.auto_process:
            self.analyze_selected()

    def submit(self, jobs, detect=False):
        if self.busy or not jobs:
            return
        try:
            threshold = self.threshold.get()
            if detect and not 0 < threshold < 1:
                raise ValueError("Detection threshold must be between 0 and 1.")
        except (ValueError, tk.TclError) as error:
            messagebox.showerror("Invalid threshold", str(error))
            return
        self.busy = True
        self.open_button.state(["disabled"])
        self.save_button.state(["disabled"])
        self.progress.start(12)
        for control in self.controls:
            control.state(["disabled"])
        self.status.set("Detecting components and classifying regions..." if detect else "Running offline CLIP inference. First model load may take a minute.")
        self.executor.submit(self.worker, self.events, jobs, detect, threshold, self.detector_prompt.get(), list(self.records), self.report_path)

    @staticmethod
    def worker(events, jobs, detect=False, threshold=0.3, prompt=None, existing=None, report_path=None):
        records = [dict(record) for record in (existing or []) if accepted_prediction(record) or record.get('Recovered from report')]
        saved = None
        try:
            for number, (path, crop) in enumerate(jobs, 1):
                events.put(("progress", f"Processing photo {number} of {len(jobs)} — {path.name}"))
                try:
                    if detect:
                        try:
                            results = analyze_objects(path, threshold=threshold, prompt=prompt)
                        except NoDetectionsError:
                            result = analyze_image(path)
                            result["Recognition status"] = "No objects detected; whole-image candidate requires review"
                            result["Confidence Reason"] = result["Recognition status"] + ". " + result.get("Confidence Reason", "")
                            result["Detector"] = "Whole-image fallback"
                            results = [result]
                    else:
                        results = [analyze_image(path, crop)]
                    accepted = [result for result in results if accepted_prediction(result)]
                    if len(accepted) != len(results):
                        events.put(('error', f'{path.name}: {len(results)-len(accepted)} predictions excluded: score must be greater than 50%.'))
                    results = accepted
                    records.extend(results)
                    for result in results:
                        events.put(("record", result))
                except Exception as error:
                    events.put(("error", f"{path.name}: {error}"))
            if records and report_path:
                events.put(("progress", "Grouping products and preparing Excel…"))
                try:
                    if Path(report_path)==shared_report_path(Path(report_path).parent.parent):
                        saved,records = save_shared_report(records,report_path,export_report)
                    else:
                        saved = export_report(records, report_path)
                except PermissionError as error:
                    events.put(('report_locked',f'Excel report: {error}. Close product_classification.xlsx in Excel; accepted results are stored and saving will retry automatically.'))
                except Exception as error:
                    events.put(("error", f"Excel report: {error}"))
        finally:
            events.put(("done", {"report": saved, "records": records}))

    def analyze_selected(self):
        if self.path and self.image is not None:
            self.submit([(self.path, self.crop)])

    def analyze_all(self):
        self.submit([(path, None) for path in self.paths])

    def detect_all(self):
        self.submit([(path, None) for path in self.paths], detect=True)

    def draw_detections(self):
        self.canvas.delete("detection")
        if self.image is None:
            return
        for number, record in enumerate(self.records, 1):
            if record["Input path"] != str(self.path.resolve()) or record["Region"] == "Whole image":
                continue
            box = [int(value) for value in record["Region"].split(",")]
            scaled = (box[0] / self.scale_x, box[1] / self.scale_y, box[2] / self.scale_x, box[3] / self.scale_y)
            self.canvas.create_rectangle(*scaled, outline="#EA580C", width=2, tags="detection")
            self.canvas.create_text(scaled[0], scaled[1], text=f"{record.get('Report item number', number)}. {record['Reviewed class']}", anchor="sw", fill="#9A3412", tags="detection")

    def poll(self):
        if self.poll_handle is not None:
            self.window.after_cancel(self.poll_handle)
            self.poll_handle = None
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "record":
                    index = len(self.records)
                    self.records.append(value)
                    self.table.insert("", "end", iid=str(index), values=(value["Image"], value["Predicted class"], f'{value["CLIP score"]:.1%}'))
                    self.table.selection_set(str(index))
                    self.show_record()
                elif kind == "progress":
                    self.status.set(value)
                elif kind in ("error","report_locked"):
                    self.record_issue(value)
                    if kind=='report_locked':self.report_locked=True
                elif kind == "done":
                    self.busy = False
                    self.progress.stop()
                    for control in self.controls:
                        control.state(["!disabled"])
                    saved = value.get("report") if value else None
                    self.save_button.state(["!disabled"] if self.records else ["disabled"])
                    if saved:
                        self.report_locked=False
                        self.records = value["records"]
                        self.refresh_result_table()
                        self.open_button.state(["!disabled"])
                    self.draw_detections()
                    if saved:
                        products = len({record["Report item number"] for record in self.records})
                        message = f"{products} products ready. Excel report saved automatically."
                    elif self.report_locked:
                        message = 'Excel is locked. Close the workbook; accepted results are stored and saving will retry automatically.'
                        self.schedule_report_retry()
                    elif self.records:
                        message = "Results ready. Excel has not been saved."
                    else:
                        message = "No products passed the >50% score filter. Try a clearer photo or crop." if any('50%' in error for error in self.errors) else "No results available."
                    if self.errors:
                        message += f" {len(self.errors)} issues — see Review & options."
                        if not saved and not self.report_locked:
                            message += ' '+self.errors[-1]
                    self.status.set(message)
        except Empty:
            pass
        if not self.closing:
            self.poll_handle = self.window.after(100, self.poll)

    def show_record(self, event=None):
        selected = self.table.selection()
        if not selected:
            return
        record = self.records[int(selected[0])]
        matching = [index for index, path in enumerate(self.paths) if str(path.resolve()) == record["Input path"]]
        if matching and self.path != self.paths[matching[0]]:
            self.files.selection_clear(0, "end")
            self.files.selection_set(matching[0])
            self.preview()
        self.draw_detections()
        self.summary.set(f"Material: {record.get('Raw Material', 'Not determinable')}\nHSN {record.get('HSN candidate') or 'pending'} · {record.get('Product applicability','Recovered saved result; applicability unverified')}")
        if record.get('Material evidence needed'):
            self.summary.set(self.summary.get()+'\n'+record['Material evidence needed'])
        if record.get('Part name reference'):
            reference=record['Part name reference']
            codes=', '.join(row['code'] for row in reference['candidates']) or 'technical review required'
            self.summary.set(self.summary.get()+'\nName lookup HSN alternatives: '+codes+' (unverified)')
        self.label.set(record["Reviewed class"])
        self.material.set(record["Material supplied"])
        self.reviewed.set(record["Product reviewed"] == "Yes")
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        for field in ["Raw Material", "Raw Material Assumption", "Visible Markings", "Product Subtype", "Likely Application", "Manufacturing Route", "Heat / Surface Treatment", "Model", "Detector", "Detection label", "Detection score", "Detection prompt", "Region", "Recognition status", "HSN candidate", "Tariff description", "HSN reference status", "Product applicability", "Requirements", "Current tariff status", "Source URL", "Technical subtype", "Reviewer confirmed HSN", "Reviewer", "Verification evidence URL", "Verification evidence date", "Review notes"]:
            self.details.insert("end", f"{field}: {record.get(field, 'Not available')}\n")
        self.details.see("1.0")
        self.details.configure(state="disabled")

    def save_review(self):
        if self.busy:
            return
        selection = self.table.selection()
        if selection:
            index = int(selection[0])
            record = self.records[index]
            details = {}
            if (self.label.get(), self.material.get(), self.reviewed.get()) == (record["Reviewed class"], record["Material supplied"], record["Product reviewed"] == "Yes"):
                details = self.review_details(record)
            try:
                self.records[index] = apply_review(record, self.label.get(), self.material.get(), self.reviewed.get(), **details)
                self.show_record()
                self.save_automatic_report()
            except ValueError as error:
                messagebox.showerror("Review needs attention", str(error))

    @staticmethod
    def review_details(record):
        return {key: record.get(field, "") for key, field in {
            "subtype": "Technical subtype", "reviewer": "Reviewer",
            "evidence_url": "Verification evidence URL", "evidence_date": "Verification evidence date",
            "notes": "Review notes", "manual_code": "Reviewer supplied HSN",
        }.items()}

    def hsn_dialog(self):
        if self.busy:
            return
        selected = self.table.selection()
        if not selected:
            return
        index = int(selected[0])
        record = self.records[index]
        dialog = tk.Toplevel(self.window)
        dialog.title("Technical and HSN review")
        dialog.transient(self.window)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Use product specifications to choose the subtype.", wraplength=580).pack(anchor="w")
        values = self.review_details(record) if self.label.get() == record["Reviewed class"] else {}
        fields = {}
        for key, title in [("subtype", "Technical subtype"), ("reviewer", "Reviewer name"),
                           ("evidence_url", "Official current reference URL (optional)"),
                           ("evidence_date", "Verification date YYYY-MM-DD"),
                           ("notes", "Specification and verification notes"),
                           ("manual_code", "Expert HSN override (8 digits; evidence required)")]:
            ttk.Label(frame, text=title).pack(anchor="w", pady=(8, 0))
            value = tk.StringVar(value=values.get(key, ""))
            fields[key] = value
            if key == "subtype":
                widget = ttk.Combobox(frame, textvariable=value, values=[""] + list(OPTIONS.get(self.label.get(), {})), state="readonly", width=75)
            else:
                widget = ttk.Entry(frame, textvariable=value, width=78)
            widget.pack(fill="x")
        ttk.Label(frame, text="Evidence records a reviewer attestation. The app does not check the linked page contents.", wraplength=580).pack(anchor="w", pady=10)
        def save():
            try:
                self.records[index] = apply_review(record, self.label.get(), self.material.get(), self.reviewed.get(),
                                                   **{key: value.get() for key, value in fields.items()})
                self.show_record()
                self.save_automatic_report()
                dialog.destroy()
            except ValueError as error:
                messagebox.showerror("Review needs attention", str(error), parent=dialog)
        ttk.Button(frame, text="Save review", command=save).pack(anchor="w")

    def remove_result(self):
        selected = self.table.selection()
        if not selected or self.busy:
            return
        self.records.pop(int(selected[0]))
        self.refresh_result_table()
        self.draw_detections()
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.configure(state="disabled")
        self.status.set(f"{len(self.records)} results available for export.")
        self.save_automatic_report()

    def toggle_review(self):
        if self.review_panel.winfo_manager():
            self.review_panel.pack_forget()
        else:
            self.review_panel.pack(fill="both", expand=True, pady=8)

    def settings_dialog(self):
        dialog = tk.Toplevel(self.window)
        dialog.title("Detection settings")
        dialog.transient(self.window)
        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Detection threshold").pack(anchor="w")
        ttk.Spinbox(frame, from_=0.1, to=0.9, increment=0.05, textvariable=self.threshold, width=8).pack(anchor="w", pady=6)
        ttk.Label(frame, text="Detection targets").pack(anchor="w")
        ttk.Entry(frame, textvariable=self.detector_prompt, width=80).pack(fill="x", pady=6)
        def apply_settings():
            dialog.destroy()
            self.reprocess()
        ttk.Button(frame, text="Apply and reprocess", command=apply_settings).pack(anchor="w", pady=6)

    def reprocess(self):
        if self.busy or not self.paths:
            return
        try:
            if not 0 < self.threshold.get() < 1:
                raise ValueError("Detection threshold must be between 0 and 1.")
        except (ValueError, tk.TclError) as error:
            messagebox.showerror("Invalid threshold", str(error))
            return
        self.records.clear()
        self.errors.clear()
        self.table.delete(*self.table.get_children())
        self.report_path = shared_report_path(ROOT)
        self.detect_all()

    def save_automatic_report(self,merge=False):
        self.save_button.state(["!disabled"] if self.records else ["disabled"])
        if not self.auto_process or self.busy:
            return
        self.open_button.state(["disabled"])
        if not self.records:
            save_shared_report([],shared_report_path(ROOT),export_report,replace=True)
            self.summary.set("")
            self.report_path = None
            return
        self.report_path = shared_report_path(ROOT)
        try:
            _,self.records = save_shared_report(self.records,self.report_path,export_report,replace=not merge)
            self.report_locked=False
            if self.report_retry_handle is not None:
                self.window.after_cancel(self.report_retry_handle)
                self.report_retry_handle=None
            self.draw_detections()
            self.open_button.state(["!disabled"])
            self.status.set("Changes saved to Excel automatically.")
        except PermissionError as error:
            self.report_locked=True
            self.status.set('Excel is locked. Close the workbook; accepted results are stored. Retrying automatically.')
            self.schedule_report_retry()
        except Exception as error:
            self.record_issue(f"Excel report: {error}")
            self.status.set("Excel save failed. Use Review & options to retry or view the issue.")

    def open_report(self):
        if self.busy or self.report_path is None:
            return
        if not self.report_path.is_file():
            self.status.set("The report is unavailable. Use Review & options to save it again.")
            return
        try:
            os.startfile(str(self.report_path))
            self.status.set('Opened Excel report. Close the workbook before uploading more photos, or saving will retry after closure.')
        except OSError as error:
            try:
                launch_excel_direct(self.report_path)
                self.status.set('Opened report directly in Excel. Close the workbook before uploading more photos, or saving will retry after closure.')
            except OSError as fallback_error:
                self.record_issue(f'Opening Excel: {error}; direct launch: {fallback_error}')
                self.status.set(f'Report saved at {self.report_path}. Open Excel manually and choose File > Open, or use Save Excel… to save a copy.')

    def open_report_folder(self):
        if self.report_path and self.report_path.parent.is_dir():
            os.startfile(str(self.report_path.parent))

    def show_errors(self):
        messagebox.showinfo("Processing issues", "\n\n".join(self.errors) or "No processing issues.")

    def export(self):
        if self.busy:
            self.status.set("Please wait for image processing to finish before saving Excel.")
            return
        if not self.records:
            messagebox.showinfo("No results", "Run a prediction first.")
            return
        path = filedialog.asksaveasfilename(parent=self.window, title="Save Excel report", defaultextension=".xlsx", initialfile="steel_products.xlsx", filetypes=[("Excel report", "*.xlsx")])
        if path:
            try:
                export_report(self.records, path)
                self.report_path = Path(path)
                self.draw_detections()
                self.open_button.state(["!disabled"])
                self.status.set(f"Saved {path}")
            except Exception as error:
                detail = f"Could not save {path}: {error}"
                if isinstance(error, PermissionError):
                    detail += "\nClose that workbook in Excel, or choose a different filename or writable folder."
                self.errors.append(detail)
                self.status.set("Excel copy was not saved. Choose another filename or folder and retry Save Excel…")
                messagebox.showerror("Export failed", detail, parent=self.window)

    def close(self):
        if self.closing:
            return
        self.closing = True
        if self.report_retry_handle is not None:
            self.window.after_cancel(self.report_retry_handle)
            self.report_retry_handle=None
        self.progress.stop()
        if self.poll_handle is not None:
            self.window.after_cancel(self.poll_handle)
            self.poll_handle = None
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.window.destroy()


if __name__ == "__main__":
    Application(tk.Tk()).window.mainloop()
