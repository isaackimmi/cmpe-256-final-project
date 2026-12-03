"use client";

import { useRef, useState } from "react";
import { ArrowRight, ChevronDown, MapPin, X } from "lucide-react";
import { useDestinationSearch, usePlaceSearch, useHomeRegionSearch } from "../hooks/useSearch";
import type { Destination, Place } from "../lib/types";
import { cn } from "../lib/utils";
import { plannerStyles } from "./plannerStyles";
import { SearchField } from "./SearchField";
import { ScrollArea } from "./ui/ScrollArea";
import { Button } from "./ui/Button";
import { Label } from "./ui/Label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/Select";

type Props = {
  home: Destination | null;
  month: number | null;
  setHome: (home: Destination) => void;
  setMonth: (month: number | null) => void;
  visited: Place[];
  destination: Destination | null;
  setVisited: (places: Place[]) => void;
  setDestination: (destination: Destination) => void;
  onInteract: () => void;
  submit: () => void;
  autoFocusSubmit: boolean;
  resume?: () => void;
};

export function TripSetup({
  home, month, setHome, setMonth,
  visited,
  destination,
  setVisited,
  setDestination,
  onInteract,
  submit,
  autoFocusSubmit,
  resume,
}: Props) {
  const [placeText, setPlaceText] = useState("");
  const [homeText, setHomeText] = useState("");
  const [homeOpen, setHomeOpen] = useState(false);
  const [editingHome, setEditingHome] = useState(false);
  const homes = useHomeRegionSearch(homeText, homeOpen);
  const [destinationText, setDestinationText] = useState("");
  const [editingDestination, setEditingDestination] = useState(false);
  const [placesOpen, setPlacesOpen] = useState(false);
  const [destinationsOpen, setDestinationsOpen] = useState(false);
  const places = usePlaceSearch(placeText, placesOpen);
  const destinations = useDestinationSearch(destinationText, destinationsOpen);
  const matches = places.data?.pages.flatMap((page) => page.items) ?? [];

  const restoreDestinationFocus = useRef(false);
  const restoreHomeFocus = useRef(false);

  function closeHomeEditor() {
    restoreHomeFocus.current = true;
    setHomeText("");
    setHomeOpen(false);
    setEditingHome(false);
  }

  function closeDestinationEditor() {
    restoreDestinationFocus.current = true;
    setDestinationText("");
    setDestinationsOpen(false);
    setEditingDestination(false);
  }

  return (
    <section className="enter" onFocusCapture={onInteract}>
      <h1>Plan your visit</h1>
      {destination && !editingDestination ? (
        <>
          <span className={plannerStyles.label}>Destination</span>
          <Button
            variant="ghost"
            ref={(button) => {
              if (button && restoreDestinationFocus.current) {
                restoreDestinationFocus.current = false;
                button.focus({ preventScroll: true });
              }
            }}
            className={cn(plannerStyles.field, "w-full text-left text-[15px] font-normal whitespace-normal")}
            aria-label={`Change destination: ${destination.name}`}
            onClick={() => setEditingDestination(true)}
          >
            <MapPin size={18} />
            <span className="min-w-0 flex-1 wrap-anywhere text-(--ink)">
              {[destination.name, destination.country]
                .filter(Boolean)
                .join(", ")}
              {destination.canonical_metro_label && destination.canonical_metro_label !== destination.name && (
                <small className="block text-xs text-(--muted)">
                  {destination.canonical_metro_label} area
                </small>
              )}
            </span>
            <ChevronDown size={16} />
          </Button>
        </>
      ) : (
        <div className="relative">
          <SearchField<Destination>
            label="Destination"
            expanded={destinationsOpen}
            onOpenChange={setDestinationsOpen}
            placeholder="Search cities or regions"
            autoFocus={editingDestination}
            text={destinationText}
            setText={setDestinationText}
            onSelect={(item) => {
              setDestination(item);
              closeDestinationEditor();
            }}
            items={destinations.data?.pages.flatMap((page) => page.items) ?? []}
            detail={(city) => [
              city.country,
              city.canonical_metro_label && city.canonical_metro_label !== city.name
                ? `${city.canonical_metro_label} area` : null,
            ].filter(Boolean).join(" · ")}
            query={destinations}
          />
          {editingDestination && (
            <Button
              variant="ghost"
              className="absolute -top-1 right-0 h-[26px] text-[13px] text-(--blue)"
              onClick={closeDestinationEditor}
            >
              Cancel
            </Button>
          )}
        </div>
      )}
      <div className="mt-5 space-y-4">
        <div>
          <Label htmlFor="travel-month" className={plannerStyles.label}>Travel month</Label>
          <Select value={month ? String(month) : ""} onValueChange={(value) => setMonth(Number(value))}>
            <SelectTrigger id="travel-month" className={cn(plannerStyles.field, "w-full text-(--ink)")}>
              <SelectValue placeholder="Select a month" />
            </SelectTrigger>
            <SelectContent className="border-(--edge) bg-(--surface) text-(--ink)">
              {Array.from({ length: 12 }, (_, i) => (
                <SelectItem key={i + 1} value={String(i + 1)} className="focus:bg-(--tint) focus:text-(--ink)">
                  {new Date(2024, i, 1).toLocaleString("en", { month: "long" })}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        {home && !editingHome ? (
          <div>
            <span className={plannerStyles.label}>Home region</span>
            <Button variant="ghost" className={cn(plannerStyles.field, "w-full whitespace-normal text-left font-normal")}
              ref={(button) => {
                if (button && restoreHomeFocus.current) {
                  restoreHomeFocus.current = false;
                  button.focus({ preventScroll: true });
                }
              }}
              aria-label={`Change home region: ${home.name}`} onClick={() => setEditingHome(true)}>
              <MapPin size={18} />
              <span className="min-w-0 flex-1 wrap-anywhere text-(--ink)">
                {[home.name, home.country].filter(Boolean).join(", ")}
                {home.canonical_metro_label && home.canonical_metro_label !== home.name && (
                  <small className="block text-xs text-(--muted)">{home.canonical_metro_label} area</small>
                )}
              </span>
              <ChevronDown size={16} />
            </Button>
          </div>
        ) : (
          <div className="relative">
            <SearchField<Destination> label="Home region" placeholder="Search your home city or region"
              autoFocus={editingHome}
              expanded={homeOpen} onOpenChange={setHomeOpen} text={homeText} setText={setHomeText}
              items={homes.data?.pages.flatMap((page) => page.items) ?? []} query={homes}
              detail={(city) => [city.country, city.canonical_metro_label].filter(Boolean).join(" · ")}
              onSelect={(item) => { setHome(item); closeHomeEditor(); }} />
            {home && <Button variant="ghost" aria-label="Cancel home change"
              className="absolute -top-1 right-0 h-[26px] text-[13px] text-(--blue)"
              onClick={closeHomeEditor}>Cancel</Button>}
          </div>
        )}
      </div>
      <section className={plannerStyles.history}>
        <h2>Previously visited destinations</h2>
        <p>Add the specific places you visited on earlier trips.</p>
        <SearchField<Place>
          label="Search previously visited places"
          expanded={placesOpen}
          onOpenChange={setPlacesOpen}
          hideLabel
          placeholder="Search past places"
          text={placeText}
          setText={setPlaceText}
          items={matches.filter(
            (place) => !visited.some((v) => v.id === place.id),
          )}
          detail={(place) => place.locality ?? ""}
          onSelect={(place) => setVisited([...visited, place])}
          query={places}
        />
        <ScrollArea className={plannerStyles.visits}>
          <ul aria-label="Selected past places" className="divide-y divide-(--edge)">
            {visited.map((place) => (
              <li key={place.id} className="flex w-full items-center gap-[11px] py-[9px] text-left">
                <span className="grid size-8 shrink-0 place-items-center rounded-[10px] bg-(--tint) text-(--blue)">
                  <MapPin size={17} />
                </span>
                <div className="min-w-0 wrap-anywhere">
                  <strong className="block text-sm leading-[1.4] font-[630]">{place.name}</strong>
                  {place.locality && <small className="mt-px block text-xs leading-[1.4] text-(--muted)">{place.locality}</small>}
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  className="ml-auto size-[30px] rounded-full text-(--muted) hover:bg-(--tint)"
                  aria-label={`Remove ${place.name}`}
                  onClick={() =>
                    setVisited(visited.filter((item) => item.id !== place.id))
                  }
                >
                  <X size={15} />
                </Button>
              </li>
            ))}
          </ul>
        </ScrollArea>
      </section>
      {resume && (
        <Button variant="outline" className="mb-2 w-full" onClick={resume}>
          Back to results
        </Button>
      )}
      <Button
        className={plannerStyles.primaryButton}
        autoFocus={autoFocusSubmit}
        disabled={!visited.length || !destination || !home || !month || editingDestination || editingHome}
        onClick={submit}
      >
        Find places <ArrowRight size={18} />
      </Button>
    </section>
  );
}
