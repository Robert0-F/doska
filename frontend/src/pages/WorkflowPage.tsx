import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AppHeader } from "../components/AppHeader";
import { ROLES, roleLabel } from "../roles";
import { useMe } from "../session";
import type { Condition, FieldType, Role } from "../types";
import { useBoard } from "../useBoard";

interface DraftField {
  key: string;
  label: string;
  field_type: FieldType;
}

interface DraftTransition {
  uid: string;
  from_column: number;
  to_column: number;
  allowed_roles: Role[];
  require_comment: boolean;
  required_fields: string[];
  conditions: Condition[];
  approval_roles: Role[];
}

function freshKey() {
  return `f_${Math.random().toString(36).slice(2, 8)}`;
}

function withMoney(conditions: Condition[], field: string, kind: string, value: number): Condition[] {
  const rest = conditions.filter(
    (condition) => !((condition.type === "money_gt" || condition.type === "money_lte") && condition.field === field),
  );
  if (kind !== "money_gt" && kind !== "money_lte") return rest;
  return [...rest, { type: kind, field, value }];
}

export function WorkflowPage() {
  const params = useParams();
  const boardId = Number(params.boardId);
  const me = useMe();
  const { data: board, isLoading, isError, save } = useBoard(boardId);
  const [fields, setFields] = useState<DraftField[]>([]);
  const [transitions, setTransitions] = useState<DraftTransition[]>([]);
  const [dirty, setDirty] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!board || dirty) return;
    setFields(board.fields.map((field) => ({ key: field.key, label: field.label, field_type: field.field_type })));
    setTransitions(
      board.transitions.map((item) => ({
        uid: `${item.from_column}-${item.to_column}`,
        from_column: item.from_column,
        to_column: item.to_column,
        allowed_roles: item.allowed_roles,
        require_comment: item.require_comment,
        required_fields: item.required_fields,
        conditions: item.conditions ?? [],
        approval_roles: item.approval_roles ?? [],
      })),
    );
  }, [board, dirty]);

  if (isError) return <div className="boot">Не удалось открыть правила</div>;
  if (isLoading || !board) return <div className="boot">Открываем правила…</div>;

  const isAdmin = board.my_role === "admin";

  function update(next: DraftTransition[]) {
    setTransitions(next);
    setDirty(true);
  }

  function toggleRole(uid: string, role: Role) {
    update(
      transitions.map((item) => {
        if (item.uid !== uid) return item;
        const has = item.allowed_roles.includes(role);
        const allowed_roles = has ? item.allowed_roles.filter((entry) => entry !== role) : [...item.allowed_roles, role];
        return { ...item, allowed_roles };
      }),
    );
  }

  function addTransition(from: number, to: number) {
    if (!isAdmin || from === to) return;
    if (transitions.some((item) => item.from_column === from && item.to_column === to)) {
      document.getElementById(`tr-${from}-${to}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    update([
      ...transitions,
      {
        uid: `${from}-${to}`,
        from_column: from,
        to_column: to,
        allowed_roles: ["warehouse"],
        require_comment: false,
        required_fields: [],
        conditions: [],
        approval_roles: [],
      },
    ]);
  }

  async function onSave() {
    if (!board) return;
    if (transitions.some((item) => item.from_column === item.to_column)) {
      setMessage("Переход не может вести в ту же колонку");
      return;
    }
    if (transitions.some((item) => item.allowed_roles.length === 0)) {
      setMessage("У каждого перехода должна быть хотя бы одна роль");
      return;
    }
    setMessage("");
    try {
      await save(`/api/boards/${board.id}/workflow/`, "PUT", {
        fields: fields.map((field, position) => ({ ...field, position })),
        transitions: transitions.map(({ from_column, to_column, allowed_roles, require_comment, required_fields, conditions, approval_roles }) => ({
          from_column,
          to_column,
          allowed_roles,
          require_comment,
          required_fields,
          conditions,
          approval_roles,
        })),
      });
      setDirty(false);
      setMessage("Правила сохранены");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Не удалось сохранить");
    }
  }

  return (
    <div className="rules-page">
      <div className="board-page" style={{ minHeight: "auto", background: "#0b3f56" }}>
        <AppHeader
          title="Правила доски"
          subtitle={board.title}
          me={{ ...me, role: board.my_role }}
          boardId={board.id}
          actions={<Link className="ghost" to={`/board/${board.id}`}>К доске</Link>}
        />
      </div>
      <div className="rules-wrap">
        {!isAdmin ? (
          <div className="banner">
            Правила меняет администратор. Сейчас вы вошли как {roleLabel(board.my_role)} — доска применит их при переносе карточки.
          </div>
        ) : (
          <div className="banner">Администратор проводит карточку в любую колонку и без отдельного правила.</div>
        )}
        <section className="panel">
          <h2>Матрица переходов</h2>
          <p className="sub">Строка — откуда, столбец — куда. В ячейке короткие роли, которым можно так перевести заказ.</p>
          <div className="matrix-wrap">
            <table className="matrix">
              <thead>
                <tr>
                  <th />
                  {board.columns.map((column) => (
                    <th key={column.id} title={column.name}>{column.name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {board.columns.map((from) => (
                  <tr key={from.id}>
                    <th title={from.name}>{from.name}</th>
                    {board.columns.map((to) => {
                      const rule = transitions.find((item) => item.from_column === from.id && item.to_column === to.id);
                      const roles = rule ? rule.allowed_roles.map((role) => ROLES.find((item) => item.id === role)?.short).filter(Boolean).join(" ") : "";
                      const marked = rule && (rule.conditions.length > 0 || rule.approval_roles.length > 0);
                      const text = marked ? `${roles} усл` : roles;
                      return (
                        <td key={to.id}>
                          {from.id === to.id ? "·" : (
                            <button
                              type="button"
                              className={rule ? "has" : ""}
                              disabled={!isAdmin && !rule}
                              title={marked ? "На стрелке есть условие или подписи" : undefined}
                              onClick={() => addTransition(from.id, to.id)}
                            >
                              {text || (isAdmin ? "+" : "")}
                            </button>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className="panel">
          <h2>Поля карточки</h2>
          <p className="sub">Схема заказа. Обязательность поля задаётся на переходе, а не на самом поле.</p>
          {fields.map((field) => (
            <div className="field-line" key={field.key}>
              <input
                value={field.label}
                disabled={!isAdmin}
                onChange={(event) => {
                  setFields(fields.map((item) => (item.key === field.key ? { ...item, label: event.target.value } : item)));
                  setDirty(true);
                }}
              />
              <select
                value={field.field_type}
                disabled={!isAdmin}
                onChange={(event) => {
                  const field_type = event.target.value as FieldType;
                  setFields(fields.map((item) => (item.key === field.key ? { ...item, field_type } : item)));
                  setDirty(true);
                }}
              >
                <option value="text">Текст</option>
                <option value="money">Сумма</option>
                <option value="boolean">Да/нет</option>
              </select>
              {isAdmin ? (
                <button
                  className="text-btn"
                  type="button"
                  onClick={() => {
                    setFields(fields.filter((item) => item.key !== field.key));
                    setTransitions(transitions.map((item) => ({
                      ...item,
                      required_fields: item.required_fields.filter((key) => key !== field.key),
                      conditions: item.conditions.filter((condition) => !("field" in condition) || condition.field !== field.key),
                    })));
                    setDirty(true);
                  }}
                >
                  Удалить
                </button>
              ) : <span />}
            </div>
          ))}
          {isAdmin ? (
            <button
              className="text-btn"
              type="button"
              onClick={() => {
                setFields([...fields, { key: freshKey(), label: "Новое поле", field_type: "text" }]);
                setDirty(true);
              }}
            >
              + Поле
            </button>
          ) : null}
        </section>
        <section className="panel">
          <h2>Переходы</h2>
          <p className="sub">Кто имеет право тянуть стрелку, порог суммы, закрытый чеклист и какие роли должны нажать «Согласовать». Условия на одной стрелке выполняются вместе.</p>
          {transitions.map((item) => {
            const from = board.columns.find((column) => column.id === item.from_column);
            const to = board.columns.find((column) => column.id === item.to_column);
            return (
              <article className="transition-line" id={`tr-${item.uid}`} key={item.uid}>
                <div>
                  <strong>{from?.name ?? "Колонка"} → {to?.name ?? "Колонка"}</strong>
                  <div className="choice-row">
                    {ROLES.map((role) => (
                      <button
                        key={role.id}
                        type="button"
                        className={item.allowed_roles.includes(role.id) ? "choice is-on" : "choice"}
                        disabled={!isAdmin}
                        onClick={() => toggleRole(item.uid, role.id)}
                      >
                        {role.label}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="check-row">
                    <input
                      type="checkbox"
                      checked={item.require_comment}
                      disabled={!isAdmin}
                      onChange={(event) => update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, require_comment: event.target.checked } : entry))}
                    />
                    Нужен комментарий
                  </label>
                  <div className="choice-row">
                    {fields.map((field) => {
                      const on = item.required_fields.includes(field.key);
                      return (
                        <button
                          key={field.key}
                          type="button"
                          className={on ? "choice is-on" : "choice"}
                          disabled={!isAdmin}
                          onClick={() => {
                            const required_fields = on
                              ? item.required_fields.filter((key) => key !== field.key)
                              : [...item.required_fields, field.key];
                            update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, required_fields } : entry));
                          }}
                        >
                          {field.label}
                        </button>
                      );
                    })}
                  </div>
                  <label className="check-row">
                    <input
                      type="checkbox"
                      checked={item.conditions.some((condition) => condition.type === "checklist_done")}
                      disabled={!isAdmin}
                      onChange={(event) => {
                        const rest = item.conditions.filter((condition) => condition.type !== "checklist_done");
                        const conditions = event.target.checked ? [...rest, { type: "checklist_done" as const }] : rest;
                        update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, conditions } : entry));
                      }}
                    />
                    Чеклист закрыт целиком
                  </label>
                  {fields.filter((field) => field.field_type === "money").map((field) => {
                    const current = item.conditions.find(
                      (condition): condition is { type: "money_gt" | "money_lte"; field: string; value: number } =>
                        (condition.type === "money_gt" || condition.type === "money_lte") && condition.field === field.key,
                    );
                    return (
                      <div className="threshold-row" key={field.key}>
                        <span>{field.label}</span>
                        <select
                          value={current?.type ?? ""}
                          disabled={!isAdmin}
                          onChange={(event) => {
                            const conditions = withMoney(item.conditions, field.key, event.target.value, current?.value ?? 500000);
                            update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, conditions } : entry));
                          }}
                        >
                          <option value="">без порога</option>
                          <option value="money_gt">больше</option>
                          <option value="money_lte">не больше</option>
                        </select>
                        {current ? (
                          <input
                            type="number"
                            min={0}
                            disabled={!isAdmin}
                            value={current.value}
                            onChange={(event) => {
                              const value = Number(event.target.value);
                              const conditions = item.conditions.map((condition) => (
                                (condition.type === "money_gt" || condition.type === "money_lte") && condition.field === field.key
                                  ? { ...condition, value: Number.isFinite(value) ? value : 0 }
                                  : condition
                              ));
                              update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, conditions } : entry));
                            }}
                          />
                        ) : null}
                      </div>
                    );
                  })}
                  <div className="choice-row">
                    <span className="sub">Подписи</span>
                    {ROLES.map((role) => (
                      <button
                        key={role.id}
                        type="button"
                        className={item.approval_roles.includes(role.id) ? "choice is-on" : "choice"}
                        disabled={!isAdmin}
                        onClick={() => {
                          const has = item.approval_roles.includes(role.id);
                          const approval_roles = has
                            ? item.approval_roles.filter((entry) => entry !== role.id)
                            : [...item.approval_roles, role.id];
                          update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, approval_roles } : entry));
                        }}
                      >
                        {role.label}
                      </button>
                    ))}
                  </div>
                  {isAdmin ? (
                    <button className="text-btn" type="button" onClick={() => update(transitions.filter((entry) => entry.uid !== item.uid))}>
                      Удалить переход
                    </button>
                  ) : null}
                </div>
              </article>
            );
          })}
        </section>
        {isAdmin ? (
          <div className="save-bar">
            <span>{message || (dirty ? "Есть несохранённые правила" : "Правила совпадают с доской")}</span>
            <button className="primary" type="button" disabled={!dirty} onClick={() => void onSave()}>Сохранить правила</button>
          </div>
        ) : message ? <div className="banner">{message}</div> : null}
      </div>
    </div>
  );
}
