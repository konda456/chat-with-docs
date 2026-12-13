"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { api } from "@/lib/api";

export default function Home() {
  const router = useRouter();
  useEffect(() => {
    api
      .me()
      .then(() => router.replace("/workspace"))
      .catch(() => router.replace("/login"));
  }, [router]);
  return <div className="grid h-screen place-items-center text-sm text-slate-400">Loading…</div>;
}
