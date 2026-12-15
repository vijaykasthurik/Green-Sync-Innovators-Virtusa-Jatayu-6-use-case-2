// Thin fetch wrapper: same-origin cookies, CSRF header on state changes, calm error objects.

export class ApiError extends Error {
  status: number;
  code: string;
  extra: Record<string, unknown>;
  constructor(status: number, code: string, message: string, extra: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.extra = extra;
  }
}

export function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)cc_csrf=([^;]+)/);
  return m?.[1] ? decodeURIComponent(m[1]) : '';
}

const OFFLINE_MESSAGE = 'The service cannot be reached. Retrying automatically.';

async function parse(res: Response): Promise<unknown> {
  const type = res.headers.get('content-type') ?? '';
  if (res.status === 204) return null;
  if (type.includes('application/json')) return res.json();
  return res.text();
}

export async function api<T>(
  path: string,
  init: RequestInit & { json?: unknown; form?: FormData } = {},
): Promise<T> {
  const method = (init.method ?? (init.json || init.form ? 'POST' : 'GET')).toUpperCase();
  const headers = new Headers(init.headers);
  let body: BodyInit | undefined;
  if (init.json !== undefined) {
    headers.set('content-type', 'application/json');
    body = JSON.stringify(init.json);
  } else if (init.form) {
    body = init.form;
  }
  if (method !== 'GET' && method !== 'HEAD') headers.set('x-csrf-token', csrfToken());
  let res: Response;
  try {
    res = await fetch(path, { ...init, method, headers, body, credentials: 'same-origin' });
  } catch {
    throw new ApiError(0, 'offline', OFFLINE_MESSAGE);
  }
  const data = await parse(res);
  if (!res.ok) {
    const d = (typeof data === 'object' && data ? data : {}) as Record<string, unknown>;
    const message =
      typeof d.message === 'string'
        ? d.message
        : res.status >= 500
          ? 'Something went wrong on our side. Please try again.'
          : 'The request could not be completed.';
    throw new ApiError(res.status, typeof d.code === 'string' ? d.code : 'error', message, d);
  }
  return data as T;
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}
