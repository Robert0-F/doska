import {
  DndContext,
  DragEndEvent,
  DragOverEvent,
  DragOverlay,
  DragStartEvent,
  KeyboardSensor,
  PointerSensor,
  closestCorners,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import { SortableContext, horizontalListSortingStrategy, sortableKeyboardCoordinates } from "@dnd-kit/sortable";
import { FormEvent, useEffect, useRef, useState } from "react";
import type { Board, Card, Column, MoveRequest } from "../../types";
import { arrowReasons } from "../../arrows";
import { useToast } from "../Toast";
import { CardFace } from "./CardItem";
import { ColumnView } from "./ColumnView";

function cloneColumns(columns: Column[]): Column[] {
  return columns.map((column) => ({ ...column, cards: column.cards.map((card) => ({ ...card })) }));
}

function findColumnId(lookup: string, columns: Column[]): number | null {
  if (lookup.startsWith("tail-")) return Number(lookup.slice(5));
  if (lookup.startsWith("column-")) return Number(lookup.slice(7));
  if (lookup.startsWith("card-")) {
    const cardId = Number(lookup.slice(5));
    return columns.find((column) => column.cards.some((card) => card.id === cardId))?.id ?? null;
  }
  return null;
}

function locate(columns: Column[], cardId: number): { columnId: number; index: number } | null {
  for (const column of columns) {
    const index = column.cards.findIndex((card) => card.id === cardId);
    if (index >= 0) return { columnId: column.id, index };
  }
  return null;
}

export function BoardView({
  board,
  mineOnly,
  query,
  labelId,
  meId,
  onMove,
  onReorderColumns,
  onOpen,
  onRenameColumn,
  onDeleteColumn,
  onCreateColumn,
  onCreateCard,
}: {
  board: Board;
  mineOnly: boolean;
  query: string;
  labelId: number | null;
  meId: number;
  onMove: (request: MoveRequest) => Promise<void>;
  onReorderColumns: (ids: number[]) => Promise<void>;
  onOpen: (cardId: number) => void;
  onRenameColumn: (columnId: number, name: string) => void;
  onDeleteColumn: (columnId: number) => void;
  onCreateColumn: (name: string) => void;
  onCreateCard: (columnId: number, title: string) => void;
}) {
  const [columns, setColumns] = useState(() => cloneColumns(board.columns));
  const layoutRef = useRef(columns);
  const dragging = useRef(false);
  const suppressClick = useRef(false);
  const originColumn = useRef<number | null>(null);
  const [activeCard, setActiveCard] = useState<Card | null>(null);
  const [hoverColumn, setHoverColumn] = useState<number | null>(null);
  const [pending, setPending] = useState<MoveRequest | null>(null);
  const toast = useToast();
  const [note, setNote] = useState("");
  const [columnDraft, setColumnDraft] = useState("");
  const [addingColumn, setAddingColumn] = useState(false);

  useEffect(() => {
    if (dragging.current || pending) return;
    const next = cloneColumns(board.columns);
    layoutRef.current = next;
    setColumns(next);
  }, [board, pending]);

  function commit(next: Column[]) {
    layoutRef.current = next;
    setColumns(next);
  }

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const labels = new Map(board.labels.map((label) => [label.id, label]));
  const isAdmin = board.is_admin;
  const needle = query.trim().toLowerCase();
  const filtering = mineOnly || needle.length > 0 || labelId != null;
  const dragEnabled = !filtering;

  function allows(from: number, to: number): boolean {
    if (from === to) return true;
    if (board.is_admin) return true;
    const rule = board.transitions.find((item) => item.from_column === from && item.to_column === to);
    return Boolean(rule && rule.allowed_user_ids.includes(meId));
  }

  function placeCard(activeKey: string, overKey: string) {
    const current = layoutRef.current;
    const fromId = findColumnId(activeKey, current);
    const toId = findColumnId(overKey, current);
    if (fromId == null || toId == null) return;
    const from = current.find((column) => column.id === fromId);
    const to = current.find((column) => column.id === toId);
    if (!from || !to) return;
    const fromIndex = from.cards.findIndex((card) => `card-${card.id}` === activeKey);
    if (fromIndex < 0) return;
    if (fromId === toId) {
      const overIndex = from.cards.findIndex((card) => `card-${card.id}` === overKey);
      if (overIndex < 0 || overIndex === fromIndex) return;
      const cards = from.cards.slice();
      const [moved] = cards.splice(fromIndex, 1);
      cards.splice(overIndex, 0, moved);
      commit(current.map((column) => (column.id === fromId ? { ...column, cards } : column)));
      return;
    }
    const moving = from.cards[fromIndex];
    const sourceCards = from.cards.filter((card) => card.id !== moving.id);
    const destCards = to.cards.slice();
    let newIndex = destCards.length;
    if (overKey.startsWith("card-")) {
      const overIndex = destCards.findIndex((card) => `card-${card.id}` === overKey);
      newIndex = overIndex >= 0 ? overIndex : destCards.length;
    }
    destCards.splice(newIndex, 0, moving);
    commit(
      current.map((column) => {
        if (column.id === fromId) return { ...column, cards: sourceCards };
        if (column.id === toId) return { ...column, cards: destCards };
        return column;
      }),
    );
  }

  function onDragStart(event: DragStartEvent) {
    dragging.current = true;
    const key = String(event.active.id);
    if (!key.startsWith("card-")) return;
    const cardId = Number(key.slice(5));
    const place = locate(layoutRef.current, cardId);
    originColumn.current = place?.columnId ?? null;
    for (const column of layoutRef.current) {
      const card = column.cards.find((item) => item.id === cardId);
      if (card) setActiveCard(card);
    }
  }

  function onDragOver(event: DragOverEvent) {
    const overId = event.over ? String(event.over.id) : null;
    const activeId = String(event.active.id);
    if (!activeId.startsWith("card-") || !overId) {
      setHoverColumn(null);
      return;
    }
    setHoverColumn(findColumnId(overId, layoutRef.current));
    placeCard(activeId, overId);
  }

  async function finishMove(request: MoveRequest) {
    try {
      await onMove(request);
    } catch {
      const next = cloneColumns(board.columns);
      layoutRef.current = next;
      setColumns(next);
    }
  }

  async function onDragEnd(event: DragEndEvent) {
    dragging.current = false;
    setActiveCard(null);
    setHoverColumn(null);
    suppressClick.current = true;
    window.setTimeout(() => {
      suppressClick.current = false;
    }, 150);
    const activeId = String(event.active.id);
    if (activeId.startsWith("column-")) {
      const overId = event.over ? String(event.over.id) : "";
      const fromId = Number(activeId.slice(7));
      const toId = findColumnId(overId, layoutRef.current);
      if (!toId || toId === fromId) return;
      const current = layoutRef.current;
      const oldIndex = current.findIndex((column) => column.id === fromId);
      const newIndex = current.findIndex((column) => column.id === toId);
      if (oldIndex < 0 || newIndex < 0) return;
      const next = current.slice();
      const [moved] = next.splice(oldIndex, 1);
      next.splice(newIndex, 0, moved);
      commit(next);
      try {
        await onReorderColumns(next.map((column) => column.id));
      } catch {
        const rollback = cloneColumns(board.columns);
        layoutRef.current = rollback;
        setColumns(rollback);
      }
      return;
    }
    if (!activeId.startsWith("card-")) return;
    const cardId = Number(activeId.slice(5));
    const place = locate(layoutRef.current, cardId);
    const origin = locate(board.columns, cardId);
    if (!place || !origin) return;
    if (place.columnId === origin.columnId && place.index === origin.index) return;
    const request: MoveRequest = { cardId, columnId: place.columnId, position: place.index };
    const rule = board.transitions.find(
      (item) => item.from_column === origin.columnId && item.to_column === place.columnId,
    );
    const sourceCard = board.columns.flatMap((column) => column.cards).find((card) => card.id === cardId);
    if (place.columnId !== origin.columnId && !board.is_admin && rule && sourceCard) {
      const reasons = arrowReasons(sourceCard, rule, board.fields, board.members);
      if (reasons.length) {
        const next = cloneColumns(board.columns);
        layoutRef.current = next;
        setColumns(next);
        toast(`Стрелка закрыта: ${reasons.join("; ")}`);
        onOpen(cardId);
        return;
      }
    }
    if (place.columnId !== origin.columnId && !board.is_admin && rule?.require_comment) {
      setPending(request);
      setNote("");
      return;
    }
    await finishMove(request);
  }

  function submitColumn(event: FormEvent) {
    event.preventDefault();
    const name = columnDraft.trim();
    if (!name) return;
    onCreateColumn(name);
    setColumnDraft("");
    setAddingColumn(false);
  }

  const origin = originColumn.current;
  const hoverForbidden =
    origin != null && hoverColumn != null && origin !== hoverColumn && !allows(origin, hoverColumn);

  return (
    <>
      <DndContext
        sensors={sensors}
        collisionDetection={closestCorners}
        accessibility={{
          announcements: {
            onDragStart: () => "Карточка взята",
            onDragOver: ({ over }) => (over ? "Карточка над новой позицией" : "Карточка вне колонки"),
            onDragEnd: ({ over }) => (over ? "Карточка перенесена" : "Перенос отменён"),
            onDragCancel: () => "Перенос отменён",
          },
          screenReaderInstructions: {
            draggable: "Чтобы взять карточку, нажмите пробел. Стрелками переносите. Пробел отпускает карточку, Escape отменяет перенос.",
          },
        }}
        onDragStart={onDragStart}
        onDragOver={onDragOver}
        onDragEnd={(event) => void onDragEnd(event)}
        onDragCancel={() => {
          dragging.current = false;
          setActiveCard(null);
          setHoverColumn(null);
          const next = cloneColumns(board.columns);
          layoutRef.current = next;
          setColumns(next);
        }}
      >
        <div className="board-canvas">
          <SortableContext items={columns.map((column) => `column-${column.id}`)} strategy={horizontalListSortingStrategy}>
            {columns.map((column) => {
              let cards = column.cards;
              if (mineOnly) cards = cards.filter((card) => card.assignee_ids.includes(meId));
              if (needle) {
                cards = cards.filter((card) => card.title.toLowerCase().includes(needle) || card.code.toLowerCase().includes(needle));
              }
              if (labelId != null) cards = cards.filter((card) => card.label_ids.includes(labelId));
              return (
                <ColumnView
                  key={column.id}
                  column={column}
                  cards={cards}
                  fields={board.fields}
                  labels={labels}
                  isAdmin={isAdmin}
                  isLast={board.columns.length <= 1}
                  dragEnabled={dragEnabled}
                  forbidden={hoverForbidden && hoverColumn === column.id}
                  onOpen={(cardId) => {
                    if (suppressClick.current) return;
                    onOpen(cardId);
                  }}
                  onRename={(name) => onRenameColumn(column.id, name)}
                  onDelete={() => onDeleteColumn(column.id)}
                  onCreate={(title) => onCreateCard(column.id, title)}
                />
              );
            })}
          </SortableContext>
          {isAdmin ? (
            <div className="add-column">
              {addingColumn ? (
                <form className="composer" onSubmit={submitColumn}>
                  <input
                    autoFocus
                    placeholder="Название колонки"
                    value={columnDraft}
                    onChange={(event) => setColumnDraft(event.target.value)}
                  />
                  <div className="composer-actions">
                    <button className="primary" type="submit">Добавить</button>
                    <button className="text-btn" type="button" onClick={() => setAddingColumn(false)}>Отмена</button>
                  </div>
                </form>
              ) : (
                <button className="add-card" type="button" onClick={() => setAddingColumn(true)}>
                  + Колонка
                </button>
              )}
            </div>
          ) : null}
        </div>
        <DragOverlay>
          {activeCard ? <CardFace card={activeCard} fields={board.fields} labels={labels} overlay /> : null}
        </DragOverlay>
      </DndContext>
      {pending ? (
        <div className="backdrop" onMouseDown={() => setPending(null)}>
          <form
            className="prompt"
            onMouseDown={(event) => event.stopPropagation()}
            onSubmit={(event) => {
              event.preventDefault();
              const text = note.trim();
              if (!text || !pending) return;
              const request = { ...pending, comment: text };
              void (async () => {
                try {
                  await onMove(request);
                } catch {
                  const next = cloneColumns(board.columns);
                  layoutRef.current = next;
                  setColumns(next);
                }
                setPending(null);
                setNote("");
              })();
            }}
          >
            <h3>Комментарий к переходу</h3>
            <p>Это правило требует пояснение: что произошло на стадии.</p>
            <textarea value={note} onChange={(event) => setNote(event.target.value)} autoFocus placeholder="Например: оплата и накладная получены" />
            <div className="prompt-actions">
              <button className="text-btn" type="button" onClick={() => setPending(null)}>Отмена</button>
              <button className="primary" type="submit" disabled={!note.trim()}>Перевести</button>
            </div>
          </form>
        </div>
      ) : null}
    </>
  );
}
