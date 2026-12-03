import { MapPin, Route } from "lucide-react";

export function ItineraryLoading() {
  return <section aria-label="Preparing your first itinerary" className="mx-auto max-w-lg py-6 sm:py-10">
    <div className="mb-8 text-center">
      <Route className="mx-auto mb-4 size-8 text-(--blue)" strokeWidth={1.5} aria-hidden="true" />
      <h2 className="text-xl font-semibold">Your first days are taking shape</h2>
      <p className="mx-auto mt-2 max-w-[35ch] text-sm leading-relaxed text-(--muted)">Finding your mix of places and putting them in order. You'll get to know each stop before choosing your favorites.</p>
    </div>
    <div aria-hidden="true" className="mx-auto max-w-sm space-y-5">
      {[0, 1, 2].map(index => <div key={index} className="relative grid grid-cols-[2rem_minmax(0,1fr)] gap-4">
        <div className="relative flex justify-center pt-4">
          {index < 2 && <svg className="pointer-events-none absolute top-7 h-[calc(100%+1.25rem)] w-8 text-(--blue)/60" viewBox="0 0 32 120" preserveAspectRatio="none">
            <path className="itinerary-loading-route" d="M16 0 C34 30 -2 75 16 120" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="4 6" vectorEffect="non-scaling-stroke" />
          </svg>}
          <span className="relative z-1 grid size-7 place-items-center rounded-full bg-(--tint) text-(--blue)"><MapPin className="size-3.5" /></span>
        </div>
        <div className="space-y-3 rounded-xl border border-(--edge) px-4 py-5 motion-safe:animate-pulse">
          <div className={`h-3 rounded-sm bg-(--tint) ${index === 1 ? 'w-2/3' : 'w-1/2'}`} />
          <div className="h-2 rounded-sm bg-(--edge)/60" />
          <div className="h-2 w-4/5 rounded-sm bg-(--edge)/60" />
        </div>
      </div>)}
    </div>
    <p className="mt-8 text-center text-xs text-(--muted)">This may take a minute. You can close this window while your buddy plans.</p>
  </section>;
}
