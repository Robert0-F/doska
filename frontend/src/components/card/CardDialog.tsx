import { FormEvent, useEffect, useState } from "react";
import type { Activity, Board, Card, Column, FieldValue, Role } from "../../types";
import { arrowReasons } from "../../arrows";
import { dueLabel, formatWhen } from "../../format";
import { roleLabel } from "../../roles";
import { Avatar } from "../Avatar";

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
    const role = typeof payload.role === "string" ? roleLabel(payload.role as Role) : "";
    return role ? `подпись: ${role}` : "подпись";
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
}) {
  const [title, setTitle] = useState(card.title);
  const [description, setDescription] = useState(card.description);
  const [values, setValues] = useState<Record<string, FieldValue>>(card.field_values);
  const [due, setDue] = useState(card.due_date ?? "");
  const [comment, setComment] = useState("");
  const [itemDrafts, setItemDrafts] = useState<Record<number, string>>({});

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
      const names = item.allowed_roles.map((role) => roleLabel(role)).join(", ");
      const reasons = arrowReasons(liveCard, item, board.fields);
      const back = target ? target.position < column.position : false;
      return { item, target, names, reasons, back };
    });
  const canSign = outgoing.some((entry) => entry.item.approval_roles.includes(board.my_role));
  const alreadySigned = (card.approvals ?? []).some((mark) => mark.role === board.my_role);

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
          <div className="kicker">{card.code} · {column.name}</div>
          <input
            id="card-title"
            className="title-input"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            onBlur={() => {
              if (title.trim() && title.trim() !== card.title) onPatch({ title: title.trim() });
            }}
          />
          <div className="section">
            <h3>Описание</h3>
            <textarea
              value={description}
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
              if (field.field_type === "boolean") {
                return (
                  <label key={field.key} className="check-row">
                    <input
                      type="checkbox"
                      checked={value === true}
                      onChange={(event) => saveValues({ ...values, [field.key]: event.target.checked })}
                    />
                    {field.label}
                  </label>
                );
              }
              return (
                <label key={field.key} className="field-row">
                  <span>{field.label}</span>
                  <input
                    type={field.field_type === "money" ? "number" : "text"}
                    min={field.field_type === "money" ? 0 : undefined}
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
                </label>
              );
            })}
          </div>
          {card.checklists.map((checklist) => (
            <div className="section" key={checklist.id}>
              <h3>{checklist.title}</h3>
              {checklist.items.map((item) => (
                <div key={item.id} className={item.done ? "check-item is-done" : "check-item"}>
                  <input type="checkbox" checked={item.done} onChange={(event) => onToggleItem(item.id, event.target.checked)} />
                  <span style={{ flex: 1 }}>{item.text}</span>
                  <button className="icon-btn" type="button" aria-label="Удалить пункт" onClick={() => onDeleteItem(item.id)}>×</button>
                </div>
              ))}
              <form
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
              </form>
            </div>
          ))}
          <button className="text-btn" type="button" onClick={onAddChecklist}>+ Чеклист</button>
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
            <form className="composer" onSubmit={sendComment}>
              <textarea
                placeholder="Отметить, что пришло, чего не хватает, какое решение"
                value={comment}
                onChange={(event) => setComment(event.target.value)}
              />
              <button className="primary" type="submit">Отправить</button>
            </form>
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
          <div className="side-block">
            <h3>Исполнители</h3>
            <div className="people">
              {board.members.map((member) => {
                const on = card.assignee_ids.includes(member.id);
                return (
                  <button
                    key={member.id}
                    type="button"
                    className={on ? "person is-on" : "person"}
                    onClick={() => {
                      const assignee_ids = on
                        ? card.assignee_ids.filter((id) => id !== member.id)
                        : [...card.assignee_ids, member.id];
                      onPatch({ assignee_ids });
                    }}
                  >
                    <Avatar name={member.display_name} role={member.role} size={24} />
                    <span>{member.display_name}</span>
                  </button>
                );
              })}
            </div>
          </div>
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
              value={due}
              onChange={(event) => {
                setDue(event.target.value);
                onPatch({ due_date: event.target.value || null });
              }}
            />
            {dueInfo ? <span className={`due ${dueInfo.tone}`}>{dueInfo.text}</span> : null}
          </label>
          <div className="side-block">
            <h3>Куда можно перевести</h3>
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
                {item.approval_roles.length > 0 ? (
                  <span className="rule-signs">
                    {item.approval_roles.map((role) => {
                      const signed = (card.approvals ?? []).some((mark) => mark.role === role);
                      return `${roleLabel(role)} — ${signed ? "есть" : "ждём"}`;
                    }).join("; ")}
                  </span>
                ) : null}
                {reasons.map((reason) => <span className="rule-reason" key={reason}>{reason}</span>)}
              </div>
            ))}
            {board.my_role === "admin" ? <div className="empty">Администратор может провести карточку в любую колонку.</div> : null}
          </div>
        </aside>
      </div>
    </div>
  );
}
