// MapLibre GL 6 ships its web worker as ES modules; bundlers rewrite the worker URL incorrectly, so serve the
// worker + shared chunk as plain static files and point MapLibre at them (setWorkerUrl in MapView.tsx).
import { copyFileSync, mkdirSync } from "node:fs";
const dist = new URL("../node_modules/maplibre-gl/dist/", import.meta.url), out = new URL("../public/maplibre/", import.meta.url);
mkdirSync(out, { recursive: true });
for (const f of ["maplibre-gl-worker.mjs", "maplibre-gl-shared.mjs"]) copyFileSync(new URL(f, dist), new URL(f, out));
console.log("maplibre worker files copied to public/maplibre/");
