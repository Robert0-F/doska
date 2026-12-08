import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { clearToken } from "../auth";
import { roleLabel } from "../roles";
import type { Me } from "../types";
import { Avatar } from "./Avatar";

export function AppHeader({
  title,
  subtitle,
  me,
  boardId,
  actions,
}: {
  title: string;
  subtitle?: string;
  me: Me;
  boardId?: number;
  actions?: React.ReactNode;
}) {
  const queryClient = useQueryClient();
  return (
    <header className="app-header">
      <Link to={boardId ? `/board/${boardId}` : "/login"} className="header-title">
        <small>{subtitle}</small>
        <strong>{title}</strong>
      </Link>
      <div className="header-actions">
        {actions}
        <div className="who">
          <Avatar name={me.display_name} role={me.role} />
          <span>{roleLabel(me.role)}</span>
        </div>
        <button
          className="ghost"
          type="button"
          onClick={() => {
            clearToken();
            queryClient.clear();
            window.location.assign("/login");
          }}
        >
          Выйти
        </button>
      </div>
    </header>
  );
}
