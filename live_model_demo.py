"""Interactive inference demo for the two saved Extra Trees models."""
from time import perf_counter

import joblib

from review_predictions import MODELS, ROOT, load_extractor


def choose(prompt, options):
    for index, option in enumerate(options, 1):
        print(f"  {index}. {option}")
    while True:
        value = input(f"{prompt} [number or Q]: ").strip()
        if value.lower() == "q":
            return None
        if value.isdecimal() and 1 <= int(value) <= len(options):
            return int(value) - 1
        print("Enter a listed number or Q.")


def main():
    print("STEEL COMPONENT CLASSIFIER | LIVE INFERENCE")
    print("Input: 3D CAD file (.obj)")
    extract = load_extractor()
    while True:
        selection = choose("\nModel", [config[0] for config in MODELS.values()])
        if selection is None:
            return
        title, dataset, checkpoint, labels = list(MODELS.values())[selection]
        paths = [sorted((ROOT / dataset / "test" / label).rglob("*.obj"))[0] for label in labels]
        print(f"\nLoading {title} ...", flush=True)
        model = joblib.load(ROOT / "trained_models" / checkpoint)
        model.n_jobs = 1
        print(f"Ready | Extra Trees | {len(model.classes_)} classes")
        while True:
            sample = choose("\nHeld-out sample (Q returns to model menu)", [path.name for path in paths])
            if sample is None:
                break
            path = paths[sample]
            start = perf_counter()
            features = extract(path).reshape(1, -1)
            scores = model.predict_proba(features)[0]
            best = scores.argmax()
            elapsed = perf_counter() - start
            print(f"\nPrediction  {model.classes_[best].replace('_', ' ')}")
            print(f"Model score {scores[best]:.1%}")
            print(f"Runtime     {elapsed:.2f} s (feature extraction and inference)")
            if input("Press Enter to reveal the dataset label, or S to skip: ").strip().lower() != "s":
                actual = labels[sample]
                print(f"Actual      {actual.replace('_', ' ')}")
                print("Result      " + ("Match" if model.classes_[best] == actual else "Mismatch"))
        del model


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print()

