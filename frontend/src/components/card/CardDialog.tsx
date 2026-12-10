import { FormEvent, useEffect, useState } from "react";
import type { Activity, Board, Card, CardFile, Column, FieldValue } from "../../types";
import { arrowReasons, fieldLockReasons } from "../../arrows";
import { dueLabel, formatDay, formatWhen } from "../../format";
import { useMe } from "../../session";
import { PeopleList } from "../PeopleList";
import { ConfirmDialog } from "../ConfirmDialog";
import { FilePreview } from "./FilePreview";

function activityLine(activity: Activity): string {
  const payload = activity.payload;
  if (activity.kind === "moved") {
    return `перенос из «${String(payload.from_column_name ?? "")}» в «${String(payload.to_column_name ?? "")}»`;
  }
  if (activity.kind === "created") return "карточка создана";
  if (activity.kind === "field_changed") {
    const labels = Array.isArray(payload.labels) ? payload.labels.join(", ") : "";
    return labels ? `изменены поля: ${labels}` : "изменены поля";
  }
  if (activity.kind === "assigned") return "изменены исполнители";
  if (activity.kind === "approved") {
    const name = typeof payload.name === "string" ? payload.name : "";
    return name ? `подпись: ${name}` : "подпись";
  }
  if (activity.kind === "archived") {
    const column = typeof payload.column_name === "string" ? payload.column_name : "";
    return column ? `отправлен в архив из «${column}»` : "отправлен в архив";
  }
  if (activity.kind === "updated") {
    const parts = Array.isArray(payload.parts) ? payload.parts.join(", ") : "";
    return parts ? `обновлено: ${parts}` : "карточка обновлена";
  }
  return "изменение";
}

