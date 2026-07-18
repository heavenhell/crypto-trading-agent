export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";
const API_TOKEN = process.env.NEXT_PUBLIC_API_TOKEN ?? "";

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(API_TOKEN ? { Authorization: `Bearer ${API_TOKEN}` } : {}),
      ...options?.headers,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail ?? `请求失败 (${response.status})`);
  }
  return response.json() as Promise<T>;
}
