import type { Role } from "./types";

export const ROLES: { id: Role; label: string; short: string }[] = [
  { id: "admin", label: "Администратор", short: "АДМ" },
  { id: "warehouse", label: "Склад", short: "СКЛ" },
  { id: "plant_director", label: "Директор завода", short: "ДЗ" },
  { id: "director", label: "Директор", short: "ДИР" },
  { id: "accountant", label: "Бухгалтер", short: "БУХ" },
  { id: "worker", label: "Работник", short: "РАБ" },
];

export const DEMO_LOGINS: { username: string; role: Role; label: string; hint: string }[] = [
  { username: "warehouse", role: "warehouse", label: "Склад", hint: "принимает заявку" },
  { username: "plant_director", role: "plant_director", label: "Директор завода", hint: "подтверждает детали" },
  { username: "director", role: "director", label: "Директор", hint: "согласует бюджет" },
  { username: "accountant", role: "accountant", label: "Бухгалтер", hint: "закрывает поступления" },
  { username: "worker", role: "worker", label: "Работник", hint: "ведёт производство" },
  { username: "admin", role: "admin", label: "Администратор", hint: "настраивает правила" },
];

export const ROLE_COLOR: Record<Role, string> = {
  admin: "#5e4db2",
  warehouse: "#0c6e9b",
  plant_director: "#1f7a4d",
  director: "#b85c00",
  accountant: "#ae2e24",
  worker: "#44546f",
};

export function roleLabel(role: Role | null | undefined): string {
  return ROLES.find((item) => item.id === role)?.label ?? "Участник";
}
