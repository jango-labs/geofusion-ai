"use client";
import LiveMap from "@/components/LiveMap";
export default function Page() { return <div style={{ "--panel-w": "340px" } as React.CSSProperties}><LiveMap layers={["aircraft", "alerts", "earthquakes", "buoys", "fires", "storms"]} bbox={[-78.6, 35.6, -74.4, 38.6]} /></div>; }
