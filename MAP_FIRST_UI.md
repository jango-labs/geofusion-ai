# MAP_FIRST_UI.md — map-first domain workspaces and the missing geographic layers

## Root causes (diagnosed along data pack → registry → API → geometry → layer config → MapLibre)
| Symptom | Root cause | Evidence |
|---|---|---|
| **Population, Electoral Geography, Infrastructure showed no map at all** | **Missing integration, not missing data and not a rendering fault.** These three domain pages were built from a scenario card only (`DomainPage` rendered a map solely when a `live` source list was passed, and none of the three passed one). The scenario *result* pages draw their layers; the domain pages never mounted a map. | Packs hold the data: 544 tracts, 510 VTDs, 11 congressional districts, 133 counties, 82 hospitals, 18 airports, 9,173 flood polygons. Geometry checks: no null geometries, all coordinates in WGS-84 range (the packs are EPSG:4326 GeoJSON), bboxes land in Virginia / California as expected. |
| Aviation / Maritime / Weather: map pushed below the fold | A heading, intro paragraph, notes and a full-size scenario card stacked above a `68vh` map. | Screenshot evidence supplied; map top ≈ 460 px at 1440×900. |
| Geometry problems found while checking the path | 2 voting districts and 809 flood polygons were self-intersecting (invalid) after packaging; 13 tracts (water-only) have no land area so density is null; the voting-age population measure was not in the pack. | `shapely.is_valid`, null counts. Fixes below. |
| Rendering issues found during browser validation | MapView hid layers whose pack `default_visible` was false even after the user ticked them (fixed by passing explicit visibility); hover/selection helper layers had to be exempt from the layer-diff cleanup. | real-browser tests |

## What changed
* **Layout (all six domain pages):** slim toolbar (title · scenario selector · *Run scenario* · *Live refresh* · About · Hide/Show panel) → one-line **status bar** (state badge, feature count, resolution, as-of, source id per visible layer) → map + right panel. Map = **≈ 69 %** of the workspace at 1440×900 and 1280×800 (panel `clamp(310px, 26vw, 380px)`), starts at y ≈ 124 px, no page scrolling; the panel scrolls internally and **collapses** (map grows ≥ 1.3×, canvas follows the container). Descriptions, methodology, AI capabilities and source lists live in the panel's collapsed **About** section (also opened by the toolbar's About button). Below 1200 px the panel stacks under the map.
* **`/api/domain/{population|electoral|infrastructure}/map`** (`domain_maps.py`): packaged layers with provenance, resolution label, legend, tooltip fields, measures, feature counts, unavailable categories. Geometry is repaired (`make_valid`; area-less slivers dropped and counted) and ids/labels are added.
* **`StaticDomainMap`**: layer groups with toggles/opacity/legend/source; thematic *Colour by* selector; hover tooltips + outline highlight; click-to-inspect (attributes, state badge, resolution, attribution, licence, as-of); geographic search with zoom-to-feature; *Zoom to data* / *Reset view*; basemap switch; feature counts; "Not available (and why)".
* **MapView**: generic point clustering (`style.cluster`), tooltips, hover highlight; cluster-count labels reuse the existing DOM-label mechanism.
* **New data (additive):** `hr_vtd20_vap.json` — 2020 voting-age population per VTD (P.L. 94-171 table P3), joined only after the total-population column matched the geometry pack for all 510 VTDs. Built by `backend/scripts/add_vtd_vap.py`; `hr_vtd20.geojson` is untouched; the electoral manifest gained one entry.

## Layers, counts and resolutions
| Domain | Layer | Features | Resolution / vintage | Source |
|---|---|---|---|---|
| Population | Census tracts (choropleth: density, population, housing units, SVI percentile, % 65+, % poverty, % no vehicle, % disability) | **544** (13 water-only tracts = "no data") | census tract; 2020 decennial counts, ACS 2018–2022 / SVI 2022 | Census TIGERweb + P.L. 94-171; CDC/ATSDR SVI |
| Population | County / independent-city boundaries | **44** touching the study area | boundaries only — **no county statistics are shown** (tract coverage is partial) | Census cartographic boundary 2022 |
| Population | Hospitals (context, off by default) | 16 | point, address-geocoded | CMS + Census Geocoder |
| Electoral | Voting districts (choropleth: population, **voting-age population**, 18+ share, density) | **510** | 2020 Census VTD (Hampton Roads); *not* precincts | Census TIGER2020PL + P.L. 94-171 (P1, P3) |
| Electoral | Congressional districts, 118th Congress | **11** | district, boundaries only (statewide) | Census cartographic boundary 2022 |
| Electoral | Counties & independent cities | **133** | boundaries only (statewide) | Census cartographic boundary 2022 |
| Infrastructure | Hospitals (clustered) | **82** (HR 16 · SF Bay 56 · N. California 10) | point, address-geocoded; static listing | CMS Hospital General Information + Census Geocoder |
| Infrastructure | Airports (clustered) | **18** | point | OurAirports |
| Infrastructure | FEMA effective flood zones (off by default) | **9,169** (4 degenerate slivers dropped of 9,173) | flood-zone polygons, Norfolk / Virginia Beach core | FEMA NFHL |
| Infrastructure | USGS ShakeMap MMI contours + epicentre, 2014 South Napa (off by default) | 11 + 1 | modelled contours (historical event) | USGS |
| Infrastructure | **Energy infrastructure, broadband** | — | **Unavailable** (EIA / FCC need free keys that are not configured); listed with the reason, nothing estimated | — |
| Electoral | **Election results, precinct boundaries** | — | **Unavailable** — no results loaded (MEDSL needs the Harvard Dataverse guestbook); no uniformly licensed precinct shapefile. No party, vote or voter-behaviour data appears anywhere (tested). | — |

## Limitations
* Population/electoral geometry covers the Hampton Roads / Chesapeake study area (congressional districts and counties are statewide); infrastructure covers three packaged study areas. Nothing outside them is estimated.
* Block-group/block geometry is not packaged; the finest population geography is the census tract.
* VTDs are Census geography derived from state-submitted precincts and may not match current precincts. Voting-age population is a Census count — not registered voters or turnout.
* Hospital positions come from address geocoding (82–94 % matched) and unmatched facilities are absent; records are static and do not show operating status.
