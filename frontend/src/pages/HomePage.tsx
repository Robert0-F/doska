import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api } from "../api";
import { AppHeader } from "../components/AppHeader";
import { useMe } from "../session";
import type { BoardCard } from "../types";

export function HomePage() {
  const me = useMe();
  const queryClient = useQueryClient();
  const boards = useQuery({
    queryKey: ["boards"],
    queryFn: () => api<BoardCard[]>("/api/boards/"),
  });
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const isAdmin = me.is_admin;

  async function onCreate(event: FormEvent) {
    event.preventDefault();
    const name = title.trim();
    if (!name) return;
    setPending(true);
    setError("");
    try {
      await api("/api/boards/", { method: "POST", body: JSON.stringify({ title: name }) });
      setTitle("");
      await queryClient.invalidateQueries({ queryKey: ["boards"] });
      await queryClient.invalidateQueries({ queryKey: ["me"] });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Не удалось создать доску");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="home-page">
      <AppHeader title="Доски" subtitle={me.organization ?? "Завод"} me={me} />
      <div className="home-wrap">
        {boards.isLoading ? <p>Открываем доски…</p> : null}
        {boards.isError ? <p>Не удалось загрузить доски</p> : null}
        <div className="home-grid">
          {(boards.data ?? []).map((board) => (
            <Link key={board.id} className="board-tile" to={`/board/${board.id}`}>
              <span className="strip" style={{ background: board.background }} />
              <strong>{board.title}</strong>
              <span>{board.organization}</span>
              <small>
                {board.column_count} кол. · {board.member_count} чел.
              </small>
            </Link>
          ))}
          {boards.data && boards.data.length === 0 ? <p>Пока нет ни одной доски.</p> : null}
        </div>
        {isAdmin ? (
          <form className="home-create" onSubmit={(event) => void onCreate(event)}>
            <h2>Новая доска</h2>
            <p className="sub">Три колонки: Новые, В работе, Готово. Поля и стрелки настроите сами.</p>
            <input value={title} placeholder="Название" onChange={(event) => setTitle(event.target.value)} />
            {error ? <p className="form-error">{error}</p> : null}
            <button className="primary" type="submit" disabled={pending || !title.trim()}>Создать</button>
          </form>
        ) : null}
      </div>
    </div>
  );
}
