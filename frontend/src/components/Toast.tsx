import { createContext, useCallback, useContext, useRef, useState } from "react";

type Tone = "error" | "ok";
const ToastContext = createContext<(text: string, tone?: Tone) => void>(() => {});

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toast, setToast] = useState<{ text: string; tone: Tone } | null>(null);
  const timer = useRef<number | null>(null);
  const push = useCallback((text: string, tone: Tone = "error") => {
    setToast({ text, tone });
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setToast(null), 5600);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      {toast ? (
        <div className={`toast toast-${toast.tone}`} role="status">
          {toast.text}
        </div>
      ) : null}
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
