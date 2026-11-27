export type ParamSpec = {
  type: "string" | "integer" | "number" | "boolean" | "enum";
  default?: unknown;
  required?: boolean;
  multiline?: boolean;
  label?: string;
  min?: number;
  max?: number;
  step?: number;
  options?: string[];
  max_length?: number;
};
export type Model = { id: string; type: "image" | "video" | "tts" | "music"; title: string; params: Record<string, ParamSpec> };
export type Job = {
  id: string; type: Model["type"]; model: string; params: Record<string, unknown>;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  progress: number; message: string | null; error: string | null;
  asset_url: string | null; asset_mime: string | null; gpu_seconds: number; created_at: string;
};
export type Me = { name: string; is_admin: boolean; jobs_today: number; daily_jobs_quota: number; gpu_seconds_today: number; daily_gpu_seconds_quota: number };

const KEY = "mf_api_key";
export const getKey = () => localStorage.getItem(KEY) ?? "";
export const setKey = (k: string) => (k ? localStorage.setItem(KEY, k) : localStorage.removeItem(KEY));

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", "X-API-Key": getKey(), ...(init.headers ?? {}) },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* ignore */ }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<T>;
}

export const api = {
  me: () => call<Me>("/v1/me"),
  models: () => call<Model[]>("/v1/models"),
  jobs: () => call<Job[]>("/v1/jobs?limit=60"),
  create: (model: string, params: Record<string, unknown>) =>
    call<{ job_id: string }>("/v1/jobs", { method: "POST", body: JSON.stringify({ model, params }) }),
  cancel: (id: string) => call<Job>(`/v1/jobs/${id}`, { method: "DELETE" }),
};
