"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { shouldRetryRequest, errorMessage, type ErrorTask } from "../lib/api";
import { ToastProvider, useToast } from "../components/ui/Toasts";

function queryTask(key: readonly unknown[]): ErrorTask | null {
  if (key[0] === "search") return key[1] === "places" ? "places" : "destinations";
  if (key[0] === "recommendations") return "recommendations";
  if (key[0] === "optional-sample-trip") return "sample";
  return null;
}

function QueryProvider({ children }: { children: ReactNode }) {
  const { notify, dismiss } = useToast();
  const [client] = useState(() => new QueryClient({
    queryCache: new QueryCache({
      onError(error, query) {
        const task = queryTask(query.queryKey);
        // Inactive searches may finish after the user has moved to another input.
        if (task && (task === "sample" ? query.getObserversCount() > 0 : query.isActive())) {
          const searchInput = query.queryKey[0] === "search" && document.activeElement instanceof HTMLInputElement
            ? document.activeElement : null;
          const fetchMeta = query.state.fetchMeta;
          notify(task, errorMessage(error, task), query.queryKey[0] === "search"
            ? () => {
              // Restore the search dropdown after moving focus to the toast.
              if (searchInput?.isConnected) searchInput.focus({ preventScroll: true });
              // Preserve "load more" intent so a failed page retries that page.
              void query.fetch(undefined, { meta: fetchMeta ?? undefined }).catch(() => {});
            }
            : undefined);
        }
      },
      onSuccess(_data, query) {
        const task = queryTask(query.queryKey);
        if (task && query.getObserversCount() > 0) dismiss(task);
      },
    }),
    mutationCache: new MutationCache({
      onError(error) {
        // Modal errors have an accessible inline alert and Retry inside the focus trap.
        if (!document.querySelector('[role="dialog"]')) notify("feedback", errorMessage(error, "feedback"));
      },
      onSuccess() { dismiss("feedback"); },
    }),
    defaultOptions: {
      queries: { staleTime: 30_000, retry: shouldRetryRequest, refetchOnWindowFocus: false },
    },
  }));
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

export default function Providers({ children }: { children: ReactNode }) {
  return <ToastProvider><QueryProvider>{children}</QueryProvider></ToastProvider>;
}
