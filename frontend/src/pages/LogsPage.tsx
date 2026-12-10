import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { AppHeader } from "../components/AppHeader";
import { useMe } from "../session";

interface LogEntry {
  time: string;
  level: "info" | "warning" | "error" | "critical";
  message: string;
  actor: string;
  request_id: string;
  traceback: string;
}

interface Journal {
  date: string;
  dates: string[];
  entries: LogEntry[];
}

const LEVELS: { id: string; label: string }[] = [
  { id: "", label: "Все" },
  { id: "info", label: "Обычные" },
  { id: "warning", label: "Предупреждения" },
  { id: "error", label: "Ошибки" },
];

function clock(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("ru-RU", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function LogsPage() {
  const me = useMe();
  const [day, setDay] = useState("");
  const [level, setLevel] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const journal = useQuery({
    queryKey: ["logs", day],
    queryFn: () => api<Journal>(`/api/logs/${day ? `?date=${day}` : ""}`),
    enabled: me.is_admin,
  });

  return (
    <div className="rules-page">
      <div className="board-page" style={{ minHeight: "auto" }}>
        <AppHeader
          title="Журнал"
          subtitle={me.organization ?? ""}
          me={me}
          actions={<Link className="ghost" to="/boards">К доскам</Link>}
        />
      </div>
      <div className="rules-wrap">
        {!me.is_admin ? <section className="panel"><p>Журнал открывает администратор организации.</p></section> : null}
        {me.is_admin && journal.isError ? <section className="panel"><p>Не удалось открыть журнал.</p></section> : null}
        {me.is_admin && journal.data ? (
          <section className="panel">
            <div className="log-filters">
              <select
                aria-label="День"
                value={journal.data.date}
                onChange={(event) => setDay(event.target.value)}
              >
                {journal.data.dates.map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
              {LEVELS.map((item) => (
                <button
                  key={item.id || "all"}
                  type="button"
                  className={level === item.id ? "choice is-on" : "choice"}
                  onClick={() => setLevel(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </div>
            {journal.data.entries.filter((entry) => !level || entry.level === level || (level === "error" && entry.level === "critical")).length === 0 ? (
              <p className="sub">За этот день записей нет.</p>
            ) : journal.data.entries
              .filter((entry) => !level || entry.level === level || (level === "error" && entry.level === "critical"))
              .map((entry, index) => {
                const key = `${entry.time}-${index}`;
                return (
                  <article key={key} className={`log-row log-${entry.level}`}>
                    <time>{clock(entry.time)}</time>
                    <strong>{entry.level === "info" ? "обычное" : entry.level === "warning" ? "предупреждение" : "ошибка"}</strong>
                    <div>
                      <p>{entry.actor ? `${entry.actor}. ` : ""}{entry.message}</p>
                      {entry.request_id ? <p className="sub">запрос {entry.request_id}</p> : null}
                      {entry.traceback ? (
                        <button type="button" className="text-btn" onClick={() => setOpen(open === key ? null : key)}>
                          {open === key ? "Скрыть стек" : "Показать стек"}
                        </button>
                      ) : null}
                      {open === key ? <pre className="log-trace">{entry.traceback}</pre> : null}
                    </div>
                  </article>
                );
              })}
          </section>
        ) : null}
      </div>
    </div>
  );
}
