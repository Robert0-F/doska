import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { useState } from "react";
import { ApiError, api } from "../api";
import { AppHeader } from "../components/AppHeader";
import { BoardView } from "../components/board/BoardView";
import { CardDialog } from "../components/card/CardDialog";
import { useMe } from "../session";
import { formatDay } from "../format";
import { personCaption } from "../people";
import type { Board, Member, MoveRequest } from "../types";
import { useBoard } from "../useBoard";

export function BoardPage() {
  const params = useParams();
  const boardId = Number(params.boardId);
  const me = useMe();
  const queryClient = useQueryClient();
  const { data, isLoading, isError, error, refetch, save } = useBoard(boardId);
  const [mine, setMine] = useState(false);
  const [archive, setArchive] = useState(false);
  const [archiveNewestFirst, setArchiveNewestFirst] = useState(true);
  const [query, setQuery] = useState("");
  const [labelId, setLabelId] = useState<number | null>(null);
  const [openCardId, setOpenCardId] = useState<number | null>(null);

  async function onMove(request: MoveRequest) {
    try {
      await save(`/api/cards/${request.cardId}/move/`, "POST", {
        column_id: request.columnId,
        position: request.position,
        comment: request.comment ?? "",
      });
    } catch (caught) {
      if (caught instanceof ApiError && (caught.code === "fields_required" || caught.code === "arrow_closed")) {
        setOpenCardId(request.cardId);
      }
      throw caught;
    }
  }

  if (!Number.isFinite(boardId)) return <div className="boot">Доска не найдена</div>;
  if (isError) {
    return (
      <div className="boot">
        <div>
          <p>{error instanceof Error ? error.message : "Не удалось открыть доску"}</p>
          <button className="primary" type="button" onClick={() => void refetch()}>Повторить</button>
        </div>
      </div>
    );
  }
  if (isLoading || !data) return <div className="boot">Открываем доску…</div>;

  const board = data as Board;
  let openCard = null as Board["columns"][number]["cards"][number] | null;
  let openColumn = null as Board["columns"][number] | null;
  if (openCardId) {
    for (const column of board.columns) {
      const card = column.cards.find((item) => item.id === openCardId);
      if (card) {
        openCard = card;
        openColumn = column;
      }
    }
    if (!openCard) {
      const stored = (board.archive ?? []).find((item) => item.id === openCardId);
      if (stored) {
        openCard = stored;
        openColumn = {
          id: 0,
          name: stored.archived_column_name || "Архив",
          position: 0,
          color: "#6b778c",
          cards: [],
        };
      }
    }
  }
  const lastColumn = board.columns[board.columns.length - 1];
  const canSendToArchive = Boolean(
    openCard
    && openColumn
    && !openCard.archived_at
    && board.archive_enabled
    && board.can_archive
    && lastColumn
    && openColumn.id === lastColumn.id,
  );

  return (
    <div className="board-page" style={{ background: board.background }}>
      <AppHeader
        title={board.title}
        subtitle={board.organization}
        me={me}
        boardId={board.id}
        actions={
          <>
            <Link className="ghost" to="/boards">Доски</Link>
            <button className={mine ? "ghost is-on" : "ghost"} type="button" onClick={() => { setMine((value) => !value); setArchive(false); }}>
              {mine ? "Мои задачи" : "Все задачи"}
            </button>
            {board.can_view_archive ? (
              <button className={archive ? "ghost is-on" : "ghost"} type="button" onClick={() => setArchive((value) => !value)}>
                Архив
              </button>
            ) : null}
            <Link className="ghost" to={`/board/${board.id}/people`}>Люди</Link>
            <Link className="ghost" to={`/board/${board.id}/workflow`}>Правила</Link>
          </>
        }
      />
      <div className="board-tools">
        <input
          value={query}
          placeholder="Номер или название"
          onChange={(event) => setQuery(event.target.value)}
        />
        <button className={labelId == null ? "ghost is-on" : "ghost"} type="button" onClick={() => setLabelId(null)}>Все метки</button>
        {board.labels.map((label) => (
          <button
            key={label.id}
            className={labelId === label.id ? "ghost is-on" : "ghost"}
            type="button"
            onClick={() => setLabelId(label.id)}
          >
            {label.name}
          </button>
        ))}
      </div>
      {archive ? (
        <div className="board-note">Выполненные заказы. С колонок они убраны, история на месте.</div>
      ) : mine || query.trim() || labelId != null ? (
        <div className="board-note">Показана часть карточек. Перетаскивание выключено, чтобы не сбить порядок.</div>
      ) : null}
      {archive ? (
        <div className="archive-list">
          <div className="archive-sort">
            <button className={archiveNewestFirst ? "choice is-on" : "choice"} type="button" onClick={() => setArchiveNewestFirst(true)}>Сначала недавние</button>
            <button className={!archiveNewestFirst ? "choice is-on" : "choice"} type="button" onClick={() => setArchiveNewestFirst(false)}>Сначала давние</button>
          </div>
          {(board.archive ?? []).length === 0 ? <p className="archive-empty">В архиве пока пусто.</p> : [...(board.archive ?? [])]
            .sort((left, right) => {
              const byDone = (left.archived_at ?? "").localeCompare(right.archived_at ?? "");
              return archiveNewestFirst ? -byDone : byDone;
            })
            .map((card) => (
            <button key={card.id} className="archive-row" type="button" onClick={() => setOpenCardId(card.id)}>
              <strong>{card.code ? `${card.code} · ` : ""}{card.title}</strong>
              <span>{card.archived_at ? `выполнен ${formatDay(card.archived_at)}` : "выполнен"}</span>
              {card.created_at ? <span>создан {formatDay(card.created_at)}</span> : null}
              {card.assignee_ids.length ? (
                <span>
                  {card.assignee_ids
                    .map((id) => board.members.find((member) => member.id === id))
                    .filter((member): member is Member => Boolean(member))
                    .map((member) => personCaption(member))
                    .join(", ")}
                </span>
              ) : null}
              <span>{card.archived_column_name ? `был в «${card.archived_column_name}»` : ""}</span>
            </button>
          ))}
        </div>
      ) : (
      <BoardView
        board={board}
        mineOnly={mine}
        query={query}
        labelId={labelId}
        meId={me.id}
        onMove={onMove}
        onReorderColumns={(ids) => save(`/api/boards/${board.id}/columns/reorder/`, "POST", { ids }).then(() => undefined)}
        onOpen={setOpenCardId}
        onRenameColumn={(columnId, name) => void save(`/api/columns/${columnId}/`, "PATCH", { name })}
        onDeleteColumn={(columnId) => void save(`/api/columns/${columnId}/`, "DELETE")}
        onCreateColumn={(name) => void save(`/api/boards/${board.id}/columns/`, "POST", { name })}
        onCreateCard={(columnId, title) => void save(`/api/boards/${board.id}/cards/`, "POST", { column_id: columnId, title })}
      />
      )}
      {openCard && openColumn ? (
        <CardDialog
          board={board}
          card={openCard}
          column={openColumn}
          onClose={() => setOpenCardId(null)}
          onPatch={(body) => void save(`/api/cards/${openCard.id}/`, "PATCH", body)}
          onComment={(body) => void save(`/api/cards/${openCard.id}/comments/`, "POST", { body })}
          onAddChecklist={() => void save(`/api/cards/${openCard.id}/checklists/`, "POST", { title: "Состав заказа" })}
          onAddItem={(checklistId, text) => void save(`/api/checklists/${checklistId}/items/`, "POST", { text })}
          onToggleItem={(itemId, done) => void save(`/api/checklist-items/${itemId}/`, "PATCH", { done })}
          onDeleteItem={(itemId) => void save(`/api/checklist-items/${itemId}/`, "DELETE")}
          onApprove={() => void save(`/api/cards/${openCard.id}/approve/`, "POST", {})}
          onUploadFile={async (fieldKey, file) => {
            const body = new FormData();
            body.append("field_key", fieldKey);
            body.append("file", file);
            const next = await api<Board>(`/api/cards/${openCard.id}/files/`, { method: "POST", body });
            queryClient.setQueryData(["board", board.id], next);
          }}
          onDeleteFile={async (fileId) => {
            const next = await api<Board>(`/api/files/${fileId}/`, { method: "DELETE" });
            queryClient.setQueryData(["board", board.id], next);
          }}
          onArchive={canSendToArchive ? () => {
            void save(`/api/cards/${openCard.id}/archive/`, "POST", {}).then((next) => {
              if (next.can_view_archive) setArchive(true);
            });
          } : undefined}
        />
      ) : null}
    </div>
  );
}
