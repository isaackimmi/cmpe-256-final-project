"use client";

import { lazy, Suspense, useMemo, useRef, useState } from "react";
import { TripHeader } from "../components/TripHeader";
import { Sidebar, SidebarContent } from "../components/ui/Sidebar";
import { ItineraryDialog } from "../components/ItineraryDialog";
import { TripResults } from "../components/TripResults";
import { TripSetup } from "../components/TripSetup";
import { MapLoading } from "../components/MapLoading";
import { Button } from "../components/ui/Button";
import { useDemoTrip } from "../hooks/useDemoTrip";
import { useRecommendations } from "../hooks/useRecommendations";
import { sessionRequest, useItinerarySession } from "../hooks/useItinerarySession";
import { tripIdentity } from "../lib/itinerary";
import { useTheme } from "../hooks/useTheme";
import type {
  Bounds,
  Destination,
  Place,
} from "../lib/types";

const MapView = lazy(() => import("../components/MapView"));

type Trip = { destination: Destination | null; visited: Place[]; home: Destination | null; month: number | null };

export default function Home() {
  const { theme, toggle } = useTheme();
  const demo = useDemoTrip();
  const [trip, setTrip] = useState<Trip>({ destination: null, visited: [], home: null, month: null });
  const tripRevision = useRef(0);
  const { destination, visited, home, month } = trip;
  const [restoreSubmitFocus, setRestoreSubmitFocus] = useState(false);
  const itinerary = useItinerarySession();
  const { session } = itinerary;
  const [editing, setEditing] = useState(false);
  const [bounds, setBounds] = useState<Bounds | undefined>();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [cameraRevision, setCameraRevision] = useState(0);
  const [dialogOpen, setDialogOpen] = useState(false);
  const request = useMemo(() => session ? sessionRequest(session, bounds) : null,
    [session, bounds]);
  const recommendations = useRecommendations(request, session?.accepted);
  const results = recommendations.data?.results ?? [];
  const selected = results.find(place => place.id === selectedId) ?? results[0];

  function startTrip() {
    if (!destination || !visited.length || !home || !month) return;
    itinerary.begin({ tripworld_region_id: destination.id, visited_place_ids: visited.map(place => place.id),
      home_region_id: home.id, dest_month: month });
    setBounds(undefined);
    setSelectedId(null);
    setDialogOpen(false);
    setEditing(false);
    setCameraRevision(revision => revision + 1);
  }

  async function loadSampleTrip() {
    const revision = tripRevision.current;
    const result = await demo.refetch();
    // Never replace input the user has started editing while the sample loads.
    if (result.isSuccess && result.data && tripRevision.current === revision) {
      updateTrip(result.data);
    }
  }

  function updateTrip(next: Trip) {
    tripRevision.current += 1;
    if (tripIdentity(next.destination?.id, next.visited.map(p => p.id), next.month, next.home?.id) !==
        tripIdentity(destination?.id, visited.map(p => p.id), month, home?.id)) {
      itinerary.clear();
      setBounds(undefined);
      setDialogOpen(false);
      setSelectedId(null);
    }
    setTrip(next);
  }

  function changeBounds(next: Bounds) {
    if (dialogOpen || editing || !session || JSON.stringify(next) === JSON.stringify(bounds)) return;
    setBounds(next);
  }

  function searchWholeDestination() {
    setBounds(undefined);
    setCameraRevision(revision => revision + 1);
  }

  return (
    <main className="relative isolate h-svh min-h-[420px] overflow-hidden bg-(--maphalo) font-sans text-[15px] leading-[1.4] text-(--ink) max-[700px]:flow-root max-[700px]:h-auto max-[700px]:min-h-svh max-[700px]:overflow-visible max-[700px]:bg-(--glass)">
      <TripHeader theme={theme} toggle={toggle} hasMap />
      <section
        id="trip-map"
        tabIndex={-1}
        className="absolute inset-0 max-[701px]:relative max-[701px]:inset-auto max-[701px]:h-[calc(34svh+56px)] max-[701px]:min-h-[210px]"
        aria-label="Recommendation map"
      >
        <Suspense fallback={<MapLoading />}>
          <MapView
            cameraRevision={cameraRevision}
            receivedResults={!!recommendations.data}
            bounded={Boolean(request?.bounds)}
            results={request ? results : []}
            destinationId={request?.tripworld_region_id ?? null}
            previewDestinationId={destination?.id ?? null}
            onReset={bounds ? searchWholeDestination : undefined}
            selectedId={selected?.id ?? null}
            likedPlaceIds={Object.entries(session?.acceptedVotes ?? {})
              .filter(([, vote]) => vote === "like").map(([id]) => id)}
            onSelect={setSelectedId}
            onBoundsChange={changeBounds}
            theme={theme}
          />
        </Suspense>
      </section>
      <Sidebar
        id="trip-planner"
        tabIndex={-1}
        className="glass-surface absolute top-[90px] left-5 z-2 max-h-[calc(100%-112px)] w-[350px] overflow-auto rounded-[22px] p-[25px] max-[700px]:relative max-[700px]:inset-auto max-[700px]:-mt-px max-[700px]:w-full max-[700px]:max-h-none max-[700px]:rounded-[20px_20px_0_0] max-[700px]:px-[21px] max-[700px]:pt-[22px] max-[700px]:pb-5 max-[700px]:[header+&]:mt-[63px]"
        aria-label="Trip planner"
      >
        <SidebarContent className="gap-0 flex-none">
          {session && !editing && destination ? (
            <TripResults
              destination={destination.name}
              recommendations={recommendations}
              itinerary={
                <ItineraryDialog
                  key={session.id}
                  destination={destination.name}
                  results={results}
                  votes={session.votes}
                  acceptedVotes={session.acceptedVotes}
                  names={session.names}
                  generated={!!session.accepted}
                  dirty={itinerary.dirty}
                  turns={session.turns}
                  enabled={!!recommendations.data && !recommendations.isFetching}
                  open={dialogOpen}
                  setOpen={next => {
                    setDialogOpen(next);
                    if (next && itinerary.startPlan(results)) setBounds(undefined);
                  }}
                  busy={itinerary.busy}
                  error={itinerary.error}
                  canGenerate={!session.accepted || itinerary.dirty || recommendations.isError}
                  change={itinerary.stage}
                  send={message => {
                    setBounds(undefined);
                    itinerary.chat(message, results);
                  }}
                  retry={itinerary.retry}
                />
              }
              selected={selected}
              onSelect={setSelectedId}
              onEdit={() => {
                setDialogOpen(false);
                setRestoreSubmitFocus(true);
                setEditing(true);
              }}
              resetBounds={bounds ? searchWholeDestination : undefined}
            />
          ) : (
            <>
              <TripSetup
                visited={visited}
                destination={destination}
                home={home}
                month={month}
                setHome={(next) => updateTrip({ ...trip, home: next })}
                setMonth={(next) => updateTrip({ ...trip, month: next })}
                onInteract={() => { tripRevision.current += 1; }}
                setVisited={(next) =>
                  updateTrip({ ...trip, visited: next })
                }
                setDestination={(next) =>
                  updateTrip({ ...trip, destination: next })
                }
                submit={startTrip}
                autoFocusSubmit={restoreSubmitFocus}
                resume={session ? () => setEditing(false) : undefined}
              />
              {!destination && !visited.length && (
                <div className="mt-3">
                  <Button variant="ghost" disabled={demo.isFetching || demo.isPaused}
                    onClick={loadSampleTrip}>
                    {demo.isFetching ? "Loading sample trip…" : "Try a sample trip"}
                  </Button>
                </div>
              )}
            </>
          )}
        </SidebarContent>
      </Sidebar>
    </main>
  );
}
