import { useQuery } from "@tanstack/react-query";
import { createContext, useContext } from "react";
import { Navigate } from "react-router-dom";
import { api } from "./api";
import { getToken } from "./auth";
import type { Me } from "./types";

const MeContext = createContext<Me | null>(null);

export function useMe(): Me {
  const me = useContext(MeContext);
  if (!me) throw new Error("Нет профиля");
  return me;
}

export function RequireAuth({ children }: { children: React.ReactNode }) {
  const token = getToken();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/api/me/"),
    enabled: Boolean(token),
  });
  if (!token) return <Navigate to="/login" replace />;
  if (me.isLoading) return <div className="boot">Открываем доску…</div>;
  if (me.isError || !me.data) return <Navigate to="/login" replace />;
  return <MeContext.Provider value={me.data}>{children}</MeContext.Provider>;
}
