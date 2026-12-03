"""Run the saved CAD classifiers and render their predictions for review."""
import ast
import argparse
import json
from pathlib import Path
from textwrap import fill

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parent
MODELS = {
    "purdue": ("Purdue | 68 classes", "dataset_org_norm",
               "purdue_68class_extra_trees_final.joblib", ("Hexagonal nuts", "Right spur gears", "Pulleys")),
    "mcb": ("MCB-B | 25 classes", "MCB_B",
            "purdue_b_extra_trees_validation.joblib", ("nut", "gear", "pulley")),
}


def load_extractor():
    notebook = json.loads((ROOT / "Steel_Product_AI_Day2.ipynb").read_text(encoding="utf-8-sig"))
    for cell in notebook["cells"]:
        source = "".join(cell["source"])
        if "def extract_features(obj_path):" in source:
            tree = ast.parse(source)
            function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                            and node.name == "extract_features")
            namespace = {"np": np, "trimesh": trimesh}
            exec(compile(ast.Module(body=[function], type_ignores=[]), "Steel_Product_AI_Day2.ipynb", "exec"), namespace)
            return namespace["extract_features"]
    raise RuntimeError("Training feature extractor was not found in the notebook.")


def render(ax, path):
    mesh = trimesh.load(str(path), force="mesh", process=False)
    vertices = np.asarray(mesh.vertices)
    vertices = vertices - (vertices.max(axis=0) + vertices.min(axis=0)) / 2
    vertices = vertices / np.ptp(vertices, axis=0).max()
    normals = mesh.face_normals
    light = np.array([0.25, -0.55, 0.8])
    shade = 0.38 + 0.62 * np.maximum(normals @ light, 0)
    face_colors = shade[:, None] * np.array([0.55, 0.74, 0.91])
    ax.add_collection3d(Poly3DCollection(vertices[mesh.faces], facecolors=face_colors, linewidths=0))
    ax.set(xlim=(-0.43, 0.43), ylim=(-0.43, 0.43), zlim=(-0.43, 0.43))
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=29, azim=-55)
    ax.set_axis_off()
    ax.set_facecolor("#f0f4f9")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, help="Use one dataset's classifier")
    parser.add_argument("obj", nargs="*", type=Path, help="Custom CAD files; requires --model")
    args = parser.parse_args()
    if args.obj and not args.model:
        parser.error("Pass --model with custom OBJ files.")
    groups = [args.model] if args.model else list(MODELS)
    extract = load_extractor()
    columns = len(args.obj) or 3
    fig = plt.figure(figsize=(4.8 * columns, 4.15 * len(groups) + 0.9), facecolor="white")
    fig.text(0.04, 0.96, "Steel component predictions", fontsize=25, weight="bold", color="#152840")
    fig.text(0.04, 0.921, "Extra Trees classifiers  |  CAD geometry input  |  Rendered views", fontsize=12, color="#415873")
    grid = fig.add_gridspec(len(groups), columns, left=0.04, right=0.96, top=0.85, bottom=0.10, hspace=0.62, wspace=0.13)
    for row, group in enumerate(groups):
        title, dataset, checkpoint, labels = MODELS[group]
        paths = args.obj or [sorted((ROOT / dataset / "test" / label).rglob("*.obj"))[0] for label in labels]
        print(f"Loading {checkpoint}", flush=True)
        model = joblib.load(ROOT / "trained_models" / checkpoint)
        model.n_jobs = 1
        vectors = np.stack([extract(path) for path in paths])
        predictions = model.predict(vectors)
        probabilities = model.predict_proba(vectors).max(axis=1)
        del model
        for column, (path, label, score) in enumerate(zip(paths, predictions, probabilities)):
            ax = fig.add_subplot(grid[row, column], projection="3d")
            render(ax, path)
            box = grid[row, column].get_position(fig)
            mid = (box.x0 + box.x1) / 2
            if column == 0:
                fig.text(box.x0, box.y1 + 0.014, title, fontsize=15, weight="bold", color="#152840")
            actual = f"Actual: {labels[column].replace('_', ' ')}  |  " if not args.obj else ""
            fig.text(mid, box.y0 - 0.022, fill(f"Predicted: {label.replace('_', ' ')}", 42),
                     ha="center", va="top", fontsize=13, weight="bold", color="#152840")
            fig.text(mid, box.y0 - 0.066, fill(f"{actual}Model score: {score:.1%}", 56),
                     ha="center", va="top", fontsize=10, color="#415873")
            print(f"{path.name}: {actual}Predicted: {label} | Model score: {score:.1%}", flush=True)
    output = ROOT / ("review_predictions.png" if not args.model else f"review_predictions_{args.model}.png")
    fig.savefig(output, dpi=150)
    print(f"Saved {output}", flush=True)


if __name__ == "__main__":
    main()
