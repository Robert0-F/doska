import { useDroppable } from "@dnd-kit/core";
import { SortableContext, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { FormEvent, useState } from "react";
import type { BoardField, Card, Column, Label } from "../../types";
import { ConfirmDialog } from "../ConfirmDialog";
import { SortableCard } from "./CardItem";

export function ColumnView({
  column,
  cards,
  fields,
  labels,
  isAdmin,
  isLast,
  dragEnabled,
  forbidden,
  onOpen,
  onRename,
  onDelete,
  onCreate,
}: {
  column: Column;
  cards: Card[];
  fields: BoardField[];
  labels: Map<number, Label>;
  isAdmin: boolean;
  isLast: boolean;
  dragEnabled: boolean;
  forbidden: boolean;
  onOpen: (cardId: number) => void;
  onRename: (name: string) => void;
  onDelete: () => void;
  onCreate: (title: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [draft, setDraft] = useState(column.name);
  const [composer, setComposer] = useState(false);
  const [title, setTitle] = useState("");
  const sortable = useSortable({
    id: `column-${column.id}`,
    data: { type: "column", columnId: column.id },
    disabled: !isAdmin || !dragEnabled,
  });
  const tail = useDroppable({ id: `tail-${column.id}`, data: { type: "tail", columnId: column.id } });

  function saveName() {
    const next = draft.trim();
    setEditing(false);
    if (next && next !== column.name) onRename(next);
    else setDraft(column.name);
  }

  function submitCard(event: FormEvent) {
    event.preventDefault();
    const next = title.trim();
    if (!next) return;
    onCreate(next);
    setTitle("");
    setComposer(false);
  }

  return (
    <section
      ref={sortable.setNodeRef}
      className={`column${forbidden ? " is-forbidden" : ""}`}
      style={{ transform: CSS.Transform.toString(sortable.transform), transition: sortable.transition }}
    >
      <div className="column-accent" style={{ background: column.color }} />
      <header className="column-head">
        {isAdmin && dragEnabled ? (
          <button className="grip" type="button" aria-label="Перетащить колонку" {...sortable.attributes} {...sortable.listeners}>
            ⋮⋮
          </button>
        ) : null}
        {editing ? (
          <input
            className="column-rename"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onBlur={saveName}
            onKeyDown={(event) => {
              if (event.key === "Enter") saveName();
              if (event.key === "Escape") {
                setDraft(column.name);
                setEditing(false);
              }
            }}
            autoFocus
          />
        ) : (
          <button
            className="column-name"
            type="button"
            onClick={() => {
              if (!isAdmin) return;
              setDraft(column.name);
              setEditing(true);
            }}
          >
            {column.name}
          </button>
        )}
        <span className="column-count">{cards.length}</span>
        {isAdmin && cards.length === 0 && !isLast ? (
          <button className="icon-btn" type="button" aria-label="Удалить колонку" onClick={() => setConfirmDelete(true)}>
            ×
          </button>
        ) : null}
      </header>
      <div className="card-list" ref={tail.setNodeRef}>
        <SortableContext items={cards.map((card) => `card-${card.id}`)} strategy={verticalListSortingStrategy}>
          {cards.map((card) => (
            <SortableCard
              key={card.id}
              card={card}
              fields={fields}
              labels={labels}
              disabled={!dragEnabled}
              onOpen={() => onOpen(card.id)}
            />
          ))}
        </SortableContext>
        {cards.length === 0 ? <div className="empty">Пусто</div> : null}
      </div>
      {composer ? (
        <form className="composer" onSubmit={submitCard}>
          <textarea
            autoFocus
            placeholder="Название заказа"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                submitCard(event);
              }
            }}
          />
          <div className="composer-actions">
            <button className="primary" type="submit">Добавить</button>
            <button className="text-btn" type="button" onClick={() => setComposer(false)}>Отмена</button>
          </div>
        </form>
      ) : (
        <button className="add-card" type="button" onClick={() => setComposer(true)}>
          + Добавить карточку
        </button>
      )}
      {confirmDelete ? (
        <ConfirmDialog
          title="Убрать колонку"
          body={`Убрать колонку «${column.name}»? Стрелки в неё и из неё пропадут. Поля, которые открывались только на этой стадии, больше не будут к ней привязаны.`}
          confirmLabel="Убрать"
          onCancel={() => setConfirmDelete(false)}
          onConfirm={() => {
            setConfirmDelete(false);
            onDelete();
          }}
        />
      ) : null}
    </section>
  );
}
