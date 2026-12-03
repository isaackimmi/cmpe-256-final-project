import type { Vote } from "./types";

export function tripIdentity(destinationId: string | null | undefined, visitedIds: string[],
                             month?: number | null, homeRegionId?: string | null) {
  return JSON.stringify([destinationId ?? null, [...new Set(visitedIds)].sort(), month ?? null, homeRegionId ?? null]);
}

export function votesIdentity(votes: Record<string, Vote>) {
  return JSON.stringify(Object.entries(votes).sort(([a], [b]) => a.localeCompare(b)));
}
