"""Upload a demo render and run live inference on its paired CAD file."""
from hashlib import sha256
from pathlib import Path
import sys
from time import perf_counter
import tkinter as tk
from tkinter import filedialog, ttk

import joblib
from photo_classifier import predict_photo
from PIL import Image, ImageOps, ImageTk

from review_predictions import MODELS, ROOT, load_extractor, plt, render

SAMPLES = ROOT / "review_upload_samples"


def digest(path):
    with Image.open(path) as source:
        image = source.convert("RGB")
        return image.size, sha256(image.tobytes()).digest()


def build_catalog(generate=False):
    catalog = {}
    if generate:
        SAMPLES.mkdir(exist_ok=True)
    for group, (_, dataset, checkpoint, labels) in MODELS.items():
        for number, label in enumerate(labels, 1):
            obj = sorted((ROOT / dataset / "test" / label).rglob("*.obj"))[0]
            sample = SAMPLES / f"{group}_{number}.png"
            if generate:
                fig = plt.figure(figsize=(4, 4), facecolor="#f0f4f9")
                ax = fig.add_axes([0, 0, 1, 1], projection="3d")
                render(ax, obj)
                fig.savefig(sample, dpi=120)
                plt.close(fig)
            catalog[digest(sample)] = (group, checkpoint, obj, label)
    return catalog


class Predictor:
    def __init__(self, catalog):
        self.catalog = catalog
        self.extract = load_extractor()
        self.checkpoint = None
        self.model = None

    def predict(self, match):
        group, checkpoint, obj, actual = match
        if checkpoint != self.checkpoint:
            self.model = None
            self.checkpoint = None
            self.model = joblib.load(ROOT / "trained_models" / checkpoint)
            self.model.n_jobs = 1
            self.checkpoint = checkpoint
        start = perf_counter()
        features = self.extract(obj).reshape(1, -1)
        scores = self.model.predict_proba(features)[0]
        best = scores.argmax()
        return self.model.classes_[best], scores[best], perf_counter() - start


def launch(predictor):
    window = tk.Tk()
    window.title("Steel Component Classifier")
    window.geometry("680x710")
    window.configure(padx=28, pady=20)
    ttk.Label(window, text="Live model inference", font=("Segoe UI", 23, "bold")).pack(anchor="w")
    ttk.Label(window, text="Upload a photo or a paired CAD render.").pack(anchor="w")
    preview = ttk.Label(window, anchor="center")
    status = tk.StringVar(value="Choose a component photo or one of the supplied demo renders.")
    result = tk.StringVar()
    match = None
    uploaded_image = None

    def predict():
        result.set("Running model inference. First use loads the model weights...")
        window.update_idletasks()
        try:
            if match is None:
                label, score = predict_photo(uploaded_image)
                result.set(f"Prediction  {label}\nCLIP score  {score:.1%} across 10 candidate classes")
                return
            label, score, elapsed = predictor.predict(match)
            actual = match[3]
            result.set(
                f"Prediction  {label.replace('_', ' ')}\n"
                f"Model score  {score:.1%}    Inference and feature extraction  {elapsed:.2f} s\n"
                f"Dataset label  {actual.replace('_', ' ')}"
            )
        except Exception as error:
            result.set(f"Prediction failed: {error}")

    def upload():
        nonlocal match, uploaded_image
        path = filedialog.askopenfilename(initialdir=SAMPLES, filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        if not path:
            return
        match = None
        run.state(["disabled"])
        result.set("")
        preview.configure(image="")
        preview.image = None
        try:
            with Image.open(path) as source:
                uploaded_image = ImageOps.exif_transpose(source).convert("RGB")
                preview.image = ImageTk.PhotoImage(ImageOps.contain(uploaded_image, (370, 370)))
            preview.configure(image=preview.image)
            match = predictor.catalog.get(digest(path))
        except (OSError, ValueError) as error:
            status.set(f"Could not read image: {error}")
            return
        if match is None:
            status.set(f"Upload  {Path(path).name}\nModel  CLIP ViT-B/32 | Photo classification")
            run.state(["!disabled"])
            return
        group, _, obj, _ = match
        status.set(f"Upload  {Path(path).name}\nPaired CAD  {obj.name}\nModel  {MODELS[group][0]} | Extra Trees")
        run.state(["!disabled"])

    buttons = ttk.Frame(window)
    buttons.pack(anchor="w", pady=12)
    ttk.Button(buttons, text="Upload image", command=upload).pack(side="left")
    run = ttk.Button(buttons, text="Run prediction", command=predict)
    run.pack(side="left", padx=10)
    run.state(["disabled"])
    ttk.Label(window, textvariable=status, justify="left").pack(anchor="w")
    ttk.Label(window, textvariable=result, justify="left", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=10)
    preview.pack(fill="both", expand=True)
    window.mainloop()


if __name__ == "__main__":
    predictor = Predictor(build_catalog(generate="--prepare" in sys.argv))
    if "--prepare" in sys.argv:
        for sample in (SAMPLES / "purdue_1.png", SAMPLES / "mcb_2.png"):
            match = predictor.catalog[digest(sample)]
            print(sample.name, predictor.predict(match))
    else:
        launch(predictor)

