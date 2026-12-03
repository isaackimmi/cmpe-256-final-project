"use client";

import { useQuery } from "@tanstack/react-query";
import { fetchJson } from "../lib/api";
import type { Destination, Place, SearchPage } from "../lib/types";

// Resolve the initial sample against the same catalogs used by both pickers.
async function findSample<T extends { id: string }>(
  catalog: "places" | "destinations",
  name: string,
  id: string,
  signal: AbortSignal,
) {
  const query = new URLSearchParams({ q: name });
  const page = await fetchJson<SearchPage<T>>(
    `/api/${catalog}/search?${query}`,
    { signal },
  );
  return page.items.find((item) => item.id === id);
}

export function useDemoTrip() {
  return useQuery({
    queryKey: ["sample-trip", "cleaned-poi-ids"],
    staleTime: Infinity,
    queryFn: async ({ signal }) => {
      const [destination, park, gardens, home] = await Promise.all([
        findSample<Destination>("destinations", "Kyoto", "Q35765", signal),
        findSample<Place>("places", "Gunnersbury Park", "foursquare:4d52bfb4e02754813108b8b6", signal),
        findSample<Place>("places", "Kensington Gardens", "foursquare:4b7ffcd1f964a520e94830e3", signal),
        findSample<Destination>("destinations", "London", "Q84", signal),
      ]);
      if (!destination || !park || !gardens || !home) return null;
      return { destination, visited: [park, gardens], home, month: 6 };
    },
  });
}