export function CardDialog({
  board,
  card,
  column,
  onClose,
  onPatch,
  onComment,
  onAddChecklist,
  onAddItem,
  onToggleItem,
  onDeleteItem,
  onApprove,
  onUploadFile,
  onDeleteFile,
  onArchive,
}: {
  board: Board;
  card: Card;
  column: Column;
  onClose: () => void;
  onPatch: (body: Record<string, unknown>) => void;
  onComment: (body: string) => void;
  onAddChecklist: () => void;
  onAddItem: (checklistId: number, text: string) => void;
  onToggleItem: (itemId: number, done: boolean) => void;
  onDeleteItem: (itemId: number) => void;
  onApprove: () => void;
  onUploadFile: (fieldKey: string, file: File) => Promise<void>;
  onDeleteFile: (fileId: number) => Promise<void>;
  onArchive?: () => void;
}) {
  const [title, setTitle] = useState(card.title);
  const [description, setDescription] = useState(card.description);
  const [values, setValues] = useState<Record<string, FieldValue>>(card.field_values);
  const [due, setDue] = useState(card.due_date ?? "");
  const [comment, setComment] = useState("");
  const [itemDrafts, setItemDrafts] = useState<Record<number, string>>({});
  const [preview, setPreview] = useState<CardFile | null>(null);
  const [dropFile, setDropFile] = useState<CardFile | null>(null);
  const [dropItem, setDropItem] = useState<{ id: number; text: string } | null>(null);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const me = useMe();
  const archived = Boolean(card.archived_at);

  useEffect(() => {
    setTitle(card.title);
    setDescription(card.description);
    setValues(card.field_values);
    setDue(card.due_date ?? "");
  }, [card.id]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const liveCard = { ...card, field_values: values };
  const outgoing = board.transitions
    .filter((item) => item.from_column === column.id)
    .map((item) => {
      const target = board.columns.find((candidate) => candidate.id === item.to_column);
      const names = item.allowed_user_ids
        .map((id) => board.members.find((member) => member.id === id)?.display_name ?? "")
        .filter(Boolean)
        .join(", ");
      const reasons = arrowReasons(liveCard, item, board.fields, board.members);
      const back = target ? target.position < column.position : false;
      return { item, target, names, reasons, back };
    });
  const canSign = outgoing.some((entry) => entry.item.approval_user_ids.includes(me.id));
  const alreadySigned = (card.approvals ?? []).some((mark) => mark.user_id === me.id);

  function saveValues(next: Record<string, FieldValue>) {
    setValues(next);
    onPatch({ field_values: next });
  }

  function sendComment(event: FormEvent) {
    event.preventDefault();
    const text = comment.trim();
    if (!text) return;
    onComment(text);
    setComment("");
  }

  const dueInfo = due ? dueLabel(due) : null;

  return (
    <div className="backdrop" onMouseDown={onClose}>
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="card-title" onMouseDown={(event) => event.stopPropagation()}>
        <button className="close-btn" type="button" onClick={onClose} aria-label="Закрыть">×</button>
        <div className="dialog-main">
          <div className="kicker">
            {card.code} · {archived ? `архив, был в «${card.archived_column_name || column.name}»` : column.name}
          </div>
          {card.created_at ? <p className="sub">создан {formatDay(card.created_at)}{archived && card.archived_at ? ` · выполнен ${formatDay(card.archived_at)}` : ""}</p> : null}
          {archived ? <p className="sub">Заказ в архиве. С доски он убран, история на месте.</p> : null}
          <input
            id="card-title"
            className="title-input"
            value={title}
            disabled={archived}
            onChange={(event) => setTitle(event.target.value)}
            onBlur={() => {
              if (title.trim() && title.trim() !== card.title) onPatch({ title: title.trim() });
            }}
          />
          <div className="section">
            <h3>Описание</h3>
            <textarea
              value={description}
              disabled={archived}
              placeholder="Что нужно сделать по заказу"
              onChange={(event) => setDescription(event.target.value)}
              onBlur={() => {
                if (description !== card.description) onPatch({ description });
              }}
            />
          </div>
          <div className="section">
            <h3>Поля заказа</h3>
            {board.fields.map((field) => {
              const value = values[field.key];
              const locked = fieldLockReasons(field, liveCard, column.id, me.id, board.members, board.fields, board.columns);
              if (field.field_type === "file") {
                const attached = (card.files ?? []).filter((item) => item.field_key === field.key);
                return (
                  <div key={field.key} className="field-row">
                    <span>{field.label}</span>
                    {attached.map((item) => (
                      <div className="file-line" key={item.id}>
                        <button type="button" className="text-btn" onClick={() => setPreview(item)}>{item.name}</button>
                        {archived ? null : <button type="button" className="text-btn" disabled={locked.length > 0} onClick={() => setDropFile(item)}>Убрать</button>}
                      </div>
                    ))}
                    {archived ? null : <input
                      type="file"
                      disabled={locked.length > 0}
                      accept=".doc,.docx,.xls,.xlsx,.pdf,.png,.jpg,.jpeg"
                      onChange={(event) => {
                        const picked = event.target.files?.[0];
                        event.target.value = "";
                        if (picked) void onUploadFile(field.key, picked);
                      }}
                    />}
                    {locked.map((reason) => <span className="field-lock" key={reason}>{reason}</span>)}
                  </div>
                );
              }
              if (field.field_type === "boolean") {
                return (
                  <label key={field.key} className={locked.length ? "check-row is-locked" : "check-row"}>
                    <input
                      type="checkbox"
                      checked={value === true}
                      disabled={archived || locked.length > 0}
                      onChange={(event) => saveValues({ ...values, [field.key]: event.target.checked })}
                    />
                    {field.label}
                    {locked.map((reason) => <span className="field-lock" key={reason}>{reason}</span>)}
                  </label>
                );
              }
              return (
                <label key={field.key} className="field-row">
                  <span>{field.label}</span>
                  <input
                    type={field.field_type === "money" ? "number" : "text"}
                    min={field.field_type === "money" ? 0 : undefined}
                    disabled={archived || locked.length > 0}
                    value={value === null || value === undefined ? "" : String(value)}
                    onChange={(event) => {
                      const raw = event.target.value;
                      const next = field.field_type === "money" ? (raw === "" ? null : Number(raw)) : raw;
                      setValues({ ...values, [field.key]: next });
                    }}
                    onBlur={(event) => {
                      const raw = event.target.value;
                      const next = {
                        ...values,
                        [field.key]: field.field_type === "money" ? (raw === "" ? null : Number(raw)) : raw,
                      };
                      setValues(next);
                      onPatch({ field_values: next });
                    }}
                  />
                  {locked.map((reason) => <span className="field-lock" key={reason}>{reason}</span>)}
                </label>
              );
            })}
          </div>
          {card.checklists.map((checklist) => (
            <div className="section" key={checklist.id}>
              <h3>{checklist.title}</h3>
              {checklist.items.map((item) => (
                <div key={item.id} className={item.done ? "check-item is-done" : "check-item"}>
                  <input type="checkbox" checked={item.done} disabled={archived} onChange={(event) => onToggleItem(item.id, event.target.checked)} />
                  <span style={{ flex: 1 }}>{item.text}</span>
                  {archived ? null : <button className="icon-btn" type="button" aria-label="Удалить пункт" onClick={() => setDropItem({ id: item.id, text: item.text })}>×</button>}
                </div>
              ))}
              {archived ? null : <form
                className="composer"
                onSubmit={(event) => {
                  event.preventDefault();
                  const text = (itemDrafts[checklist.id] || "").trim();
                  if (!text) return;
                  onAddItem(checklist.id, text);
                  setItemDrafts({ ...itemDrafts, [checklist.id]: "" });
                }}
              >
                <input
                  placeholder="Новый пункт"
                  value={itemDrafts[checklist.id] || ""}
                  onChange={(event) => setItemDrafts({ ...itemDrafts, [checklist.id]: event.target.value })}
                />
              </form>}
            </div>
          ))}
          {archived ? null : <button className="text-btn" type="button" onClick={onAddChecklist}>+ Чеклист</button>}
          <div className="section">
            <h3>Комментарии</h3>
            {card.comments.map((item) => (
              <article key={item.id} className="comment">
                <header>
                  <strong>{item.author?.display_name ?? "Кто-то"}</strong>
                  <span>{formatWhen(item.created_at)}</span>
                </header>
                <p>{item.body}</p>
              </article>
            ))}
            {archived ? null : <form className="composer" onSubmit={sendComment}>
              <textarea
                placeholder="Отметить, что пришло, чего не хватает, какое решение"
                value={comment}
                onChange={(event) => setComment(event.target.value)}
              />
              <button className="primary" type="submit">Отправить</button>
            </form>}
          </div>
          <div className="section">
            <h3>Лента</h3>
            {card.activities.filter((item) => item.kind !== "commented").map((item) => (
              <div key={item.id} className="feed-item">
                <span>{item.actor?.display_name ?? "Система"} · {activityLine(item)}</span>
                <span>{formatWhen(item.created_at)}</span>
              </div>
            ))}
          </div>
        </div>
        <aside className="dialog-side">
          {archived && card.assignee_ids.length === 0 ? null : (
          <div className="side-block">
            <h3>Исполнители</h3>
            <PeopleList
              members={board.members}
              selected={card.assignee_ids}
              readOnly={archived}
              hideEmpty
              placeholder="Имя, фамилия или должность"
              onChange={(assignee_ids) => onPatch({ assignee_ids })}
            />
          </div>
          )}
          <div className="side-block">
            <h3>Метки</h3>
            <div className="people">
              {board.labels.map((label) => {
                const on = card.label_ids.includes(label.id);
                return (
                  <button
                    key={label.id}
                    type="button"
                    className={on ? "label-toggle is-on" : "label-toggle"}
                    onClick={() => {
                      const label_ids = on
                        ? card.label_ids.filter((id) => id !== label.id)
                        : [...card.label_ids, label.id];
                      onPatch({ label_ids });
                    }}
                  >
                    <span className="pill" style={{ background: label.color }}>{label.name}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <label className="field-row">
            <span>Срок</span>
            <input
              type="date"
              disabled={archived}
              value={due}
              onChange={(event) => {
                setDue(event.target.value);
                onPatch({ due_date: event.target.value || null });
              }}
            />
            {dueInfo ? <span className={`due ${dueInfo.tone}`}>{dueInfo.text}</span> : null}
          </label>
          <div className="side-block">
            <h3>{archived ? "Архив" : "Куда можно перевести"}</h3>
            {onArchive ? (
              <button className="primary" type="button" onClick={() => setConfirmArchive(true)}>В архив</button>
            ) : null}
            {archived ? <div className="empty">Заказ выполнен и с доски убран. Открыть его можно в архиве.</div> : null}
            {archived ? null : <>
            {canSign ? (
              <button className="primary sign-btn" type="button" disabled={alreadySigned} onClick={onApprove}>
                {alreadySigned ? "Вы согласовали" : "Согласовать"}
              </button>
            ) : null}
            {outgoing.length === 0 ? <div className="empty">Из этой колонки переходы не настроены.</div> : null}
            {outgoing.map(({ item, target, names, reasons, back }) => (
              <div key={item.id} className={reasons.length ? "rule is-closed" : "rule is-open"}>
                <b>{reasons.length ? "Закрыта" : "Открыта"}{back ? ", вернуть" : ""}: {target?.name ?? "колонка"}</b>
                <span>
                  {names}
                  {item.require_comment ? " · при переносе нужен комментарий" : ""}
                </span>
                {item.approval_user_ids.length > 0 ? (
                  <span className="rule-signs">
                    {item.approval_user_ids.map((id) => {
                      const person = board.members.find((member) => member.id === id);
                      const signed = (card.approvals ?? []).some((mark) => mark.user_id === id);
                      return `${person?.display_name ?? "человек"} — ${signed ? "есть" : "ждём"}`;
                    }).join("; ")}
                  </span>
                ) : null}
                {reasons.map((reason) => <span className="rule-reason" key={reason}>{reason}</span>)}
              </div>
            ))}
            {board.is_admin ? <div className="empty">Администратор организации может провести карточку в любую колонку.</div> : null}
            </>}
          </div>
        </aside>
      </div>
      {preview ? <FilePreview file={preview} onClose={() => setPreview(null)} /> : null}
      {dropFile ? (
        <ConfirmDialog
          title="Убрать файл"
          body={`Убрать файл «${dropFile.name}»? Его нельзя будет вернуть.`}
          confirmLabel="Убрать"
          onCancel={() => setDropFile(null)}
          onConfirm={() => {
            const id = dropFile.id;
            setDropFile(null);
            void onDeleteFile(id);
          }}
        />
      ) : null}
      {confirmArchive ? (
        <ConfirmDialog
          title="В архив"
          body="Заказ пропадёт с доски и попадёт в архив выполненных. История, файлы и подписи останутся."
          confirmLabel="В архив"
          onCancel={() => setConfirmArchive(false)}
          onConfirm={() => {
            setConfirmArchive(false);
            onArchive?.();
          }}
        />
      ) : null}
      {dropItem ? (
        <ConfirmDialog
          title="Убрать пункт"
          body={`Убрать пункт «${dropItem.text}»?`}
          confirmLabel="Убрать"
          onCancel={() => setDropItem(null)}
          onConfirm={() => {
            onDeleteItem(dropItem.id);
            setDropItem(null);
          }}
        />
      ) : null}
    </div>
  );
}
