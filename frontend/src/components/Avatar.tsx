import type { Role } from "../types";
import { ROLE_COLOR } from "../roles";

export function Avatar({ name, role, size = 28 }: { name: string; role?: Role | null; size?: number }) {
  return (
    <span
      className="avatar"
      title={name}
      style={{ width: size, height: size, background: ROLE_COLOR[role || "worker"], fontSize: size < 26 ? 11 : 13 }}
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}
