"""
Haar-cascade-only face detection utilities.

Per project requirement, detection is performed exclusively with OpenCV Haar
cascades. dlib HOG or CNN detectors are not used here.
"""

import cv2
import numpy as np
import logging

logger = logging.getLogger(__name__)

# Three Haar cascades for robustness
HAAR_FRONTAL = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")  # type: ignore[attr-defined]
HAAR_ALT     = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_alt.xml")      # type: ignore[attr-defined]
HAAR_ALT2    = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml")     # type: ignore[attr-defined]


def detect_faces(gray, min_size: int = 120):
    """
    Detect faces using fused Haar cascades only.
    Returns numpy array of (x,y,w,h). May be empty.
    Uses NMS with IoU=0.35 to consolidate duplicates and returns best box.
    """
    h, w = gray.shape[:2]
    if h < 60 or w < 60:
        return np.array([])

    faces_all = []

    # Haar cascade detections
    for cascade in (HAAR_FRONTAL, HAAR_ALT, HAAR_ALT2):
        try:
            detections = cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                flags=cv2.CASCADE_SCALE_IMAGE,
                minSize=(min_size, min_size),
            )
            if detections is not None and len(detections) > 0:
                for (x, y, w, h) in detections:
                    faces_all.append([int(x), int(y), int(w), int(h)])
        except Exception as e:
            logger.debug(f"Haar cascade detection failed: {e}")
            continue

    if not faces_all:
        return np.array([])

    # Apply NMS with IoU=0.35 and return best box
    faces = _nms(np.array(faces_all, dtype=np.int32), iou_thr=0.35)

    # Return best box (largest area)
    if len(faces) > 0:
        areas = [w * h for x, y, w, h in faces]
        best_idx = np.argmax(areas)
        return np.array([faces[best_idx]])

    return np.array([])

def choose_primary_face(faces, secondary_ratio: float = 0.35):
    """
    Pick the largest face. If any other face area >= secondary_ratio * main_area, treat as multi-face.
    Returns (primary_rect or None, status: "ok"|"no_face"|"multi_face")
    """
    if faces is None or len(faces) == 0:
        return None, "no_face"
    areas = [(w * h, i) for i, (_, _, w, h) in enumerate(faces)]
    areas.sort(reverse=True)
    _, idx = areas[0]
    main = faces[idx]
    mx, my, mw, mh = main
    main_area = mw * mh
    for j, (x, y, w, h) in enumerate(faces):
        if j == idx:
            continue
        if (w * h) >= secondary_ratio * main_area:
            return None, "multi_face"
    return main, "ok"

def _nms(boxes: np.ndarray, iou_thr: float = 0.3) -> np.ndarray:
    """
    Simple NMS for (x,y,w,h) boxes.
    """
    if boxes.size == 0:
        return boxes

    x = boxes[:, 0].astype(float)
    y = boxes[:, 1].astype(float)
    w = boxes[:, 2].astype(float)
    h = boxes[:, 3].astype(float)

    areas = w * h
    order = areas.argsort()[::-1]
    keep = []

    while order.size > 0:
        i = order[0]
        keep.append(i)

        xx1 = np.maximum(x[i], x[order[1:]])
        yy1 = np.maximum(y[i], y[order[1:]])
        xx2 = np.minimum(x[i] + w[i], x[order[1:]] + w[order[1:]])
        yy2 = np.minimum(y[i] + h[i], y[order[1:]] + h[order[1:]])

        inter_w = np.maximum(0.0, xx2 - xx1)
        inter_h = np.maximum(0.0, yy2 - yy1)
        inter = inter_w * inter_h

        iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-9)
        inds = np.where(iou <= iou_thr)[0]
        order = order[inds + 1]

    return boxes[np.array(keep, dtype=int)]
