# MODEL_INVENTORY.md

All models run **locally**. Nothing is called over the network except `127.0.0.1:11434` (Ollama). Hardware: Apple M4, 16 GB unified memory, shared with the other apps on this Mac.

## 1. Language / vision-language models (Ollama, pre-existing — nothing was pulled for GeoFusion)

| Model | Size / quant | Capabilities (from `ollama show`) | Role in GeoFusion | Measured |
|---|---|---|---|---|
| **`gemma4:e4b`** (default) | 7.5 B, Q4_K_M, 6.6 GB on disk | completion, vision, audio, tools, thinking | (a) planner: choose an approved scenario + bounded parameters (JSON-schema-constrained output, `think:false`); (b) sourced narrative; (c) AI hypotheses in cases; (d) optional image description | planner 2.8–6.0 s; narrative 6–16 s; image caption 9.0 s (first call includes model load ≈ 6 s) |
| `qwen3.5:9b` | 9.0 B, Q4_K_M, 6.6 GB | completion, vision, tools, thinking | not used by default; switch with `GEOFUSION_OLLAMA_MODEL` | not benchmarked |
| `nomic-embed-text` | 274 MB | embeddings | installed but **unused** (no feature needs embeddings) | — |

Why `gemma4:e4b`: it supports structured/tool output and vision, loads in ~6 s, and leaves headroom on a 16 GB machine that is also running other services. Ollama is shared; GeoFusion never pulls, deletes or reconfigures models and uses `keep_alive: 10m`.

### How the LLM is constrained
* **Planner**: sees only the catalogue of eight approved scenarios + their parameter schemas; must return `{template, params_json, rationale}`. Output is re-validated by `derive_params` (types, ranges, option lists); unknown keys are dropped; an unknown template becomes "not covered". It cannot emit SQL, code, URLs or file paths — there is no code path that would execute them (tested: `tests/test_cases_ai.py`).
* **Narrative**: receives a sanitized *evidence pack* (metrics, evidence claims, limits) — never raw feed text beyond sanitized/escaped, length-capped strings. Output must (1) cite existing evidence ids, (2) contain only numbers traceable to the bundle (tolerant of ×100/÷100/×1000 unit changes and rounding), (3) contain no URLs/HTML. Failing output is retried once, then **withheld** with the reason shown. Results never depend on it.
* **Hypotheses**: see only entity/edge facts; stored as `proposed`, can be noted or dismissed by the analyst; they never create relationships.
* Known weakness: the validator checks that numbers and citation ids exist, **not** that a sentence cites the semantically right evidence (e.g. a hospital count cited to a population claim passed once). Treat the narrative as a reading aid next to the evidence tab.

## 2. Computer vision

| Item | Detail |
|---|---|
| Detector | **YOLOX-s**, ONNX (`data/models/yolox_s.onnx`, 35,858,002 bytes, sha256 `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`), ONNX Runtime CPU |
| Source / licence | `github.com/Megvii-BaseDetection/YOLOX` release 0.1.1rc0 — **Apache-2.0** code; weights trained on COCO 2017 (80 classes). Chosen over Ultralytics YOLO (AGPL-3.0) to avoid copyleft. |
| Input / decode | 640×640 letterbox, BGR float 0–255, YOLOX grid decode, class-aware NMS 0.45, default confidence 0.35 |
| Latency (this Mac, CPU) | 40–50 ms typical per image; 180–250 ms on the first call or when the machine is busy |
| Faces / identity | **No face detection or recognition anywhere.** 'person' is just a COCO class that can be counted. |
| Geolocation | Only from EXIF GPS if present; otherwise the image is *not* placed on a map and never guessed |
| Upload validation | magic-byte JPEG/PNG only, ≤12 MB, ≤60 MP, full decode, filename discarded, results written under random ids, exports quota 400 MB |

### Measured results on the bundled public-domain samples (conf 0.35 unless noted)

| # | Image (Wikimedia Commons, public domain) | View | Detector output | Reading |
|---|---|---|---|---|
| 0 | Port Hueneme harbour, US Navy photo | overhead | boat ×4 (×6 at 0.25, ×2 at 0.5) | plausible; threshold-sensitive; small craft/vehicles missed |
| 1 | Berbera airport (DoD) | overhead | **nothing** at 0.25/0.35/0.5 | **known failure**: overhead aircraft are out of distribution; absence ≠ no aircraft |
| 2 | Alaskan Way viaduct, Seattle (HAER) | overhead | **"train" ×3** (+truck at 0.25) | **mislabel**: road structure called a train |
| 3 | US Navy destroyer underway | side-on | boat ×1 | correct class, count of 1 |
| 4 | C-17 at Joint Base Andrews | side-on | airplane ×2, person ×2 | plausible (in-distribution) |
| 5 | I-5 traffic, FHWA 1967 | ground | **"train" ×1**, no cars | **poor** (vintage vehicles/occlusion) |

Annotated outputs: `docs/screenshots/cv-0.jpg … cv-5.jpg`. Confidence scores are raw detector scores, **not calibrated probabilities**; counts are detections above a threshold, not a census. Generic COCO detectors transfer poorly to aerial/satellite imagery — GeoFusion makes **no** satellite-recognition accuracy claim. Optional comparison/segmentation features are **not implemented** (disabled rather than half-working).

### Vision-language description
`gemma4:e4b` can describe an image (prompt: only what is visible, no identification, no location guessing). It is shown in a separate, labelled block ("VLM description — may be inaccurate; not detector output"). Example for image 0: "An aerial view captures a large harbor area with several docked ships and industrial buildings…" (9.0 s).

## 3. Disk and memory footprint of models

| Item | Disk | RAM |
|---|---|---|
| YOLOX-s ONNX | 34 MB (`data/models/`) | included in the API process: **41 MB idle → 570 MB after running all eight scenarios once** (parsed packs, GeoPandas, ONNX session); measured with `ps` |
| Ollama models | pre-existing (≈13.2 GB for the two LLMs, shared with other apps) | `ollama ps` reports 0.26 GB for the loaded `gemma4:e4b` entry (Ollama's own accounting; total system impact not independently measured) |

## Release 1.1 — comparative evaluation of aerial detectors
YOLOX-s was benchmarked against YOLOX + tiled inference, RT-DETRv2-N/S OBB (DOTA, via LibreYOLO), and a VisDrone YOLOv9-P2 model on 8 aerial images (count-level, hand-annotated). **No replacement was made**: the best alternative (RT-DETRv2-S-OBB, F1 0.62 vs 0.57) inherits DOTA's academic-only dataset terms, needs 3–4× latency / 2.6× memory and hallucinated aircraft on a seaport; the VisDrone weights are CC BY-NC-SA; Ultralytics models are AGPL-3.0. Full licensing table, numbers and method limits: `CV_MODEL_EVALUATION.md`.
