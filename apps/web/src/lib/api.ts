import type { RecipeCard } from "./types";

const BROWSER_API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";
const SERVER_API_BASE = process.env.INTERNAL_API_BASE_URL || "http://127.0.0.1:8000/api/v1";

export function getApiBase(): string {
  return typeof window === "undefined" ? SERVER_API_BASE : BROWSER_API_BASE;
}

export class ApiError extends Error {
  code: string;
  status: number;
  requestId?: string;

  constructor(message: string, code: string, status: number, requestId?: string) {
    super(message);
    this.code = code;
    this.status = status;
    this.requestId = requestId;
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBase()}${path}`;
  const res = await fetch(url, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });

  const payload = await res.json().catch(() => null);
  if (!res.ok) {
    const errObj = payload?.error;
    throw new ApiError(
      errObj?.message || `请求失败（${res.status}）`,
      errObj?.code || `HTTP_${res.status}`,
      res.status,
      errObj?.request_id,
    );
  }
  return payload as T;
}

export interface StreamHandlers {
  onMeta?: (meta: { provider: string; model: string; session_id: string }) => void;
  onToolCall?: (tool: { name: string; arguments: Record<string, unknown> }) => void;
  onRecipes?: (items: RecipeCard[]) => void;
  onDelta?: (text: string) => void;
  onDone?: (info: { provider: string; latency_ms: number }) => void;
}

export async function streamChat(
  sessionToken: string,
  message: string,
  handlers: StreamHandlers,
): Promise<void> {
  const res = await fetch(`${getApiBase()}/chat/stream`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_token: sessionToken, message }),
  });

  if (!res.ok || !res.body) {
    const errPayload = await res.json().catch(() => null);
    throw new ApiError(
      errPayload?.error?.message || "AI 对话服务暂时不可用",
      errPayload?.error?.code || "STREAM_ERROR",
      res.status,
    );
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      const lines = block.split("\n");
      let eventName = "message";
      let dataStr = "";
      for (const line of lines) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        if (line.startsWith("data:")) dataStr += line.slice(5).trim();
      }
      if (!dataStr) continue;
      const parsed = JSON.parse(dataStr);
      if (eventName === "meta") handlers.onMeta?.(parsed);
      else if (eventName === "tool_call") handlers.onToolCall?.(parsed);
      else if (eventName === "recipes") handlers.onRecipes?.(parsed.items || []);
      else if (eventName === "delta") handlers.onDelta?.(parsed.text || "");
      else if (eventName === "done") handlers.onDone?.(parsed);
    }
  }
}
