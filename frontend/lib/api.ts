export class HttpError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export function shouldRetryRequest(failureCount: number, error: Error) {
  if (failureCount >= 1) return false;
  if (error instanceof HttpError) {
    return error.status === 408 || error.status === 429 || error.status >= 500;
  }
  return error instanceof TypeError;
}

export async function fetchJson<T>(
  url: string,
  options: RequestInit,
): Promise<T> {
  const response = await fetch(url, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const message = body?.error ?? body?.detail;
    throw new HttpError(
      typeof message === "string"
        ? message
        : `Request failed (${response.status})`,
      response.status,
    );
  }
  return response.json();
}

export type ErrorTask = "destinations" | "places" | "recommendations" | "feedback" | "sample";

// Deliberately keep server details out of the UI (paths, configuration, provider errors).
export function errorMessage(error: unknown, task: ErrorTask): string {
  const subject = {
    destinations: "search destinations", places: "search past places",
    recommendations: "load recommendations", feedback: "update your itinerary",
    sample: "load the sample trip",
  }[task];
  const status = error instanceof HttpError ? error.status : null;
  if (status === 429) return "Too many requests. Please wait a moment before trying again.";
  if (status === 409) return "We couldn’t use this trip’s saved feedback. Update it in Build itinerary, or start a fresh search.";
  if (status === 400 || status === 422) return task === "places" || task === "destinations"
    ? "We couldn’t use that search. Try a different search term."
    : "We couldn’t use those trip details. Check your selections and try again.";
  return `We couldn’t ${subject}. Please try again. Your selections are still here.`;
}
