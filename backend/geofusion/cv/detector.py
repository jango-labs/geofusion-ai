"""Local object detection with YOLOX-s (ONNX Runtime, CPU/CoreML-free for portability). Detector output is kept strictly separate
from any VLM narrative. COCO-trained: reliable on ground-level photos, poor on overhead/satellite imagery (documented in MODEL_INVENTORY.md)."""
from __future__ import annotations
import hashlib, io, json, time
from pathlib import Path
import cv2, numpy as np
from PIL import Image, ExifTags, UnidentifiedImageError
from .. import config

COCO = ["person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
        "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
        "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
        "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
        "teddy bear", "hair drier", "toothbrush"]
FACE_FREE_CLASSES = None   # 'person' boxes are allowed (counting); no face detection/recognition anywhere in this codebase
MODEL_PATH = config.MODELS / "yolox_s.onnx"
_sess = None
ALLOWED_MIME = {"JPEG": "image/jpeg", "PNG": "image/png"}


class ImageRejected(ValueError): ...


def _session():
    global _sess
    if _sess is None:
        import onnxruntime as ort
        if not MODEL_PATH.exists():
            raise FileNotFoundError("YOLOX weights missing — run `python scripts/build_packs.py cv`")
        so = ort.SessionOptions(); so.intra_op_num_threads = 4
        _sess = ort.InferenceSession(str(MODEL_PATH), so, providers=["CPUExecutionProvider"])
    return _sess


def validate_image(data: bytes) -> Image.Image:
    """Size/type/dimension checks and a full decode. Raises ImageRejected. Magic bytes decide the type, not the filename."""
    if len(data) > config.UPLOAD_MAX_BYTES:
        raise ImageRejected(f"image larger than {config.UPLOAD_MAX_BYTES // 1024 // 1024} MB")
    if not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"):
        raise ImageRejected("only JPEG and PNG images are accepted")
    Image.MAX_IMAGE_PIXELS = 60_000_000
    try:
        im = Image.open(io.BytesIO(data)); im.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        raise ImageRejected(f"cannot decode image: {type(e).__name__}")
    if im.format not in ALLOWED_MIME:
        raise ImageRejected("only JPEG and PNG images are accepted")
    if min(im.size) < 32:
        raise ImageRejected("image too small")
    return im


def inspect_metadata(im: Image.Image) -> dict:
    """Basic metadata. GPS is reported only if EXIF contains it — never guessed or inferred."""
    out = {"format": im.format, "width": im.width, "height": im.height, "mode": im.mode, "exif": {}, "gps": None}
    try:
        ex = im.getexif()
        for k, v in ex.items():
            n = ExifTags.TAGS.get(k, str(k))
            if n in ("Make", "Model", "DateTime", "Software", "Orientation") and isinstance(v, (str, int)):
                out["exif"][n] = v
        g = ex.get_ifd(0x8825)
        if g and 2 in g and 4 in g:
            def dms(t, ref):
                d = float(t[0]) + float(t[1]) / 60 + float(t[2]) / 3600
                return -d if ref in ("S", "W") else d
            out["gps"] = {"lat": dms(g[2], g.get(1, "N")), "lon": dms(g[4], g.get(3, "E")), "source": "EXIF GPS tags"}
    except Exception:
        pass
    return out


def _preprocess(bgr: np.ndarray, size=640):
    h, w = bgr.shape[:2]; r = min(size / h, size / w)
    nh, nw = int(h * r), int(w * r)
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    canvas[:nh, :nw] = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    return canvas.transpose(2, 0, 1)[None].astype(np.float32), r


def _decode(out: np.ndarray, size=640) -> np.ndarray:
    grids, strides = [], []
    for s in (8, 16, 32):
        n = size // s; xv, yv = np.meshgrid(np.arange(n), np.arange(n))
        grids.append(np.stack((xv, yv), 2).reshape(1, -1, 2)); strides.append(np.full((1, n * n, 1), s))
    g = np.concatenate(grids, 1); st = np.concatenate(strides, 1)
    out = out.copy(); out[..., :2] = (out[..., :2] + g) * st; out[..., 2:4] = np.exp(out[..., 2:4]) * st
    return out


