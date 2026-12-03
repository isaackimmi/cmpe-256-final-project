import type { Vote } from "./types";

export function tripIdentity(destinationId: string | null | undefined, visitedIds: string[],
                             month?: number | null, homeRegionId?: string | null) {
  return JSON.stringify([destinationId ?? null, [...new Set(visitedIds)].sort(), month ?? null, homeRegionId ?? null]);
}

export function votesIdentity(votes: Record<string, Vote>) {
  return JSON.stringify(Object.entries(votes).sort(([a], [b]) => a.localeCompare(b)));
}


export const INITIAL_ITINERARY_PROMPT = "Create my first itinerary from my travel recommendations. Group nearby stops into days, give me a thoughtful mix, and introduce each place with a short description so I can choose my favorites and refine the next version.";
