import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import type { Card, Label, Member } from "../../types";
import { dueLabel, formatMoney } from "../../format";
import { Avatar } from "../Avatar";

export function CardFace({
  card,
  members,
  labels,
  overlay = false,
  onOpen,
}: {
  card: Card;
  members: Map<number, Member>;
  labels: Map<number, Label>;
  overlay?: boolean;
  onOpen?: () => void;
}) {
  const customer = card.field_values.customer;
  const amount = card.field_values.amount;
  const cardLabels = card.label_ids.map((id) => labels.get(id)).filter((item): item is Label => Boolean(item));
  const people = card.assignee_ids.map((id) => members.get(id)).filter((item): item is Member => Boolean(item));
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
        {typeof customer === "string" && customer ? <div>{customer}</div> : null}
        {typeof amount === "number" ? (
          <div>
            <b>{formatMoney(amount)}</b>
          </div>
        ) : null}
      </div>
      <div className="card-foot">
        {due ? <span className={`due ${due.tone}`}>{due.text}</span> : null}
        {items ? <span className="mini">{done}/{items}</span> : null}
        {card.comments.length ? <span className="mini">{card.comments.length} комм.</span> : null}
        <span className="spacer" />
        <span className="avatar-row">
          {people.slice(0, 3).map((person) => (
            <Avatar key={person.id} name={person.display_name} role={person.role} size={24} />
          ))}
        </span>
      </div>
    </button>
  );
}

export function SortableCard(props: {
  card: Card;
  members: Map<number, Member>;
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