def _nms(boxes, scores, thr):
    idx = cv2.dnn.NMSBoxes([[float(b[0]), float(b[1]), float(b[2] - b[0]), float(b[3] - b[1])] for b in boxes], [float(s) for s in scores], 0.0, thr)
    return [int(i) for i in np.array(idx).reshape(-1)] if len(idx) else []


def detect(im: Image.Image, conf: float = 0.35, nms: float = 0.45, classes: set[str] | None = None) -> dict:
    rgb = np.array(im.convert("RGB")); bgr = rgb[:, :, ::-1].copy()
    t0 = time.perf_counter(); x, r = _preprocess(bgr)
    sess = _session(); out = sess.run(None, {sess.get_inputs()[0].name: x})[0]
    infer_ms = (time.perf_counter() - t0) * 1000
    p = _decode(out)[0]
    obj = p[:, 4]; cls_scores = p[:, 5:]; cls = cls_scores.argmax(1); score = obj * cls_scores[np.arange(len(p)), cls]
    keep = score >= conf
    xywh = p[keep, :4]; cls = cls[keep]; score = score[keep]
    xyxy = np.stack([xywh[:, 0] - xywh[:, 2] / 2, xywh[:, 1] - xywh[:, 3] / 2, xywh[:, 0] + xywh[:, 2] / 2, xywh[:, 1] + xywh[:, 3] / 2], 1) / r
    dets = []
    for c in np.unique(cls):                      # class-aware NMS
        m = np.where(cls == c)[0]
        for k in _nms(xyxy[m], score[m], nms):
            b = xyxy[m][k]; name = COCO[int(c)]
            if classes and name not in classes:
                continue
            b = [float(max(0, b[0])), float(max(0, b[1])), float(min(im.width, b[2])), float(min(im.height, b[3]))]
            dets.append({"class": name, "confidence": round(float(score[m][k]), 4), "bbox_xyxy": [round(v, 1) for v in b]})
    dets.sort(key=lambda d: -d["confidence"])
    counts: dict[str, int] = {}
    for d in dets:
        counts[d["class"]] = counts.get(d["class"], 0) + 1
    return {"detections": dets, "counts": counts, "model": "YOLOX-s (COCO 80 classes)", "conf_threshold": conf, "nms_threshold": nms, "inference_ms": round(infer_ms, 1),
            "caveats": ["Confidence scores are the detector's raw scores, not calibrated probabilities.", "COCO-trained: small objects and overhead/satellite views are frequently missed or mislabeled.",
                        "Counts are detections above the threshold, not a verified census of objects."]}


def annotate(im: Image.Image, dets: list[dict]) -> bytes:
    bgr = np.array(im.convert("RGB"))[:, :, ::-1].copy()
    pal = [(0, 200, 255), (80, 220, 140), (250, 160, 60), (230, 100, 200), (120, 160, 255), (60, 200, 220)]
    th = max(2, int(min(bgr.shape[:2]) / 400))
    for d in dets:
        x0, y0, x1, y1 = (int(v) for v in d["bbox_xyxy"]); col = pal[hash(d["class"]) % len(pal)]
        cv2.rectangle(bgr, (x0, y0), (x1, y1), col, th)
        label = f'{d["class"]} {d["confidence"]:.2f}'; fs = max(0.5, min(bgr.shape[:2]) / 1100)
        (tw, tht), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
        cv2.rectangle(bgr, (x0, max(0, y0 - tht - 6)), (x0 + tw + 6, y0), col, -1)
        cv2.putText(bgr, label, (x0 + 3, max(tht, y0 - 4)), cv2.FONT_HERSHEY_SIMPLEX, fs, (20, 20, 20), 1, cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return buf.tobytes()
