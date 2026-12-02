# COMPONENT_PROVENANCE.md

Component provenance manifest. **Copied from the three reference platforms: nothing.**

| Component in GeoFusion | Origin | How obtained | Licence | Notes |
|---|---|---|---|---|
| All application code under `backend/geofusion/`, `web/src/`, `scripts/`, tests | written for this project in this session | original | project's own (no licence file added; private portfolio project) | independent design; ideas credited in `README.md` |
| Provider endpoint URLs (adsb.lol, USGS, NWS, FIRMS, NDBC, …) | public service documentation; some also appear in OSIRIS/Akashic source | **facts about third-party services**, not copied code | n/a | each provider's terms apply (`DATA_SOURCES.md`) |
| Provider-fallback order, live-test gate (`GEOFUSION_LIVE_TESTS`), AOI-style area selection | *idea* observed in OSIRIS (MIT) | re-implemented independently | MIT (no code taken, so no notice obligation) | credited in README |
| Layer/timeline/dossier concepts | *ideas* from AEGIS (no licence) and Akashic (AGPL-3.0+, adapted from World Monitor AGPL-3.0) | re-implemented independently; **no code, data, assets or text** taken | — | AGPL/unlicensed code was deliberately not read into the codebase beyond audit inspection |
| Oracle design tokens/CSS patterns | the user's own Personal AI Hub / AI PhotoVault (read-only) | values re-declared in `globals.css`; **no edits to those apps** | user-owned | parity enforced by `design.spec.ts` |
| Basemap geometry | Natural Earth, US Census | downloaded by `build_packs.py` | public domain | attribution on map |
| Detector weights | YOLOX release 0.1.1rc0 | downloaded by `build_packs.py cv` (not committed) | Apache-2.0 code; COCO-trained | `MODEL_INVENTORY.md` |
| Third-party libraries | PyPI / npm | package managers | see `THIRD_PARTY_NOTICES.md` | |
| Sample images | Wikimedia Commons | downloaded; licence verified via API at build; per-file attribution in `data/packs/cv/images.json` | Public domain / CC0 only | |

Reference clones in `reference-audit/` are inspection copies (git-ignored, never executed or modified).
