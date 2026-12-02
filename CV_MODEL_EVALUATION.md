# CV_MODEL_EVALUATION.md — aerial detection candidates vs. YOLOX-s (Release 1.1)

**Decision: YOLOX-s is retained.** No candidate is both measurably better *and* legally clean. The only legally clean improvement (tiled YOLOX) trades recall for many false positives and a 10× latency cost, so it is documented as an option, not shipped.

Run on: Apple M4 / 16 GB, macOS, 2026-10-20. Candidate runtime lives in an isolated `eval/venv` (not in the app's venv; nothing in the app changed). Raw results: `docs/eval/cv_benchmark_results.json`; script: `docs/eval/cv_bench.py` (copy of `eval/cv_bench.py`).

## 1. Candidates and licensing

| Candidate | Code licence | Weights licence | Training data terms | Public-demo / commercial status |
|---|---|---|---|---|
| **YOLOX-s** (current) | Apache-2.0 | Apache-2.0 | COCO 2017 (CC BY 4.0 annotations) | Clean |
| **YOLOX-s + sliced inference** (SAHI-style tiling, 640 px tiles, 25 % overlap, merge NMS; implemented in the bench script) | Apache-2.0 (YOLOX); SAHI is MIT | same weights | COCO | Clean |
| **RT-DETRv2-N / -S OBB** via LibreYOLO 1.6 (`LibreYOLO/LibreRTDETRv2{n,s}-obb`, converted from `RicePasteM/RT-DETR-OBB`) | MIT (LibreYOLO); Apache-2.0 (RiO-DETR) | Labelled Apache-2.0 | **DOTA 1.0**, whose image/annotation terms are academic-research-only; DOTA images include Google Earth tiles | **Unresolved risk** — the Apache label does not remove the upstream dataset terms. Not adopted without the owner's legal review. |
| **YOLOv9-P2-s VisDrone** (`LibreYOLO/LibreYOLO9P2s-visdrone`) | MIT | **CC BY-NC-SA 3.0** (stated on its card) | VisDrone2019 | **Disqualified** (non-commercial, share-alike); benchmarked for information only. |
| Ultralytics YOLO11-OBB | **AGPL-3.0** | AGPL-3.0 | DOTA | Not benchmarked: copyleft is incompatible with the project's licence posture (already the reason YOLOX was chosen). |
| LibreRFDETR-obb (vehicle) | MIT/Apache | CC BY 4.0, "ultra-experimental", vehicles only | Roboflow UAV set | Not benchmarked: wrong object classes for ships/aircraft. |

Apple Silicon: all benchmarked candidates ran on CPU; the PyTorch candidates also ran on MPS with **identical detections** (CPU = MPS). YOLOX uses ONNX Runtime CPU. Weight files: RT-DETRv2-N 16 MB (sha256 `a670c683…`), RT-DETRv2-S 33 MB (`1f7591a6…`), P2-s 32 MB (`89f05165…`).

## 2. Method (and its limits — read before trusting any number)

* **8 public-domain/Commons aerial photographs** of ports, naval bases, an airfield and an airport apron (downloaded to the git-ignored `data/eval/cv/`), the same files for every model. Several are *oblique* rather than nadir views.
* **Ground truth is hand-counted by me from viewing the images** — object counts for two classes (aircraft, ship), not boxes. Vehicles are not scored (uncountable). The Petersburg marina is "dense" (dozens of small boats) and is excluded from scoring (raw counts shown). Counts have ±1–3 uncertainty on the crowded naval-base images.
* **Metric is count-level**: per image & class, correct = min(det, GT), false positive = max(0, det − GT), missed = max(0, GT − det). It *can credit a lucky count with wrong boxes*, so it is optimistic for noisy detectors. No IoU/mAP.
* Class mapping: airplane/plane/helicopter → aircraft; boat/ship → ship. Threshold 0.30 for all (the app ships 0.35); 0.20 and 0.50 shown for sensitivity.
* 8 images is **a smoke-level sample**, not a statistically meaningful benchmark. Differences of a few detections should be read as noise.
* Latency = median per image after one warm-up call, excluding image decode; memory = peak process RSS of a single-candidate process (includes the Python/torch runtime, so torch candidates are inflated relative to ONNX).

## 3. Results (59 ground-truth objects scored: 9 aircraft, 50 ships)

At confidence 0.30:

| Candidate | Correct | False pos. | Missed | Precision | Recall | Median ms (CPU) | Median ms (MPS) | Peak RSS |
|---|---|---|---|---|---|---|---|---|
| **YOLOX-s (shipped)** | 24 | **1** | 35 | **0.96** | 0.41 | **49** | – | 411 MB |
| YOLOX-s + tiling | 45 | 39 | 14 | 0.54 | **0.76** | 520 | – | 392 MB |
| RT-DETRv2-N OBB | 24 | 82 | 35 | 0.23 | 0.41 | 126 | 42 | 896 MB |
| RT-DETRv2-S OBB | 32 | 12 | 27 | 0.73 | 0.54 | 183 | 63 | 1,062 MB |
| P2-s VisDrone | 0 | 0 | 59 | – | 0.00 | 200 | 50 | 1,135 MB |

Threshold sensitivity (correct / false pos. / missed): 

| Confidence | YOLOX-s | YOLOX tiled | RT-DETRv2-S |
|---|---|---|---|
| 0.20 | 33 / 5 / 26 | 48 / 65 / 11 | 38 / 36 / 21 |
| 0.30 | 24 / 1 / 35 | 45 / 39 / 14 | 32 / 12 / 27 |
| 0.50 | 11 / 0 / 48 | 36 / 4 / 23 | 7 / 0 / 52 |

Per-image detections (aircraft a / ships s; GT in brackets) at 0.30:

| Image | GT | YOLOX | YOLOX tiled | RT-DETRv2-S | RT-DETRv2-N |
|---|---|---|---|---|---|
| Apron with parked aircraft | a 5 | a 1 | a 2 | a 8 | a 11 |
| Berbera airport | a 4 | 0 | 0 | 0 | 0 |
| Norfolk naval base | s 17 | s 4 | s 10 | s 0 | s 2 |
| Subic Bay | s 8 | s 9 | s 23 | s 7 | s 3 |
| Yokosuka | s 12 | s 5 | s 20 (+2 aircraft FP) | s 7 | s 1 |
| Petersburg marina | dense | s 2 | s 10 | s 1 | s 11 |
| Seattle/Alaskan Way | s 1 | s 0 | s 5, a 2 FP | s 6, a 4 FP | s 44 FP |
| Port Hueneme | s 12 | s 6 | s 19 | s 12 | s 44 |

## 4. Findings

1. **YOLOX-s is conservative.** Very few false positives (1), but it misses most objects in overhead/oblique views (recall 0.41) — consistent with COCO training and the limitation already stated in the app.
2. **RT-DETRv2-S (DOTA) is a modest improvement at one threshold, not a robust one.** F1 0.62 vs 0.57 at 0.30; it finds apron aircraft YOLOX misses, but it hallucinates aircraft on a seaport image, its score distribution is poorly calibrated (at 0.50 it collapses to recall 0.12 while YOLOX keeps 0.19), it found 0 of 17 Norfolk carriers/amphibious ships (large hulls seen obliquely), and needs 3–4× the latency and 2.6× the memory. The smaller RT-DETRv2-N is worse than YOLOX (82 false positives).
3. **Tiling helps recall at a cost.** F1 0.63 at 0.30, but 39 false positives (e.g. counting superstructures and ships twice, aircraft false alarms on ports) and ≈ 10× latency. It is the only improvement that is legally identical to what ships today.
4. **The VisDrone model is not applicable** (vehicles/pedestrians at drone altitude; 0 of the 59 scored objects, and it is non-commercial anyway).
5. **No candidate passes both tests required for replacement** ("measurably better" and "legally compatible"): the best-performing non-YOLOX option carries unresolved DOTA terms, and the legally clean one is not clearly better once false positives are weighed.
6. Statistical caveat: 8 images, hand-counted. These results are enough to *decline* a replacement, not to *prove* a ranking.

## 5. Decision and follow-ups

* **Shipped: unchanged YOLOX-s**, default threshold 0.35, caveats already in the UI ("COCO-trained; overhead views often missed").
* If aerial recall matters for a later release: (a) obtain a legal opinion on DOTA-derived weights, or (b) train/fine-tune on a permissively licensed overhead dataset (e.g. xView is CC BY-NC-SA — **not** suitable; check each dataset's terms), or (c) expose tiled YOLOX as an opt-in "high-recall (slower)" mode with explicit false-positive warning. None was implemented here.
* Reproduce: `eval/venv` (LibreYOLO 1.6, torch 2.14, onnxruntime), weights from `huggingface.co/LibreYOLO/<name>`, then `CONF=0.30 eval/venv/bin/python eval/cv_bench.py <yolox|yolox_tiled|rtdetr_n_obb|rtdetr_s_obb|p2_visdrone> [cpu|mps]`. Images and weights are git-ignored (`data/eval/`, `eval/venv/`).
