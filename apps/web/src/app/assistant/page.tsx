"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch, streamChat } from "@/lib/api";
import { MarkdownMessage } from "@/components/MarkdownMessage";
import type { RecipeCard } from "@/lib/types";

interface UiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  tools?: string[];
  recipes?: RecipeCard[];
  provider?: string;
}

const PROMPTS = [
  "冰箱有鸡蛋和番茄，15分钟能做什么？",
  "两个人吃，想减脂，推荐几道高蛋白快手菜",
  "今晚想吃一道下饭的川菜",
  "豆腐和猪肉末能做什么家常菜？",
];

function getOrCreateSessionToken(): string {
  if (typeof window === "undefined") return "ssr-session";
  const key = "xmetai-food-v2-session";
  let token = localStorage.getItem(key);
  if (!token) {
    token =
      window.crypto?.randomUUID?.() ||
      `sess-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    localStorage.setItem(key, token);
  }
  return token;
}

export default function AssistantPage() {
  const [sessionToken, setSessionToken] = useState("");
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const token = getOrCreateSessionToken();
    setSessionToken(token);
    apiFetch<{ id: number; role: "user" | "assistant"; content: string }[]>(
      `/chat/sessions/${encodeURIComponent(token)}/messages`,
    )
      .then((rows) => {
        if (rows.length > 0) {
          setMessages(
            rows.map((r) => ({ id: String(r.id), role: r.role, content: r.content })),
          );
        }
      })
      .catch(() => {});
  }, []);

  async function handleSend(text: string) {
    const trimmed = text.trim();
    if (!trimmed || streaming || !sessionToken) return;
    setInput("");
    setError("");
    setStreaming(true);

    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: trimmed },
      { id: assistantMsgId, role: "assistant", content: "", tools: [], recipes: [] },
    ]);

    try {
      await streamChat(sessionToken, trimmed, {
        onMeta: (meta) => {
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantMsgId ? { ...m, provider: meta.provider } : m)),
          );
        },
        onToolCall: (tool) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? { ...m, tools: [...(m.tools || []), `正在调用 ${tool.name}`] }
                : m,
            ),
          );
        },
        onRecipes: (items) => {
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantMsgId ? { ...m, recipes: items } : m)),
          );
        },
        onDelta: (chunk) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId ? { ...m, content: m.content + chunk } : m,
            ),
          );
        },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "发送失败");
    } finally {
      setStreaming(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <p className="text-xs font-medium tracking-[0.18em] text-forest">DEEPSEEK AI STUDIO</p>
        <h1 className="mt-1 font-serif text-3xl font-bold text-ink">AI 烹饪助手</h1>
        <p className="mt-1 text-sm text-ink-muted">
          支持 SSE 实时流式回复、多轮上下文记忆与菜谱库工具调用；离线或未配置 Key 时自动切换本地规则引擎。
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {PROMPTS.map((p) => (
          <button
            key={p}
            type="button"
            disabled={streaming}
            onClick={() => handleSend(p)}
            className="rounded-full border border-[#d9cfbc] bg-paper-card px-3.5 py-1.5 text-xs text-ink-muted transition hover:border-forest hover:text-forest"
          >
            {p}
          </button>
        ))}
      </div>

      <div className="paper-card flex min-h-[420px] flex-col justify-between p-5">
        <div className="space-y-4 overflow-y-auto pb-4">
          {messages.length === 0 ? (
            <div className="py-16 text-center text-sm text-ink-muted">
              告诉我你冰箱里有什么食材、几个人吃、想吃什么口味，我立刻去菜谱库里帮你挑。
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex flex-col ${
                  msg.role === "user" ? "items-end" : "items-start"
                }`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    msg.role === "user"
                      ? "bg-forest text-paper"
                      : "border border-[#e6decb] bg-paper text-ink"
                  }`}
                >
                  {msg.tools && msg.tools.length > 0 && (
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {msg.tools.map((t, i) => (
                        <span
                          key={i}
                          className="rounded-md bg-forest-mist px-2 py-0.5 text-[11px] text-forest"
                        >
                          ⚙ {t}
                        </span>
                      ))}
                    </div>
                  )}
                  {msg.role === "assistant" ? (
                    msg.content ? (
                      <MarkdownMessage content={msg.content} />
                    ) : (
                      <p className="text-ink-muted">{streaming ? "思考中…" : ""}</p>
                    )
                  ) : (
                    <p className="whitespace-pre-wrap">{msg.content}</p>
                  )}
                </div>

                {msg.recipes && msg.recipes.length > 0 && (
                  <div className="mt-2 grid w-full max-w-[85%] gap-2 sm:grid-cols-2">
                    {msg.recipes.map((r) => (
                      <Link
                        key={r.id}
                        href={`/recipes/${r.slug}`}
                        className="rounded-xl border border-[#dfd6c5] bg-paper-card p-3 transition hover:border-forest"
                      >
                        <div className="flex items-center justify-between text-sm font-medium text-ink">
                          <span>
                            {r.icon} {r.name}
                          </span>
                          <span className="text-xs text-forest">{r.time_minutes} 分钟</span>
                        </div>
                        <p className="mt-1 line-clamp-1 text-xs text-ink-muted">{r.summary}</p>
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        {error && (
          <p className="mb-3 rounded-lg bg-terracotta-soft px-3 py-2 text-xs text-terracotta">
            {error}
          </p>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend(input);
          }}
          className="flex gap-2 border-t border-[#ebe3d3] pt-4"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="例如：有鸡胸肉、西兰花，两个人减脂吃，20分钟"
            className="flex-1 rounded-full border border-[#d8cebc] bg-paper px-4 py-2.5 text-sm outline-none focus:border-forest"
          />
          <button type="submit" disabled={streaming || !input.trim()} className="btn-primary">
            {streaming ? "生成中…" : "发送"}
          </button>
        </form>
      </div>
    </div>
  );
}
