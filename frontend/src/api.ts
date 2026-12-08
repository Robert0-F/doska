import { clearToken, getToken } from "./auth";

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response: Response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new ApiError("Сервер недоступен. Проверьте, что доска запущена.", 0);
  }

  if (response.status === 204) return undefined as T;

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && !window.location.pathname.startsWith("/login")) {
      clearToken();
      window.location.assign("/login");
    }
    const detail = typeof data.detail === "string" ? data.detail : "Не удалось выполнить запрос";
    throw new ApiError(detail, response.status, data.code);
  }
  return data as T;
}
