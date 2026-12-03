"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { AlertCircle, X } from "lucide-react";

type Notice = { id: string; message: string };
type Notify = (id: string, message: string) => void;
const ToastContext = createContext<{ notify: Notify; dismiss: (id: string) => void }>({ notify: () => {}, dismiss: () => {} });
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [notices, setNotices] = useState<Notice[]>([]);
  const dismiss = useCallback((id: string) => setNotices(current => current.filter(item => item.id !== id)), []);
  const notify = useCallback<Notify>((id, message) => {
    // One notice per operation, even across query retries or rapid map movements.
    setNotices(current => current.some(item => item.id === id && item.message === message)
      ? current : [...current.filter(item => item.id !== id), { id, message }].slice(-3));
  }, []);
  useEffect(() => {
    const offline = () => notify("connection", "You’re offline. Your trip is still here. Searches will resume when you reconnect.");
    const online = () => setNotices(current => current.filter(item => item.id !== "connection"));
    window.addEventListener("offline", offline);
    window.addEventListener("online", online);
    if (!navigator.onLine) offline();
    return () => {
      window.removeEventListener("offline", offline);
      window.removeEventListener("online", online);
    };
  }, [notify]);
  return <ToastContext.Provider value={{ notify, dismiss }}>
    {children}
    <section aria-label="Notifications" aria-live="polite" aria-relevant="additions text"
      className="[body:has([role=dialog])_&]:hidden pointer-events-none fixed inset-x-3 top-[70px] z-[100] mx-auto grid max-w-sm gap-2 pb-[env(safe-area-inset-bottom)] sm:top-auto sm:right-5 sm:bottom-5 sm:left-auto">
      {notices.map(notice => <div key={notice.id} data-toast
        className="pointer-events-auto flex items-start gap-3 rounded-xl border border-(--edge) bg-(--surface) p-4 text-sm text-(--ink) shadow-xl">
        <AlertCircle aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-(--blue)" />
        <p className="min-w-0 flex-1">{notice.message}</p>
        <button type="button" aria-label="Dismiss notification" className="-m-2 grid size-10 shrink-0 place-items-center rounded-lg hover:bg-(--tint) focus-visible:outline-2 focus-visible:outline-(--blue)"
          onClick={() => dismiss(notice.id)}>
          <X aria-hidden="true" className="size-4" />
        </button>
      </div>)}
    </section>
  </ToastContext.Provider>;
}
