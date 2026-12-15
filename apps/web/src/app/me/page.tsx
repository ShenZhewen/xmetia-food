"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { UserProfile } from "@/lib/types";

interface FavoriteItem {
  favorite_id: string;
  recipe_id: string;
  slug: string;
  name: string;
  cuisine: string;
  time_minutes: number;
  icon: string;
}

interface ShoppingList {
  id: string;
  title: string;
  items: { id: string; ingredient_name: string; amount_text: string; category: string }[];
}

const CN_PHONE_RE = /^1[3-9]\d{9}$/;

function maskPhone(phone: string): string {
  if (phone.length === 11) return `${phone.slice(0, 3)}****${phone.slice(7)}`;
  return phone;
}

export default function MePage() {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authTab, setAuthTab] = useState<"login" | "register">("login");
  const [account, setAccount] = useState("");
  const [phoneError, setPhoneError] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState("");
  const [favorites, setFavorites] = useState<FavoriteItem[]>([]);
  const [lists, setLists] = useState<ShoppingList[]>([]);

  async function loadProfile() {
    try {
      const me = await apiFetch<UserProfile>("/auth/me");
      setUser(me);
      const [favs, sls] = await Promise.all([
        apiFetch<{ items: FavoriteItem[] }>("/me/favorites"),
        apiFetch<ShoppingList[]>("/me/shopping-lists"),
      ]);
      setFavorites(favs.items || []);
      setLists(sls || []);
    } catch {
      setUser(null);
    }
  }

  useEffect(() => {
    loadProfile();
  }, []);

  function validateAccountInput(val: string, tab: "login" | "register"): string {
    const trimmed = val.trim();
    if (!trimmed) return "";
    if (tab === "register") {
      return CN_PHONE_RE.test(trimmed) ? "" : "请输入正确的 11 位中国大陆手机号";
    }
    // Login allows 11-digit phone or admin email
    if (trimmed.includes("@")) return "";
    return CN_PHONE_RE.test(trimmed) ? "" : "请输入正确的 11 位手机号（或邮箱）";
  }

  async function handleAuth(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    const trimmed = account.trim();
    const validationMsg = validateAccountInput(trimmed, authTab);
    if (validationMsg) {
      setPhoneError(validationMsg);
      return;
    }
    setPhoneError("");

    try {
      const endpoint = authTab === "login" ? "/auth/login" : "/auth/register";
      const body =
        authTab === "login"
          ? { account: trimmed, password }
          : {
              phone: trimmed,
              password,
              display_name: displayName.trim() || `厨友${trimmed.slice(-4)}`,
            };
      await apiFetch(endpoint, { method: "POST", body: JSON.stringify(body) });
      await loadProfile();
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败");
    }
  }

  async function handleLogout() {
    await apiFetch("/auth/logout", { method: "POST" }).catch(() => {});
    setUser(null);
    setFavorites([]);
    setLists([]);
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-md space-y-6">
        <div className="paper-card p-6 sm:p-8">
          <div className="flex gap-2 border-b border-[#ebe3d3] pb-4">
            <button
              type="button"
              onClick={() => {
                setAuthTab("login");
                setPhoneError("");
                setError("");
              }}
              className={`rounded-full px-4 py-1.5 text-sm ${
                authTab === "login" ? "bg-forest text-paper" : "text-ink-muted"
              }`}
            >
              手机号登录
            </button>
            <button
              type="button"
              onClick={() => {
                setAuthTab("register");
                setPhoneError("");
                setError("");
              }}
              className={`rounded-full px-4 py-1.5 text-sm ${
                authTab === "register" ? "bg-forest text-paper" : "text-ink-muted"
              }`}
            >
              手机号注册
            </button>
          </div>

          <form onSubmit={handleAuth} className="mt-5 space-y-4">
            {authTab === "register" && (
              <div>
                <label className="block text-xs text-ink-muted">昵称</label>
                <input
                  type="text"
                  required
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="给自己起个好听的昵称"
                  className="mt-1 w-full rounded-xl border border-[#d8cebc] bg-paper px-3.5 py-2.5 text-sm outline-none focus:border-forest"
                />
              </div>
            )}
            <div>
              <label className="block text-xs text-ink-muted">
                {authTab === "register" ? "手机号" : "手机号（或邮箱）"}
              </label>
              <input
                type={authTab === "register" ? "tel" : "text"}
                inputMode={authTab === "register" ? "numeric" : "text"}
                maxLength={authTab === "register" ? 11 : 120}
                required
                value={account}
                onChange={(e) => {
                  const next =
                    authTab === "register"
                      ? e.target.value.replace(/\D/g, "").slice(0, 11)
                      : e.target.value;
                  setAccount(next);
                  if (phoneError) setPhoneError(validateAccountInput(next, authTab));
                }}
                onBlur={() => setPhoneError(validateAccountInput(account, authTab))}
                placeholder={
                  authTab === "register" ? "请输入 11 位中国大陆手机号" : "请输入手机号"
                }
                className={`mt-1 w-full rounded-xl border bg-paper px-3.5 py-2.5 text-sm outline-none ${
                  phoneError
                    ? "border-terracotta focus:border-terracotta"
                    : "border-[#d8cebc] focus:border-forest"
                }`}
              />
              {phoneError && (
                <p className="mt-1 text-xs text-terracotta">{phoneError}</p>
              )}
            </div>
            <div>
              <label className="block text-xs text-ink-muted">密码（至少 8 位）</label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[#d8cebc] bg-paper px-3.5 py-2.5 text-sm outline-none focus:border-forest"
              />
            </div>
            {error && <p className="text-xs text-terracotta">{error}</p>}
            <button type="submit" className="btn-primary w-full">
              {authTab === "login" ? "登录" : "创建账号"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <div className="paper-card flex flex-wrap items-center justify-between gap-4 p-6">
        <div>
          <p className="text-xs text-forest">角色：{user.role}</p>
          <h1 className="font-serif text-2xl font-bold text-ink">{user.display_name}</h1>
          <p className="text-xs text-ink-muted">
            {user.phone ? maskPhone(user.phone) : user.email}
          </p>
        </div>
        <button type="button" onClick={handleLogout} className="btn-quiet">
          退出登录
        </button>
      </div>

      <section className="space-y-3">
        <h2 className="font-serif text-xl font-bold text-ink">我的收藏 ({favorites.length})</h2>
        {favorites.length === 0 ? (
          <p className="text-sm text-ink-muted">还没有收藏菜谱，去菜谱库逛逛吧。</p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-3">
            {favorites.map((fav) => (
              <Link
                key={fav.favorite_id}
                href={`/recipes/${fav.slug}`}
                className="paper-card p-4 hover:border-forest"
              >
                <strong className="font-serif text-base text-ink">
                  {fav.icon} {fav.name}
                </strong>
                <p className="mt-1 text-xs text-ink-muted">
                  {fav.cuisine} · {fav.time_minutes} 分钟
                </p>
              </Link>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="font-serif text-xl font-bold text-ink">我的买菜清单 ({lists.length})</h2>
        {lists.length === 0 ? (
          <p className="text-sm text-ink-muted">在任意菜谱详情页点击「加入买菜清单」即可自动生成。</p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            {lists.map((sl) => (
              <div key={sl.id} className="paper-card p-5">
                <h3 className="font-serif text-lg font-bold text-ink">{sl.title}</h3>
                <ul className="mt-3 divide-y divide-[#efe8da] text-sm">
                  {sl.items.map((item) => (
                    <li key={item.id} className="flex justify-between py-1.5">
                      <span>{item.ingredient_name}</span>
                      <span className="text-xs text-ink-muted">{item.amount_text}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
