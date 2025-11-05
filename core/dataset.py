# core/dataset.py
import os, json, cv2
from core.detection import detect_faces, choose_primary_face
from core.preprocessing import to_gray, equalize, crop_face, laplacian_variance

# Use absolute paths to prevent path resolution issues
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data", "faces")
LABEL_MAP_PATH = os.path.join(BASE_DIR, "models", "label_map.json")

def load_dataset(min_var: float = 20.0, target=(160, 160)):
    """
    Build training set from data/faces/<student_id>/*.jpg
    Uses largest-face rule; ignores tiny background faces.
    """
    images, labels = [], []
    label_map = {}
    inv = {}

    if os.path.exists(LABEL_MAP_PATH):
        inv = json.load(open(LABEL_MAP_PATH, "r", encoding="utf-8"))
        # normalize into both maps
        label_map = {}
        for sid, lbl in inv.items():
            try:
                ilbl = int(lbl)
            except (ValueError, TypeError):
                ilbl = None
            if ilbl is None:
                # rebuild contiguous labels if needed
                ilbl = len(label_map) + 1
            label_map[sid] = ilbl

    # rebuild inv if empty
    if not inv:
        inv = {}

    for sid in sorted(os.listdir(DATA_DIR)) if os.path.exists(DATA_DIR) else []:
        person_dir = os.path.join(DATA_DIR, sid)
        if not os.path.isdir(person_dir):
            continue

        if sid not in label_map:
            label_map[sid] = len(label_map) + 1
        lbl = label_map[sid]

        for f in sorted(os.listdir(person_dir)):
            p = os.path.join(person_dir, f)
            img = cv2.imread(p)
            if img is None:
                continue

            gray = to_gray(img)
            faces = detect_faces(gray, min_size=100)
            # choose largest face if present
            rect, status = choose_primary_face(faces) if faces is not None else (None, "no_face")
            if status != "ok" or rect is None:
                continue

            face = crop_face(equalize(gray), rect, target=target)
            if laplacian_variance(face) < min_var:
                continue

            images.append(face)
            labels.append(lbl)

    os.makedirs("models", exist_ok=True)
    inv = {v: k for k, v in label_map.items()}  # inverse for runtime mapping
    json.dump({k: v for k, v in label_map.items()}, open(LABEL_MAP_PATH, "w", encoding="utf-8"), indent=2)
    return images, labels, label_map
