import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { ApiError, api } from "../api";
import { getToken, setToken } from "../auth";
import { personCaption, personName } from "../people";
import type { Me, OrgPerson, OrgPreview } from "../types";

export function LoginPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const token = getToken();
  const existing = useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/api/me/"),
    enabled: Boolean(token),
    retry: false,
  });
  const orgs = useQuery({
    queryKey: ["organizations"],
    queryFn: () => api<OrgPreview[]>("/api/organizations/"),
  });
  const [orgId, setOrgId] = useState<number | null>(null);
  const [account, setAccount] = useState("");
  const [password, setPassword] = useState("demo");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [creating, setCreating] = useState(false);
  const [orgName, setOrgName] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [job, setJob] = useState("Администратор");
  const [adminAccount, setAdminAccount] = useState("admin");
  const [adminPassword, setAdminPassword] = useState("");
  const people = useQuery({
    queryKey: ["organization-people", orgId],
    queryFn: () => api<OrgPerson[]>(`/api/organizations/${orgId}/people/`),
    enabled: orgId != null,
  });

  if (token && existing.data) {
    return <Navigate to="/boards" replace />;
  }

  const current = (orgs.data ?? []).find((item) => item.id === orgId) ?? null;

  async function enter(nextAccount: string, nextPassword: string) {
    if (orgId == null) return;
    setError("");
    setPending(true);
    try {
      const data = await api<{ access: string; user: Me }>("/api/auth/login/", {
        method: "POST",
        body: JSON.stringify({
          organization_id: orgId,
          username: nextAccount,
          password: nextPassword,
        }),
      });
      setToken(data.access);
      queryClient.setQueryData(["me"], data.user);
      navigate("/boards");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Не удалось войти");
    } finally {
      setPending(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void enter(account.trim(), password);
  }

  async function onRegister(event: FormEvent) {
    event.preventDefault();
    setError("");
    setPending(true);
    try {
      const data = await api<{ access: string; user: Me }>("/api/organizations/", {
        method: "POST",
        body: JSON.stringify({
          name: orgName,
          first_name: firstName,
          last_name: lastName,
          position_name: job,
          account: adminAccount,
          password: adminPassword,
        }),
      });
      setToken(data.access);
      queryClient.setQueryData(["me"], data.user);
      navigate("/boards");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Не удалось создать организацию");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="login-shell">
      <section className="login-story">
        <div>
          <div className="brand-mark" aria-hidden="true">
            <span /><span /><span />
          </div>
          <h1>Доска заказов</h1>
          <p className="lede">
            У каждой организации свои доски, сотрудники и правила. Карточку двигает тот человек, которого администратор указал на стрелке.
          </p>
        </div>
        <footer>Демо-организации Металл, Дерево и Пластик. Пароль сотрудников — demo.</footer>
      </section>
      <section className="login-panel">
        {creating ? (
          <>
            <h2>Новая организация</h2>
            <p className="sub">Создаётся аккаунт администратора. Дальше он сам заведёт доски, должности и людей.</p>
            <form className="login-form" onSubmit={(event) => void onRegister(event)}>
              <label>
                <span>Организация</span>
                <input value={orgName} placeholder="Трубы" onChange={(event) => setOrgName(event.target.value)} />
              </label>
              <label>
                <span>Имя</span>
                <input value={firstName} onChange={(event) => setFirstName(event.target.value)} />
              </label>
              <label>
                <span>Фамилия</span>
                <input value={lastName} onChange={(event) => setLastName(event.target.value)} />
              </label>
              <label>
                <span>Должность</span>
                <input value={job} onChange={(event) => setJob(event.target.value)} />
              </label>
              <label>
                <span>Логин</span>
                <input value={adminAccount} onChange={(event) => setAdminAccount(event.target.value)} />
              </label>
              <label>
                <span>Пароль</span>
                <input type="password" value={adminPassword} onChange={(event) => setAdminPassword(event.target.value)} />
              </label>
              {error ? <p className="form-error">{error}</p> : null}
              <button className="primary" type="submit" disabled={pending || !orgName.trim() || !firstName.trim() || !lastName.trim() || !job.trim() || !adminAccount.trim() || adminPassword.length < 4}>
                Создать и войти
              </button>
              <button className="text-btn" type="button" onClick={() => { setCreating(false); setError(""); }}>К организациям</button>
            </form>
          </>
        ) : current == null ? (
          <>
            <h2>Организация</h2>
            <p className="sub">Выберите свою. Внутри будут её сотрудники и доски.</p>
            <div className="role-grid">
              {(orgs.data ?? []).map((item) => (
                <button key={item.id} className="role-btn" type="button" onClick={() => { setOrgId(item.id); setError(""); }}>
                  <strong>{item.name}</strong>
                  <small>свои доски и люди</small>
                </button>
              ))}
            </div>
            <button className="text-btn" type="button" onClick={() => setCreating(true)}>Новая организация</button>
          </>
        ) : (
          <>
            <h2>{current.name}</h2>
            <p className="sub">Войдите сотрудником. Пароль демо-входов уже подставлен, его можно заменить.</p>
            <div className="role-grid">
              {(people.data ?? []).map((person) => (
                <button
                  key={person.id}
                  className="role-btn"
                  type="button"
                  disabled={pending}
                  onClick={() => {
                    setAccount(person.account);
                    void enter(person.account, password);
                  }}
                >
                  <strong>{personName(person)}</strong>
                  <small>{person.position || personCaption(person)}</small>
                </button>
              ))}
            </div>
            <div className="divider">или по логину</div>
            <form className="login-form" onSubmit={onSubmit}>
              <label>
                <span>Логин</span>
                <input value={account} onChange={(event) => setAccount(event.target.value)} autoComplete="username" />
              </label>
              <label>
                <span>Пароль</span>
                <input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                />
              </label>
              {error ? <p className="form-error">{error}</p> : null}
              <button className="primary" type="submit" disabled={pending || !account.trim()}>Войти</button>
            </form>
            <button className="text-btn" type="button" onClick={() => { setOrgId(null); setAccount(""); setError(""); }}>Другая организация</button>
          </>
        )}
      </section>
    </div>
  );
}
