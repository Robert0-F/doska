import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api } from "./api";
import { useToast } from "./components/Toast";
import type { Board } from "./types";

export function useBoard(boardId: number) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const query = useQuery({
    queryKey: ["board", boardId],
    queryFn: () => api<Board>(`/api/boards/${boardId}/`),
    enabled: Number.isFinite(boardId) && boardId > 0,
  });

  async function save(path: string, method: string, body?: unknown) {
    try {
      const next = await api<Board>(path, {
        method,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      queryClient.setQueryData(["board", boardId], next);
      return next;
    } catch (error) {
      const message = error instanceof ApiError ? error.message : "Не удалось сохранить";
      toast(message);
      throw error;
    }
  }

  return { ...query, save, toast };
}
