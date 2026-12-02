export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

let refreshInProgress: Promise<boolean> | undefined;

async function send(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  headers.set("X-Raiz-Request", "1");
  if (init.body) headers.set("Content-Type", "application/json");
  return fetch("/api/v1" + path, { ...init, headers, cache: "no-store" });
}

async function renew() {
  const operation = async () => {
    if ((await send("/auth/me")).ok) return true;
    return (await send("/auth/refresh", { method: "POST" })).ok;
  };
  return navigator.locks
    ? navigator.locks.request("raiz-session", operation)
    : operation();
}

export async function api<T>(
  path: string,
  init?: RequestInit,
  retry = true,
): Promise<T> {
  let response = await send(path, init);
  if (response.status === 401 && retry) {
    refreshInProgress ??= renew().finally(() => {
      refreshInProgress = undefined;
    });
    if (await refreshInProgress) response = await send(path, init);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const field = payload.fields?.[0];
    throw new ApiError(
      response.status,
      field
        ? field.path.split(".").at(-1) + " · " + field.message
        : (payload.detail ?? "No se pudo conectar con Raíz Beauty."),
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export function write<T>(
  path: string,
  method: "POST" | "PATCH" | "DELETE",
  body?: unknown,
  retry = true,
) {
  return api<T>(
    path,
    { method, body: body === undefined ? undefined : JSON.stringify(body) },
    retry,
  );
}

export function workspaceApi<T>(
  scope: string,
  path: string,
  init?: RequestInit,
) {
  const headers = new Headers(init?.headers);
  if (scope !== "platform") headers.set("X-Raiz-Workspace", scope);
  return api<T>(path, { ...init, headers });
}

export function message(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : "No se pudo conectar. Intenta de nuevo.";
}

export type Page<T> = { items: T[]; total: number; page: number; size: number };
export type Choice = { id: string; name: string };
export type Me = {
  user: Choice & { email: string; username: string };
  area: "account" | "platform" | "tenant";
  platform_available: boolean;
  mfa_enabled: boolean;
  mfa_enrollment_required: boolean;
  mfa_mandatory: boolean;
  tenants: Choice[];
  tenant:
    | (Choice & { is_demo: boolean; timezone: string; logo_url: string | null })
    | null;
  branches: (Choice & { timezone: string })[];
  branch_id: string | null;
  permissions: string[];
  commercial_state?: string | null;
  roles: string[];
};
