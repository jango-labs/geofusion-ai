"""Computer-vision card: detector output kept strictly separate from the optional local VLM caption."""
from __future__ import annotations
import base64, json
from pathlib import Path
from .. import packs, config
from ..cv import detector as DET
from .core import ResultBundle, Metric, Table, Chart, Evidence, Calculation, SourceRef, Layer


async def run_cv_card(t: dict, params: dict, started) -> ResultBundle:
    import time
    from ..models import utcnow
    t0 = time.monotonic()
    meta = packs.load_json("cv", "images.json"); idx = int(params.get("image", 0)); conf = float(params.get("conf", 0.35))
    if not (0 <= idx < len(meta)) or not (0.05 <= conf <= 0.95):
        raise ValueError("image or confidence out of range")
    item = meta[idx]; path = packs.pack_dir("cv") / item["file"]; data = path.read_bytes()
    im = DET.validate_image(data); md = DET.inspect_metadata(im)
    res = DET.detect(im, conf=conf); ann = DET.annotate(im, res["detections"])
    exid = "ex_" + __import__("uuid").uuid4().hex[:12]
    out = config.EXPORTS / f"{exid}_annotated.jpg"; out.parent.mkdir(parents=True, exist_ok=True); out.write_bytes(ann)
    (config.EXPORTS / f"{exid}_detections.json").write_text(json.dumps({"image": item, "metadata": md, "result": res}, indent=1))
    metrics = [Metric(key="objects", label="Objects detected", value=len(res["detections"]), unit="", note=f"confidence ≥ {conf}", calc="C1", evidence=["E1"]),
               Metric(key="classes", label="Distinct classes", value=len(res["counts"]), unit="", note=", ".join(f"{k}×{v}" for k, v in res["counts"].items()) or "none above threshold"),
               Metric(key="latency", label="Inference time", value=res["inference_ms"], unit="ms", note="CPU, this Mac (ONNX Runtime)")]
    rows = [{"class": d["class"], "confidence": d["confidence"], "box": ",".join(str(int(v)) for v in d["bbox_xyxy"])} for d in res["detections"]]
    known = {"harbor / ships / vehicles": "Boats are usually found; small or oblique vessels and vehicles from above are often missed or mislabeled.",
             "airport apron / aircraft": "Overhead aircraft are a known failure case for COCO 'airplane' (trained on side-on photos); an empty result here is NOT evidence that no aircraft are present.",
             "urban roadway / vehicles": "Overhead roads and structures are frequently mislabeled (e.g. as 'train'); do not read class names as ground truth.",
             "ship at sea (ground-level view)": "A side-on ship photo is closer to COCO's training distribution, but a count is still only the detector's opinion.",
             "aircraft on ground (ground-level view)": "Side-on aircraft are in-distribution for COCO 'airplane'; overhead views of the same aircraft are not.",
             "traffic / vehicles (ground-level, 1967)": "Ground-level traffic is the detector's best case, but historical vehicle shapes and occlusion still cause misses."}.get(item["role"], "Generic detector; transfer to this imagery is untested.")
    return ResultBundle(
        execution_id=exid, template_key="computer_vision", title=t["title"], question=t["question"], mode="offline", data_state="historical", viewport={"bbox": None, "no_map": True}, metrics=metrics,
        tables=[Table(id="detections", title="Detections", columns=[{"key": "class", "label": "Class"}, {"key": "confidence", "label": "Confidence"}, {"key": "box", "label": "Box (x0,y0,x1,y1 px)"}], rows=rows)],
        charts=[Chart(id="counts", title="Detections by class", type="hbar", categories=list(res["counts"]), series=[{"name": "count", "data": list(res["counts"].values())}])] if res["counts"] else [],
        evidence=[Evidence(id="E1", claim=f"YOLOX-s found {len(res['detections'])} object(s) ≥ {conf} in '{item['title']}'", kind="calculation", source_id="yolox_s", calc="C1", state="historical")],
        calculations=[Calculation(id="C1", name="Object detection", method="YOLOX-s ONNX, 640×640 letterbox, class-aware NMS", parameters={"conf": conf, "nms": res["nms_threshold"]}, inputs={"image_sha256": item["sha256"], "size": [im.width, im.height]}, outputs=res["counts"])],
        sources=[SourceRef(source_id="wikimedia_commons", name=item["title"], url=item["page"], license=item["license"], attribution=item["author"], state="historical", as_of="n/a", records=1, pack="cv"),
                 SourceRef(source_id="yolox_s", name="YOLOX-s COCO weights", url="https://github.com/Megvii-BaseDetection/YOLOX", license="Apache-2.0 (code); COCO-trained weights", attribution="Megvii", state="historical", records=1)],
        warnings=([] if res["detections"] else ["No objects above the threshold. For overhead imagery this is expected and is not evidence of absence."]),
        limitations=res["caveats"] + [known, "No face detection or recognition is performed, and the image is not geolocated by guessing: " + ("EXIF GPS present" if md["gps"] else "no EXIF GPS, so it is not placed on a map.")],
        methodology=["Validate magic bytes/size/decode.", "Letterbox to 640×640, run ONNX Runtime, decode YOLOX heads, filter by confidence, class-aware NMS.", "Draw boxes on a copy; export annotated JPEG + JSON."],
        tool_calls=[{"tool": "detect (YOLOX-s ONNX, local)", "args": {"image": item["title"], "conf": conf, "nms": res["nms_threshold"]}, "summary": f"{len(res['detections'])} object(s) above threshold; classes {res['counts']}", "ms": res["inference_ms"]}],
        params={"image": idx, "conf": conf}, media={"annotated_url": f"/api/exports/{out.name}", "image_title": item["title"], "image_role": item["role"], "metadata": md, "json_url": f"/api/exports/{exid}_detections.json", "width": im.width, "height": im.height},
        started_at=started.isoformat(), finished_at=utcnow().isoformat(), duration_ms=int((time.monotonic() - t0) * 1000), investigate=[])
