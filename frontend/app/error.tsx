"use client";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return <main className="grid min-h-svh place-content-center gap-4 bg-(--surface) p-6 text-(--ink)">
    <h1 className="text-2xl font-semibold">We couldn’t display the planner</h1>
    <p>Please try again. If the problem continues, reload this page.</p>
    <button type="button" onClick={reset} className="w-fit rounded-lg border border-(--edge) px-4 py-3 focus-visible:outline-2">Try again</button>
  </main>;
}
