import { Link, useParams } from "react-router-dom";
import { useState } from "react";
import { ApiError } from "../api";
import { AppHeader } from "../components/AppHeader";
import { BoardView } from "../components/board/BoardView";
import { CardDialog } from "../components/card/CardDialog";
import { useMe } from "../session";
import type { Board, MoveRequest } from "../types";
import { useBoard } from "../useBoard";

export function BoardPage() {
  const params = useParams();
  const boardId = Number(params.boardId);
  const me = useMe();
  const { data, isLoading, isError, error, refetch, save } = useBoard(boardId);
  const [mine, setMine] = useState(false);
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
  }

  return (
    <div className="board-page" style={{ background: board.background }}>
      <AppHeader
        title={board.title}
        subtitle={board.organization}
        me={{ ...me, role: board.my_role }}
        boardId={board.id}
        actions={
          <>
            <button className={mine ? "ghost is-on" : "ghost"} type="button" onClick={() => setMine((value) => !value)}>
              Мои задачи
            </button>
            <Link className="ghost" to={`/board/${board.id}/workflow`}>Правила</Link>
          </>
        }
      />
      {mine ? <div className="board-note">Показаны только ваши задачи. Перетаскивание выключено, чтобы не сбить порядок.</div> : null}
      <BoardView
        board={board}
        mineOnly={mine}
        meId={me.id}
        onMove={onMove}
        onReorderColumns={(ids) => save(`/api/boards/${board.id}/columns/reorder/`, "POST", { ids }).then(() => undefined)}
        onOpen={setOpenCardId}
        onRenameColumn={(columnId, name) => void save(`/api/columns/${columnId}/`, "PATCH", { name })}
        onDeleteColumn={(columnId) => void save(`/api/columns/${columnId}/`, "DELETE")}
        onCreateColumn={(name) => void save(`/api/boards/${board.id}/columns/`, "POST", { name })}
        onCreateCard={(columnId, title) => void save(`/api/boards/${board.id}/cards/`, "POST", { column_id: columnId, title })}
      />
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
        />
      ) : null}
    </div>
  );
}
