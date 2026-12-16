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
  return <div className="grid h-dvh place-items-center text-sm text-subtle">Loading…</div>;
}
