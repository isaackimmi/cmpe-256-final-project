import type { Vote } from "./types";

export function tripIdentity(destinationId: string | null | undefined, visitedIds: string[]) {
  return JSON.stringify([destinationId ?? null, [...new Set(visitedIds)].sort()]);
}

export function votesIdentity(votes: Record<string, Vote>) {
  return JSON.stringify(Object.entries(votes).sort(([a], [b]) => a.localeCompare(b)));
}
