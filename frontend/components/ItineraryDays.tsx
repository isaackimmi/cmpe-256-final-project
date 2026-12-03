"use client";

import type { ReactNode } from "react";
import { ArrowRight, Moon, Sun, Sunrise, Sunset } from "lucide-react";
import type { PlanStop } from "../lib/types";

export function itineraryDays(stops: PlanStop[]) {
  const groups = new Map<number, PlanStop[]>();
  for (const stop of stops) groups.set(stop.day, [...(groups.get(stop.day) ?? []), stop]);
  return [...groups].sort(([a], [b]) => a - b);
}

const periodIcons = { Morning: Sunrise, Afternoon: Sun, Evening: Sunset };
const periodColors = { Morning: "text-(--morning)", Afternoon: "text-(--afternoon)", Evening: "text-(--evening)" };

interface Props {
  stops: PlanStop[];
  renderPlace: (stop: PlanStop) => ReactNode;
}

export function ItineraryDays({ stops, renderPlace }: Props) {
  return <div className="space-y-10" aria-label="Day-by-day itinerary">
    {itineraryDays(stops).map(([day, places]) => {
      const localities = [...new Set(places.map(place => place.locality).filter(Boolean))];
      return <section key={day} id={`itinerary-day-${day}`} aria-labelledby={`itinerary-day-${day}-title`} tabIndex={-1} className="scroll-mt-5">
        <header className="mb-5 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-(--edge) pb-3">
          <h3 id={`itinerary-day-${day}-title`} className="text-xl font-semibold tracking-tight">Day {day}</h3>
          <p className="text-xs text-(--muted)">{localities.join(" / ")}{localities.length ? " · " : ""}{places.length} {places.length === 1 ? "stop" : "stops"}</p>
        </header>
        <ol>
          {places.map((stop, index) => {
            const PeriodIcon = periodIcons[stop.period] ?? Moon;
            return <li key={stop.id} className="relative grid min-w-0 grid-cols-[2.25rem_minmax(0,1fr)] gap-x-2 pb-7 last:pb-0 sm:grid-cols-[5.5rem_2.5rem_minmax(0,1fr)] sm:gap-x-3">
              <div className={`hidden pt-2 text-sm font-medium sm:block ${periodColors[stop.period]}`}><span className="inline-flex items-center gap-1.5"><PeriodIcon className="size-3.5" aria-hidden="true" />{stop.period}</span></div>
              <div className="relative col-start-1 row-start-1 flex justify-center sm:col-start-2">
                {index < places.length - 1 && <svg aria-hidden="true" focusable="false" className="pointer-events-none absolute top-4 h-full w-9 overflow-visible text-(--blue)/65" viewBox="0 0 40 200" preserveAspectRatio="none">
                  <path d="M20 0 C20 35 34 35 34 70 S6 125 6 150 S20 180 20 200" fill="none" stroke="currentColor" strokeWidth="1.75" strokeDasharray="4 6" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
                </svg>}
                <span aria-hidden="true" className="relative z-1 mt-1 grid size-8 place-items-center rounded-full border border-(--blue)/35 bg-(--tint) text-xs font-semibold text-(--blue)">{index + 1}</span>
                <ArrowRight aria-hidden="true" className="pointer-events-none absolute top-3.5 left-[calc(50%+0.875rem)] size-3 text-(--blue)" />
              </div>
              <div className="min-w-0 sm:col-start-3">
                <p className={`mb-2 flex items-center gap-1.5 pt-2 text-xs font-medium sm:hidden ${periodColors[stop.period]}`}><PeriodIcon className="size-3.5" aria-hidden="true" />{stop.period}</p>
                {renderPlace(stop)}
              </div>
            </li>;
          })}
        </ol>
      </section>;
    })}
  </div>;
}
