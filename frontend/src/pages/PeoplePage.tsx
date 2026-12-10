import { FormEvent, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api } from "../api";
import { AppHeader } from "../components/AppHeader";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { PeopleList } from "../components/PeopleList";
import { personCaption, personName } from "../people";
import { useMe } from "../session";
import type { JobTitle, Person } from "../types";
import { useBoard } from "../useBoard";

export function PeoplePage() {
  const params = useParams();
  const boardId = Number(params.boardId);
  const me = useMe();
  const queryClient = useQueryClient();
  const { data: board, isLoading, isError, save } = useBoard(boardId);
  const people = useQuery({
    queryKey: ["people"],
    queryFn: () => api<Person[]>("/api/people/"),
  });
  const positions = useQuery({
    queryKey: ["positions"],
    queryFn: () => api<JobTitle[]>("/api/positions/"),
  });
  const [userId, setUserId] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("demo");
  const [positionId, setPositionId] = useState("");
  const [positionName, setPositionName] = useState("");
  const [message, setMessage] = useState("");
  const [dropMember, setDropMember] = useState<number | null>(null);
  const [dropPosition, setDropPosition] = useState<JobTitle | null>(null);

  if (isError) return <div className="boot">Не удалось открыть состав</div>;
  if (isLoading || !board) return <div className="boot">Открываем состав…</div>;
  const current = board;

  const isAdmin = current.is_admin || me.is_admin;
  const orgAdmin = me.is_admin;
  const roster = people.data ?? [];
  const outside = roster.filter((person) => !current.members.some((member) => member.id === person.id));
  const accountOf = new Map(roster.map((person) => [person.id, person.account]));

  async function addMember(event: FormEvent) {
    event.preventDefault();
    if (!userId) return;
    setMessage("");
    try {
      await save(`/api/boards/${current.id}/members/`, "POST", { user_id: Number(userId) });
      setMessage("Человек добавлен на доску");
    } catch (caught) {
      setMessage(caught instanceof ApiError ? caught.message : "Не удалось добавить");
    }
  }

  async function createPerson(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      const person = await api<Person>("/api/people/", {
        method: "POST",
        body: JSON.stringify({
          first_name: firstName,
          last_name: lastName,
          username: login,
          password,
          position_id: Number(positionId),
        }),
      });
      await save(`/api/boards/${current.id}/members/`, "POST", { user_id: person.id });
      setFirstName("");
      setLastName("");
      setLogin("");
      await queryClient.invalidateQueries({ queryKey: ["people"] });
      setMessage("Коллега создан и добавлен на доску");
    } catch (caught) {
      setMessage(caught instanceof ApiError ? caught.message : "Не удалось создать");
    }
  }

  return (
    <div className="rules-page">
      <div className="board-page" style={{ minHeight: "auto", background: current.background }}>
        <AppHeader
          title="Люди"
          subtitle={current.title}
          me={me}
          boardId={current.id}
          actions={<Link className="ghost" to={`/board/${current.id}`}>К доске</Link>}
        />
      </div>
      <div className="rules-wrap">
        <section className="panel">
          <h2>На этой доске</h2>
          <p className="sub">Сотрудник — это имя, фамилия и должность. Кто что делает на доске, администратор привязывает поимённо в правилах.</p>
          {current.members.map((member) => (
            <div className="person-line" key={member.id}>
              <strong>{personName(member)}</strong>
              <span className="sub">{member.position || "без должности"}</span>
              <span className="sub">{accountOf.get(member.id) ?? ""}</span>
              {isAdmin ? (
                <button className="text-btn" type="button" onClick={() => setDropMember(member.id)}>
                  Убрать
                </button>
              ) : <span />}
            </div>
          ))}
        </section>
        {isAdmin ? (
          <section className="panel">
            <h2>Добавить на доску</h2>
            <form className="people-form" onSubmit={(event) => void addMember(event)}>
              <PeopleList
                members={outside}
                selected={userId ? [Number(userId)] : []}
                single
                placeholder="Имя, фамилия или должность"
                onChange={(ids) => setUserId(ids[0] ? String(ids[0]) : "")}
              />
              <button className="primary" type="submit" disabled={!userId}>Добавить</button>
            </form>
          </section>
        ) : null}
        {orgAdmin ? (
          <section className="panel">
            <h2>Должности</h2>
            <p className="sub">Сначала создайте должность, потом человека. В поиске будут имя, фамилия и эта должность.</p>
            {(positions.data ?? []).map((item) => (
              <div className="person-line" key={item.id}>
                <strong>{item.name}</strong>
                <span />
                <span />
                <button className="text-btn" type="button" onClick={() => setDropPosition(item)}>Убрать</button>
              </div>
            ))}
            <form
              className="people-form"
              onSubmit={(event) => {
                event.preventDefault();
                const name = positionName.trim();
                if (!name) return;
                setMessage("");
                void api<JobTitle>("/api/positions/", { method: "POST", body: JSON.stringify({ name }) })
                  .then(async () => {
                    setPositionName("");
                    await queryClient.invalidateQueries({ queryKey: ["positions"] });
                    setMessage("Должность создана");
                  })
                  .catch((caught) => setMessage(caught instanceof ApiError ? caught.message : "Не удалось создать должность"));
              }}
            >
              <input value={positionName} placeholder="Новая должность" onChange={(event) => setPositionName(event.target.value)} />
              <button className="primary" type="submit" disabled={!positionName.trim()}>Добавить должность</button>
            </form>
          </section>
        ) : null}
        {orgAdmin ? (
          <section className="panel">
            <h2>Новый коллега</h2>
            <form className="people-form" onSubmit={(event) => void createPerson(event)}>
              <input value={firstName} placeholder="Имя" onChange={(event) => setFirstName(event.target.value)} />
              <input value={lastName} placeholder="Фамилия" onChange={(event) => setLastName(event.target.value)} />
              <input value={login} placeholder="Логин" onChange={(event) => setLogin(event.target.value)} />
              <input value={password} placeholder="Пароль" onChange={(event) => setPassword(event.target.value)} />
              <select value={positionId} onChange={(event) => setPositionId(event.target.value)}>
                <option value="">Должность</option>
                {(positions.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
              <button className="primary" type="submit" disabled={!firstName.trim() || !lastName.trim() || !login.trim() || !positionId}>Создать</button>
            </form>
          </section>
        ) : null}
        {message ? <div className="banner">{message}</div> : null}
        {dropMember != null ? (
          <ConfirmDialog
            title="Убрать с доски"
            body={`Убрать ${personCaption(current.members.find((member) => member.id === dropMember) ?? { display_name: "человека" })} с доски? Он пропадёт со стрелок и галочек. Если на стрелке больше никого не останется, стрелка тоже уйдёт.`}
            confirmLabel="Убрать"
            onCancel={() => setDropMember(null)}
            onConfirm={() => {
              const id = dropMember;
              setDropMember(null);
              void save(`/api/boards/${current.id}/members/${id}/`, "DELETE").catch((caught) => {
                setMessage(caught instanceof ApiError ? caught.message : "Не удалось убрать");
              });
            }}
          />
        ) : null}
        {dropPosition ? (
          <ConfirmDialog
            title="Убрать должность"
            body={`Убрать должность «${dropPosition.name}»?`}
            confirmLabel="Убрать"
            onCancel={() => setDropPosition(null)}
            onConfirm={() => {
              const id = dropPosition.id;
              setDropPosition(null);
              void api(`/api/positions/${id}/`, { method: "DELETE" })
                .then(async () => {
                  await queryClient.invalidateQueries({ queryKey: ["positions"] });
                  setMessage("Должность убрана");
                })
                .catch((caught) => setMessage(caught instanceof ApiError ? caught.message : "Не удалось убрать должность"));
            }}
          />
        ) : null}
      </div>
    </div>
  );
}
