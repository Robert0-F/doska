export function formatDay(iso: string): string {
  return new Intl.DateTimeFormat("ru-RU", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(new Date(iso));
}

export function formatWhen(iso: string): string {
  return new Intl.DateTimeFormat("ru-RU", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

export function formatMoney(value: number): string {
  return new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency: "RUB",
    maximumFractionDigits: 0,
  }).format(value);
}

export function todayISO(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

export function dueLabel(due: string): { text: string; tone: "late" | "today" | "soon" } {
  const today = todayISO();
  if (due < today) return { text: "просрочено", tone: "late" };
  if (due === today) return { text: "сегодня", tone: "today" };
  const [year, month, day] = due.split("-");
  return { text: `${Number(day)}.${month}.${year.slice(2)}`, tone: "soon" };
}
