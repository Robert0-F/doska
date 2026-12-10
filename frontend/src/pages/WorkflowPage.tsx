import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AppHeader } from "../components/AppHeader";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { PeopleList } from "../components/PeopleList";
import { personName } from "../people";
import { useMe } from "../session";
import type { Condition, FieldType } from "../types";
import { useBoard } from "../useBoard";

interface DraftField {
  key: string;
  label: string;
  field_type: FieldType;
  editor_user_ids: number[];
  column_ids: number[];
  unlock_conditions: Condition[];
  show_on_card: boolean;
}

function blankField(key: string): DraftField {
  return {
    key,
    label: "Новое поле",
    field_type: "text",
    editor_user_ids: [],
    column_ids: [],
    unlock_conditions: [],
    show_on_card: false,
  };
}

interface DraftTransition {
  uid: string;
  from_column: number;
  to_column: number;
  allowed_user_ids: number[];
  require_comment: boolean;
  required_fields: string[];
  conditions: Condition[];
  approval_user_ids: number[];
}

function shortName(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return `${parts[0][0] ?? ""}${parts[1][0] ?? ""}`.toUpperCase();
  return name.slice(0, 3);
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
  const [tab, setTab] = useState<"fields" | "card" | "transitions">("fields");
  const [confirmField, setConfirmField] = useState<string | null>(null);
  const [confirmTransition, setConfirmTransition] = useState<string | null>(null);
  const [matrixKey, setMatrixKey] = useState<string | null>(null);
  const [archiveEnabled, setArchiveEnabled] = useState(false);
  const [archiveUserIds, setArchiveUserIds] = useState<number[]>([]);
  const [archiveViewerIds, setArchiveViewerIds] = useState<number[]>([]);

  useEffect(() => {
    if (!board || dirty) return;
    const columnIds = new Set(board.columns.map((column) => column.id));
    const memberIds = new Set(board.members.map((member) => member.id));
    const keepPeople = (ids: number[]) => ids.filter((id) => memberIds.has(id));
    setFields(board.fields.map((field) => ({
      key: field.key,
      label: field.label,
      field_type: field.field_type,
      editor_user_ids: keepPeople(field.editor_user_ids ?? []),
      column_ids: (field.column_ids ?? []).filter((id) => columnIds.has(id)),
      unlock_conditions: field.unlock_conditions ?? [],
      show_on_card: Boolean(field.show_on_card),
    })));
    setTransitions(
      board.transitions
        .filter((item) => columnIds.has(item.from_column) && columnIds.has(item.to_column))
        .map((item) => ({
          uid: `${item.from_column}-${item.to_column}`,
          from_column: item.from_column,
          to_column: item.to_column,
          allowed_user_ids: keepPeople(item.allowed_user_ids ?? []),
          require_comment: item.require_comment,
          required_fields: item.required_fields,
          conditions: item.conditions ?? [],
          approval_user_ids: keepPeople(item.approval_user_ids ?? []),
        })),
    );
    setArchiveEnabled(Boolean(board.archive_enabled));
    setArchiveUserIds(keepPeople(board.archive_user_ids ?? []));
    setArchiveViewerIds(keepPeople(board.archive_viewer_ids ?? []));
  }, [board, dirty]);

  if (isError) return <div className="boot">Не удалось открыть правила</div>;
  if (isLoading || !board) return <div className="boot">Открываем правила…</div>;

  const isAdmin = board.is_admin;
  const matrixFromId = matrixKey ? Number(matrixKey.split("-")[0]) : null;
  const matrixToId = matrixKey ? Number(matrixKey.split("-")[1]) : null;
  const matrixFrom = board.columns.find((column) => column.id === matrixFromId) ?? null;
  const matrixTo = board.columns.find((column) => column.id === matrixToId) ?? null;
  const matrixRule = transitions.find((item) => item.from_column === matrixFromId && item.to_column === matrixToId);

  function update(next: DraftTransition[]) {
    setTransitions(next);
    setDirty(true);
  }

  function setMovers(from: number, to: number, ids: number[]) {
    if (!isAdmin || from === to) return;
    const existing = transitions.find((item) => item.from_column === from && item.to_column === to);
    if (!existing) {
      if (!ids.length) return;
      update([
        ...transitions,
        {
          uid: `${from}-${to}`,
          from_column: from,
          to_column: to,
          allowed_user_ids: ids,
          require_comment: false,
          required_fields: [],
          conditions: [],
          approval_user_ids: [],
        },
      ]);
      return;
    }
    update(transitions.map((item) => (
      item.from_column === from && item.to_column === to ? { ...item, allowed_user_ids: ids } : item
    )));
  }

  async function onSave() {
    if (!board) return;
    if (transitions.some((item) => item.from_column === item.to_column)) {
      setMessage("Переход не может вести в ту же колонку");
      return;
    }
    if (transitions.some((item) => item.allowed_user_ids.length === 0)) {
      setMessage("У каждого перехода должен быть хотя бы один человек");
      return;
    }
    setMessage("");
    try {
      await save(`/api/boards/${board.id}/workflow/`, "PUT", {
        fields: fields.map((field, position) => ({ ...field, position })),
        transitions: transitions.map(({ from_column, to_column, allowed_user_ids, require_comment, required_fields, conditions, approval_user_ids }) => ({
          from_column,
          to_column,
          allowed_user_ids,
          require_comment,
          required_fields,
          conditions,
          approval_user_ids,
        })),
        archive: {
          enabled: archiveEnabled,
          user_ids: archiveUserIds,
          viewer_ids: archiveViewerIds,
        },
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
          me={me}
          boardId={board.id}
          actions={<Link className="ghost" to={`/board/${board.id}`}>К доске</Link>}
        />
      </div>
      <div className="rules-wrap">
        <div className="rules-tabs">
          <button type="button" className={tab === "fields" ? "choice is-on" : "choice"} onClick={() => setTab("fields")}>Поля</button>
          <button type="button" className={tab === "card" ? "choice is-on" : "choice"} onClick={() => setTab("card")}>Карточка</button>
          <button type="button" className={tab === "transitions" ? "choice is-on" : "choice"} onClick={() => setTab("transitions")}>Переходы</button>
        </div>
        {!isAdmin ? (
          <div className="banner">
            Правила меняет администратор организации. Доска применит их при переносе карточки.
          </div>
        ) : (
          <div className="banner">Администратор проводит карточку в любую колонку и без отдельного правила.</div>
        )}
        {tab === "transitions" ? <section className="panel">
          <h2>Матрица переходов</h2>
          <p className="sub">Строка — откуда, столбец — куда. Нажмите ячейку: откройте список или начните вводить имя, фамилию или должность.</p>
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
                      const roles = rule
                        ? rule.allowed_user_ids.map((id) => {
                          const person = board.members.find((member) => member.id === id);
                          return person ? shortName(personName(person)) : "";
                        }).filter(Boolean).join(" ")
                        : "";
                      const marked = rule && (rule.conditions.length > 0 || rule.approval_user_ids.length > 0);
                      const text = marked ? `${roles} усл` : roles;
                      return (
                        <td key={to.id}>
                          {from.id === to.id ? "·" : (
                            <button
                              type="button"
                              className={rule ? (matrixKey === `${from.id}-${to.id}` ? "has is-open" : "has") : (matrixKey === `${from.id}-${to.id}` ? "is-open" : "")}
                              title={marked ? "На стрелке есть условие или подписи" : "Открыть список людей"}
                              onClick={() => setMatrixKey(matrixKey === `${from.id}-${to.id}` ? null : `${from.id}-${to.id}`)}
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
          {matrixFrom && matrixTo ? (
            <div className="matrix-people">
              <strong>{matrixFrom.name} → {matrixTo.name}</strong>
              <p className="sub">Кто переводит. Откройте список или начните вводить имя, фамилию или должность.</p>
              <PeopleList
                members={board.members}
                selected={matrixRule?.allowed_user_ids ?? []}
                disabled={!isAdmin}
                placeholder="Имя, фамилия или должность"
                onChange={(ids) => setMovers(matrixFrom.id, matrixTo.id, ids)}
              />
            </div>
          ) : null}
          {board.columns.length > 0 ? (
            <div className="archive-rule">
              <strong>Последняя стадия «{board.columns[board.columns.length - 1].name}»</strong>
              <p className="sub">Галочка относится к стадии, которая сейчас последняя. Если добавить колонку правее или переставить стадии, архив переедет на новую последнюю. Уже сданные заказы остаются в архиве.</p>
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={archiveEnabled}
                  disabled={!isAdmin}
                  onChange={(event) => {
                    setArchiveEnabled(event.target.checked);
                    setDirty(true);
                  }}
                />
                С этой стадии заказ можно отправить в архив
              </label>
              <p className="sub">Кто отправляет. Администратор может всегда. Пустой список — только он.</p>
              <PeopleList
                members={board.members}
                selected={archiveUserIds}
                disabled={!isAdmin}
                placeholder="Имя, фамилия или должность"
                onChange={(ids) => {
                  setArchiveUserIds(ids);
                  setDirty(true);
                }}
              />
              <p className="sub">Кто видит архив. Администратор может всегда.</p>
              <PeopleList
                members={board.members}
                selected={archiveViewerIds}
                disabled={!isAdmin}
                placeholder="Имя, фамилия или должность"
                onChange={(ids) => {
                  setArchiveViewerIds(ids);
                  setDirty(true);
                }}
              />
            </div>
          ) : null}
        </section> : null}
        {tab === "fields" ? <section className="panel">
          <h2>Поля карточки</h2>
          <p className="sub">Кто включает поле, на какой стадии оно живое и после какой галочки открывается.</p>
          {fields.map((field) => (
            <div className="field-card" key={field.key}>
            <div className="field-line">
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
                  setFields(fields.map((item) => (
                    item.key === field.key
                      ? { ...item, field_type, unlock_conditions: field_type === "boolean" ? item.unlock_conditions : [] }
                      : item
                  )));
                  setDirty(true);
                }}
              >
                <option value="text">Текст</option>
                <option value="money">Сумма</option>
                <option value="boolean">Да/нет</option>
                <option value="file">Файл</option>
              </select>
              {isAdmin ? (
                <button className="text-btn" type="button" onClick={() => setConfirmField(field.key)}>Удалить</button>
              ) : <span />}
            </div>
            <label className="check-row">
              <input
                type="checkbox"
                checked={field.show_on_card}
                disabled={!isAdmin}
                onChange={(event) => {
                  const show_on_card = event.target.checked;
                  setFields(fields.map((item) => item.key === field.key ? { ...item, show_on_card } : item));
                  setDirty(true);
                }}
              />
              На карточке
            </label>
            <p className="sub">Кто включает. Откройте список или начните вводить имя, фамилию или должность.</p>
            <PeopleList
              members={board.members}
              selected={field.editor_user_ids}
              disabled={!isAdmin}
              placeholder="Имя, фамилия или должность"
              onChange={(editor_user_ids) => {
                setFields(fields.map((item) => item.key === field.key ? { ...item, editor_user_ids } : item));
                setDirty(true);
              }}
            />
            <div className="choice-row">
              <span className="sub">Стадии</span>
              {board.columns.map((column) => {
                const on = field.column_ids.includes(column.id);
                return (
                  <button
                    key={column.id}
                    type="button"
                    className={on ? "choice is-on" : "choice"}
                    disabled={!isAdmin}
                    onClick={() => {
                      const column_ids = on
                        ? field.column_ids.filter((id) => id !== column.id)
                        : [...field.column_ids, column.id];
                      setFields(fields.map((item) => item.key === field.key ? { ...item, column_ids } : item));
                      setDirty(true);
                    }}
                  >
                    {column.name}
                  </button>
                );
              })}
            </div>
            {field.field_type === "boolean" ? (
              <div className="choice-row">
                <span className="sub">Открывается после</span>
                {fields.filter((item) => item.field_type === "boolean" && item.key !== field.key).map((item) => {
                  const on = field.unlock_conditions.some((condition) => condition.type === "flag" && condition.field === item.key);
                  return (
                    <button
                      key={item.key}
                      type="button"
                      className={on ? "choice is-on" : "choice"}
                      disabled={!isAdmin}
                      onClick={() => {
                        const rest = field.unlock_conditions.filter((condition) => !(condition.type === "flag" && condition.field === item.key));
                        const unlock_conditions = on ? rest : [...rest, { type: "flag" as const, field: item.key }];
                        setFields(fields.map((entry) => entry.key === field.key ? { ...entry, unlock_conditions } : entry));
                        setDirty(true);
                      }}
                    >
                      {item.label}
                    </button>
                  );
                })}
              </div>
            ) : null}
            </div>
          ))}
          {isAdmin ? (
            <button
              className="text-btn"
              type="button"
              onClick={() => {
                setFields([...fields, blankField(freshKey())]);
                setDirty(true);
              }}
            >
              + Поле
            </button>
          ) : null}
        </section> : null}
        {tab === "card" ? (
          <section className="panel">
            <h2>Карточка на доске</h2>
            <p className="sub">Номер и название есть всегда. Ниже только поля с галочкой «На карточке».</p>
            <div className="card-sample">
              <div className="card">
                <div className="card-code">ЗК-0001</div>
                <div className="card-title">Образец заказа</div>
                <div className="card-meta">
                  {fields.filter((field) => field.show_on_card).map((field) => (
                    <div key={field.key}>
                      {field.field_type === "money" ? <b>1 280 000 ₽</b> : null}
                      {field.field_type === "boolean" ? "Да" : null}
                      {field.field_type === "file" ? "2 файла" : null}
                      {field.field_type === "text" ? "ООО «Пример»" : null}
                      <span className="sub"> {field.label}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </section>
        ) : null}
        {tab === "transitions" ? <section className="panel">
          <h2>Переходы</h2>
          <p className="sub">Кто переводит заказ и кто должен нажать «Согласовать». Откройте список или начните вводить имя, фамилию или должность. Условия на одной стрелке выполняются вместе.</p>
          {transitions.map((item) => {
            const from = board.columns.find((column) => column.id === item.from_column);
            const to = board.columns.find((column) => column.id === item.to_column);
            return (
              <article className="transition-line" id={`tr-${item.uid}`} key={item.uid}>
                <div>
                  <strong>{from?.name ?? "Колонка"} → {to?.name ?? "Колонка"}</strong>
                  <p className="sub">Кто переводит</p>
                  <PeopleList
                    members={board.members}
                    selected={item.allowed_user_ids}
                    disabled={!isAdmin}
                    placeholder="Имя, фамилия или должность"
                    onChange={(allowed_user_ids) => update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, allowed_user_ids } : entry))}
                  />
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
                  {(
                    [
                      ["assignee_set", "Нужен исполнитель"],
                      ["due_set", "Нужен срок"],
                      ["label_set", "Нужна метка"],
                    ] as const
                  ).map(([type, label]) => (
                    <label className="check-row" key={type}>
                      <input
                        type="checkbox"
                        checked={item.conditions.some((condition) => condition.type === type)}
                        disabled={!isAdmin}
                        onChange={(event) => {
                          const rest = item.conditions.filter((condition) => condition.type !== type);
                          const conditions = event.target.checked ? [...rest, { type }] : rest;
                          update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, conditions } : entry));
                        }}
                      />
                      {label}
                    </label>
                  ))}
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
                  <p className="sub">Подписи</p>
                  <PeopleList
                    members={board.members}
                    selected={item.approval_user_ids}
                    disabled={!isAdmin}
                    placeholder="Имя, фамилия или должность"
                    onChange={(approval_user_ids) => update(transitions.map((entry) => entry.uid === item.uid ? { ...entry, approval_user_ids } : entry))}
                  />
                  {isAdmin ? (
                    <button className="text-btn" type="button" onClick={() => setConfirmTransition(item.uid)}>Удалить переход</button>
                  ) : null}
                </div>
              </article>
            );
          })}
        </section> : null}
        {isAdmin ? (
          <div className="save-bar">
            <span>{message || (dirty ? "Есть несохранённые правила" : "Правила совпадают с доской")}</span>
            <button className="primary" type="button" disabled={!dirty} onClick={() => void onSave()}>Сохранить правила</button>
          </div>
        ) : message ? <div className="banner">{message}</div> : null}
      </div>
      {confirmField ? (
        <ConfirmDialog
          title="Убрать поле"
          body={`Убрать поле «${fields.find((field) => field.key === confirmField)?.label ?? ""}»? Оно пропадёт из правил после сохранения.`}
          confirmLabel="Убрать"
          onCancel={() => setConfirmField(null)}
          onConfirm={() => {
            const key = confirmField;
            setFields(fields.filter((item) => item.key !== key).map((item) => ({
              ...item,
              unlock_conditions: item.unlock_conditions.filter((condition) => !("field" in condition) || condition.field !== key),
            })));
            setTransitions(transitions.map((item) => ({
              ...item,
              required_fields: item.required_fields.filter((fieldKey) => fieldKey !== key),
              conditions: item.conditions.filter((condition) => !("field" in condition) || condition.field !== key),
            })));
            setConfirmField(null);
            setDirty(true);
          }}
        />
      ) : null}
      {confirmTransition ? (
        <ConfirmDialog
          title="Убрать переход"
          body={`Убрать переход «${board.columns.find((column) => column.id === transitions.find((item) => item.uid === confirmTransition)?.from_column)?.name ?? ""}» → «${board.columns.find((column) => column.id === transitions.find((item) => item.uid === confirmTransition)?.to_column)?.name ?? ""}»?`}
          confirmLabel="Убрать"
          onCancel={() => setConfirmTransition(null)}
          onConfirm={() => {
            setConfirmTransition(null);
            update(transitions.filter((entry) => entry.uid !== confirmTransition));
          }}
        />
      ) : null}
    </div>
  );
}
