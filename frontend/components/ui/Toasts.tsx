"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { AlertCircle } from "lucide-react";
import { ToastRootProvider, ToastViewport, Toast, ToastClose, ToastDescription, ToastAction } from "./Toast";

type Notice = { id: string; message: string; retry?: () => void };
type Notify = (id: string, message: string, retry?: () => void) => void;
const ToastContext = createContext<{ notify: Notify; dismiss: (id: string) => void }>({ notify: () => {}, dismiss: () => {} });
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [notices, setNotices] = useState<Notice[]>([]);
  const dismiss = useCallback((id: string) => setNotices(current => current.filter(item => item.id !== id)), []);
  const notify = useCallback<Notify>((id, message, retry) => {
    // One notice per operation, even across query retries or rapid map movements.
    setNotices(current => current.some(item => item.id === id && item.message === message)
      ? current : [...current.filter(item => item.id !== id), { id, message, retry }].slice(-3));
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
    <ToastRootProvider duration={8000} swipeDirection="right">
      {notices.map(notice => <Toast key={notice.id} data-toast variant="destructive"
        onOpenChange={open => { if (!open) dismiss(notice.id); }}>
        <AlertCircle aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
        <div className="min-w-0 flex-1 space-y-2">
          <ToastDescription>{notice.message}</ToastDescription>
          {notice.retry && <ToastAction altText="Retry search" onClick={notice.retry}>Retry</ToastAction>}
        </div>
        <ToastClose />
      </Toast>)}
      <ToastViewport label="Notifications" />
    </ToastRootProvider>
  </ToastContext.Provider>;
}
