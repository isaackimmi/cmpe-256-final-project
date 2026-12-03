"use client";

import { useQuery } from "@tanstack/react-query";
import { fetchJson } from "../lib/api";
import type { Destination, Place, SearchPage } from "../lib/types";

// Resolve an optional sample against the same real catalogs used by both pickers.
async function findSample<T extends { id: string }>(
  catalog: "places" | "destinations",
  name: string,
  id: string | null,
  signal: AbortSignal,
) {
  const query = new URLSearchParams({ q: name, limit: "1" });
  const page = await fetchJson<SearchPage<T>>(
    `/api/${catalog}/search?${query}`,
    { signal },
  );
  return id ? page.items.find((item) => item.id === id) : page.items[0];
}

export function useDemoTrip() {
  return useQuery({
    queryKey: ["optional-sample-trip", "real-catalogs"],
    enabled: false,
    retry: false,
    staleTime: Infinity,
    queryFn: async ({ signal }) => {
      const [destination, coffee, museum] = await Promise.all([
        findSample<Destination>("destinations", "Kyoto", "Q35765", signal),
        findSample<Place>("places", "coffee", null, signal),
        findSample<Place>("places", "museum", null, signal),
      ]);
      if (!destination || !coffee || !museum) throw new Error("Sample places unavailable");
      return { destination, visited: [coffee, museum] };
    },
  });
}
