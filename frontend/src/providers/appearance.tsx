"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "@/lib/api";
import type { Appearance } from "@/lib/appearance";

export function useAppearance() {
  return useQuery({
    queryKey: ["platform", "appearance"],
    queryFn: () => api<Appearance>("/public/appearance", undefined, false),
  });
}

export function PlatformFavicon() {
  const { data } = useAppearance();
  useEffect(() => {
    if (!data?.favicon_url) return;
    const link = document.createElement("link");
    link.rel = "icon";
    link.href = data.favicon_url;
    document.head.append(link);
    return () => link.remove();
  }, [data?.favicon_url]);
  return null;
}
