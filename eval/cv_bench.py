"""Count-level CV benchmark: one candidate per process (so RSS is attributable). Usage: cv_bench.py <candidate> [device]
Ground truth is hand-annotated object counts per image (see GT); it measures count agreement, not box localisation."""
import json, sys, time, resource, os
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import numpy as np
from PIL import Image
import psutil
IMG = ROOT / "data/eval/cv"; MOD = ROOT / "data/eval/models"
# class -> count; "dense" = marina too crowded to count (excluded from scoring, raw counts reported)
GT = {
 "428_GX_K_129176_28464968842_jpg.jpg": {"aircraft": 5, "ship": 0},
 "Berberaairport1_jpeg.jpg": {"aircraft": 4, "ship": 0},
 "9_Flattops_at_Norfolk_naval_base_Decembe.jpg": {"aircraft": 0, "ship": 17},
 "Aerial_view_of_Naval_Base_Subic_Bay_jpg.jpg": {"aircraft": 0, "ship": 8},
 "Aerial_view_of_U_S_Naval_Base_Yokosuka_2.jpg": {"aircraft": 0, "ship": 12},
 "Petersburg_Alaska_from_the_air_NOAA_jpg.jpg": {"aircraft": 0, "ship": "dense"},
 "alaskan_way.jpg": {"aircraft": 0, "ship": 1},
 "port_hueneme.jpg": {"aircraft": 0, "ship": 12},
}
MAP = {"airplane": "aircraft", "plane": "aircraft", "helicopter": "aircraft", "boat": "ship", "ship": "ship", "harbor": None}
CONF = float(os.environ.get("CONF", "0.30"))

def load(cand, dev):
    if cand.startswith("yolox"):
        from geofusion.cv import detector as D
        def run(im):
            if cand == "yolox_tiled":
                return tiled(im, D)
            return [(d["class"], d["confidence"]) for d in D.detect(im, conf=CONF)["detections"]]
        D._session(); return run
    from libreyolo import LibreYOLO
    name = {"rtdetr_n_obb": "LibreRTDETRv2n-obb", "rtdetr_s_obb": "LibreRTDETRv2s-obb", "p2_visdrone": "LibreYOLO9P2s-visdrone"}[cand]
    m = LibreYOLO(str(MOD / f"{name}.pt"), device=dev)
    def run(im):
        kw = {"imgsz": 768} if cand == "p2_visdrone" else {}
        r = m(im, conf=CONF, **kw); r = r[0] if isinstance(r, (list, tuple)) else r
        names = r.names; out = []
        if getattr(r, "obb", None) is not None and len(r.obb):
            c, s = r.obb.cls.cpu().numpy(), r.obb.conf.cpu().numpy()
        else:
            c, s = r.boxes.cls.cpu().numpy(), r.boxes.conf.cpu().numpy()
        return [(names[int(k)], float(v)) for k, v in zip(c, s)]
    return run

def tiled(im, D, tile=640, overlap=0.25):
    """SAHI-style sliced inference: YOLOX per overlapping tile, detections merged with NMS (greedy IoU) in full-image space."""
    import cv2
    W, H = im.size; step = int(tile * (1 - overlap)); boxes = []
    ys = list(range(0, max(1, H - tile) + 1, step)); xs = list(range(0, max(1, W - tile) + 1, step))
    if ys[-1] + tile < H: ys.append(H - tile)
    if xs[-1] + tile < W: xs.append(W - tile)
    for y in ys:
        for x in xs:
            crop = im.crop((x, y, min(W, x + tile), min(H, y + tile)))
            for d in D.detect(crop, conf=CONF)["detections"]:
                b = d["bbox_xyxy"]; boxes.append((d["class"], d["confidence"], [b[0] + x, b[1] + y, b[2] + x, b[3] + y]))
    keep = []
    for c in {b[0] for b in boxes}:
        cb = sorted([b for b in boxes if b[0] == c], key=lambda b: -b[1])
        sel = []
        for b in cb:
            ok = True
            for s in sel:
                ix = max(0, min(b[2][2], s[2][2]) - max(b[2][0], s[2][0])); iy = max(0, min(b[2][3], s[2][3]) - max(b[2][1], s[2][1]))
                inter = ix * iy; a = (b[2][2] - b[2][0]) * (b[2][3] - b[2][1]); a2 = (s[2][2] - s[2][0]) * (s[2][3] - s[2][1])
                if inter / (min(a, a2) + 1e-9) > 0.5: ok = False; break
            if ok: sel.append(b)
        keep += sel
    return [(b[0], b[1]) for b in keep]

def main():
    cand = sys.argv[1]; dev = sys.argv[2] if len(sys.argv) > 2 else "cpu"
    p = psutil.Process(); rss0 = p.memory_info().rss
    run = load(cand, dev)
    warm = Image.open(IMG / "428_GX_K_129176_28464968842_jpg.jpg").convert("RGB"); run(warm)
    rows = {}; lat = []; peak = p.memory_info().rss
    for f, gt in GT.items():
        im = Image.open(IMG / f).convert("RGB"); t = time.perf_counter(); dets = run(im); ms = (time.perf_counter() - t) * 1000; lat.append(ms)
        peak = max(peak, p.memory_info().rss)
        got = {"aircraft": 0, "ship": 0, "vehicle": 0}
        for n, s in dets:
            k = MAP.get(n)
            if k: got[k] += 1
            elif n in ("car", "truck", "bus", "small-vehicle", "large-vehicle", "van"): got["vehicle"] += 1
        rows[f] = {"gt": gt, "got": got, "ms": round(ms, 1)}
    tp = fp = fn = 0
    for r in rows.values():
        for k in ("aircraft", "ship"):
            g = r["gt"][k]
            if g == "dense": continue
            d = r["got"][k]; tp += min(d, g); fp += max(0, d - g); fn += max(0, g - d)
    out = {"candidate": cand, "device": dev, "conf": CONF, "correct": tp, "false_pos": fp, "missed": fn,
           "precision": round(tp / (tp + fp), 3) if tp + fp else 0, "recall": round(tp / (tp + fn), 3),
           "median_ms": round(float(np.median(lat)), 1), "max_ms": round(max(lat), 1), "rss_mb": round(peak / 1e6), "rss_delta_mb": round((peak - rss0) / 1e6), "images": rows}
    print(json.dumps(out))
main()
