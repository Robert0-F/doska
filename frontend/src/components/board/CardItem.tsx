import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import type { BoardField, Card, Label } from "../../types";
import { dueLabel, formatDay, formatMoney } from "../../format";

function filesLabel(count: number): string {
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 === 1 && mod100 !== 11) return `${count} файл`;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${count} файла`;
  return `${count} файлов`;
}

function faceValue(field: BoardField, card: Card): string | null {
  if (field.field_type === "file") {
    const count = (card.files ?? []).filter((item) => item.field_key === field.key).length;
    return count ? filesLabel(count) : null;
  }
  const value = card.field_values?.[field.key];
  if (field.field_type === "boolean") {
    if (value !== true && value !== false) return null;
    return value ? "Да" : "Нет";
  }
  if (field.field_type === "money") {
    const number = typeof value === "number" ? value : Number(value);
    if (!Number.isFinite(number)) return null;
    return formatMoney(number);
  }
  if (value === null || value === undefined || String(value).trim() === "") return null;
  return String(value);
}

export function CardFace({
  card,
  fields = [],
  labels,
  overlay = false,
  onOpen,
}: {
  card: Card;
  fields?: BoardField[];
  labels: Map<number, Label>;
  overlay?: boolean;
  onOpen?: () => void;
}) {
  const shown = fields.filter((field) => field.show_on_card);
  const cardLabels = card.label_ids.map((id) => labels.get(id)).filter((item): item is Label => Boolean(item));
  const items = card.checklists.reduce((sum, list) => sum + list.items.length, 0);
  const done = card.checklists.reduce((sum, list) => sum + list.items.filter((item) => item.done).length, 0);
  const due = card.due_date ? dueLabel(card.due_date) : null;

  return (
    <button type="button" className={overlay ? "card is-overlay" : "card"} onClick={onOpen}>
      {cardLabels.length ? (
        <div className="pills">
          {cardLabels.map((label) => (
            <span key={label.id} className="pill" style={{ background: label.color }}>
              {label.name}
            </span>
          ))}
        </div>
      ) : null}
      <div className="card-code">{card.code}</div>
      <div className="card-title">{card.title}</div>
      <div className="card-meta">
        {shown.map((field) => {
          const text = faceValue(field, card);
          if (!text) return null;
          return (
            <div key={field.key}>
              {field.field_type === "money" ? <b>{text}</b> : text}
            </div>
          );
        })}
      </div>
      {due || items || card.comments.length ? (
        <div className="card-foot">
          {due ? <span className={`due ${due.tone}`}>{due.text}</span> : null}
          {items ? <span className="mini">{done}/{items}</span> : null}
          {card.comments.length ? <span className="mini">{card.comments.length} комм.</span> : null}
        </div>
      ) : null}
      {card.created_at ? <div className="card-born">создан {formatDay(card.created_at)}</div> : null}
    </button>
  );
}

export function SortableCard(props: {
  card: Card;
  fields: BoardField[];
  labels: Map<number, Label>;
  disabled: boolean;
  onOpen: () => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: `card-${props.card.id}`,
    data: { type: "card", cardId: props.card.id },
    disabled: props.disabled,
  });
  return (
    <div
      ref={setNodeRef}
      style={{
        transform: CSS.Transform.toString(transform),
        transition,
        opacity: isDragging ? 0.35 : 1,
      }}
      {...attributes}
      {...listeners}
    >
      <CardFace {...props} />
    </div>
  );
}
