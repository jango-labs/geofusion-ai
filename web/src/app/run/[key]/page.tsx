"use client";
import { use } from "react";
import { useSearchParams } from "next/navigation";
import RunScreen from "@/components/RunScreen";
export default function Page({ params }: { params: Promise<{ key: string }> }) {
  const { key } = use(params); const sp = useSearchParams();
  return <RunScreen cardKey={key} mode={sp.get("mode") === "live" ? "live" : "offline"} />;
}
