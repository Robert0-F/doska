import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { ApiError, api } from "../api";
import { getToken, setToken } from "../auth";
import { DEMO_LOGINS } from "../roles";
import type { Me } from "../types";

const STAGES = [
  "Заявка поступила",
  "Проверка склада",
  "Подтверждение деталей",
  "Согласование бюджета",
  "В производстве",
  "Закрывающие документы",
  "Заказ закрыт",
];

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
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("demo");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  if (token && existing.data?.boards[0]) {
    return <Navigate to={`/board/${existing.data.boards[0].id}`} replace />;
  }

  async function enter(nextUser: string, nextPassword: string) {
    setError("");
    setPending(true);
    try {
      const data = await api<{ access: string; user: Me }>("/api/auth/login/", {
        method: "POST",
        body: JSON.stringify({ username: nextUser, password: nextPassword }),
      });
      setToken(data.access);
      queryClient.setQueryData(["me"], data.user);
      const boardId = data.user.boards[0]?.id;
      if (!boardId) {
        setError("Для этого входа нет доски");
        return;
      }
      navigate(`/board/${boardId}`);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Не удалось войти");
    } finally {
      setPending(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void enter(username.trim(), password);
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
            Заявка живёт карточкой. Колонка — стадия. Дальше её двигает только та роль,
            которой это разрешено правилами доски.
          </p>
          <ol className="stage-list">
            {STAGES.map((stage, index) => (
              <li key={stage}>
                <b>{index + 1}</b>
                {stage}
              </li>
            ))}
          </ol>
        </div>
        <footer>Демо-завод. Пароль у всех входов — demo.</footer>
      </section>
      <section className="login-panel">
        <h2>Войти как роль</h2>
        <p className="sub">Один и тот же заказ, разные права на переход.</p>
        <div className="role-grid">
          {DEMO_LOGINS.map((item) => (
            <button
              key={item.username}
              className="role-btn"
              type="button"
              disabled={pending}
              onClick={() => void enter(item.username, "demo")}
            >
              <strong>{item.label}</strong>
              <small>{item.hint}</small>
            </button>
          ))}
        </div>
        <div className="divider">или по логину</div>
        <form className="login-form" onSubmit={onSubmit}>
          <label>
            <span>Логин</span>
            <input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" />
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
          <button className="primary" type="submit" disabled={pending}>
            Войти
          </button>
        </form>
      </section>
    </div>
  );
}
