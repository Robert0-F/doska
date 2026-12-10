import { personName } from "./people";
import type { BoardField, Card, Column, Condition, Member, Transition } from "./types";

export function moneyText(value: number): string {
  const whole = Math.abs(value - Math.round(value)) < 1e-9;
  const raw = whole ? String(Math.round(value)) : value.toFixed(2);
  const negative = raw.startsWith("-");
  const body = negative ? raw.slice(1) : raw;
  const [head, tail] = body.split(".");
  const grouped = head.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  const text = tail ? `${grouped},${tail}` : grouped;
  return negative ? `-${text}` : text;
}

function filled(card: Card, field: BoardField | undefined, key: string): boolean {
  const value = card.field_values?.[key];
  const type = field?.field_type ?? "text";
  if (type === "boolean") return value === true;
  if (type === "file") return (card.files ?? []).some((item) => item.field_key === key);
  if (type === "money") {
    const number = typeof value === "number" ? value : Number(value);
    return value !== null && value !== undefined && value !== "" && Number.isFinite(number) && number > 0;
  }
  return value !== null && value !== undefined && String(value).trim() !== "";
}

function conditionReason(card: Card, condition: Condition, fields: Map<string, BoardField>): string[] {
  if (condition.type === "assignee_set") return card.assignee_ids.length ? [] : ["нужен исполнитель"];
  if (condition.type === "due_set") return card.due_date ? [] : ["нужен срок"];
  if (condition.type === "label_set") return card.label_ids.length ? [] : ["нужна метка"];
  if (condition.type === "checklist_done") {
    const items = (card.checklists ?? []).flatMap((list) => list.items);
    if (items.length === 0 || items.some((item) => !item.done)) return ["закройте все пункты чеклиста"];
    return [];
  }
  if (condition.type === "flag") {
    if (card.field_values?.[condition.field] === true) return [];
    const label = fields.get(condition.field)?.label ?? condition.field;
    return [`включите «${label}»`];
  }
  if (condition.type === "field_filled") {
    const field = fields.get(condition.field);
    if (filled(card, field, condition.field)) return [];
    return [`заполните «${field?.label ?? condition.field}»`];
  }
  const raw = card.field_values?.[condition.field];
  const amount = typeof raw === "number" ? raw : Number(raw);
  const ok = raw !== null && raw !== undefined && raw !== "" && Number.isFinite(amount);
  if (condition.type === "money_gt") {
    if (ok && amount > condition.value) return [];
    return [`нужна сумма больше ${moneyText(condition.value)}`];
  }
  if (ok && amount <= condition.value) return [];
  return [`нужна сумма не больше ${moneyText(condition.value)}`];
}

export function arrowReasons(card: Card, transition: Transition, fields: BoardField[], members: Member[] = []): string[] {
  const byKey = new Map(fields.map((field) => [field.key, field]));
  const reasons: string[] = [];
  const missing = (transition.required_fields ?? [])
    .filter((key) => !filled(card, byKey.get(key), key))
    .map((key) => byKey.get(key)?.label ?? key);
  if (missing.length) reasons.push(`заполните: ${missing.join(", ")}`);
  for (const condition of transition.conditions ?? []) {
    reasons.push(...conditionReason(card, condition, byKey));
  }
  const signed = new Set((card.approvals ?? []).map((item) => item.user_id).filter((id): id is number => id != null));
  const waiting = (transition.approval_user_ids ?? []).filter((id) => !signed.has(id));
  if (waiting.length) {
    const names = waiting.map((id) => members.find((member) => member.id === id)?.display_name ?? "человек");
    reasons.push(`не хватает подписи: ${names.join(", ")}`);
  }
  return reasons;
}

export function fieldLockReasons(
  field: BoardField,
  card: Card,
  columnId: number,
  userId: number,
  members: Member[],
  fields: BoardField[],
  columns: Column[],
): string[] {
  const reasons: string[] = [];
  const editors = field.editor_user_ids ?? [];
  if (editors.length && !editors.includes(userId)) {
    const names = editors.map((id) => {
      const person = members.find((member) => member.id === id);
      return person ? personName(person) : "сотрудник";
    });
    reasons.push(`включит ${names.join(", ")}`);
  }
  const stages = field.column_ids ?? [];
  if (stages.length && !stages.includes(columnId)) {
    const names = stages
      .map((id) => columns.find((column) => column.id === id)?.name)
      .filter((name): name is string => Boolean(name));
    reasons.push(names.length ? `открывается в колонке ${names.map((name) => `«${name}»`).join(", ")}` : "на этой стадии поле закрыто");
  }
  const byKey = new Map(fields.map((item) => [item.key, item]));
  for (const condition of field.unlock_conditions ?? []) {
    for (const reason of conditionReason(card, condition, byKey)) {
      reasons.push(reason.startsWith("включите ") ? `сначала ${reason}` : reason);
    }
  }
  return reasons;
}
