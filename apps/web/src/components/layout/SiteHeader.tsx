"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Coffee } from "lucide-react";
import { DonateModal } from "@/components/DonateModal";
import { apiFetch } from "@/lib/api";
import type { UserProfile } from "@/lib/types";

const NAV_ITEMS = [
  { href: "/", label: "全部菜谱" },
  { href: "/map", label: "风味地图" },
  { href: "/assistant", label: "AI 助手" },
];

export function SiteHeader() {
  const pathname = usePathname();
  const [user, setUser] = useState<UserProfile | null>(null);
  const [donateOpen, setDonateOpen] = useState(false);

  useEffect(() => {
    apiFetch<UserProfile>("/auth/me")
      .then(setUser)
      .catch(() => setUser(null));
  }, [pathname]);

  return (
    <header className="sticky top-0 z-40 border-b border-[#e5dccb] bg-paper/90 backdrop-blur-md">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <Link href="/" className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-forest font-serif text-lg font-bold text-paper shadow-sm">
            灶
          </span>
          <span className="leading-tight">
            <strong className="block font-serif text-lg text-ink">灶见</strong>
            <small className="block text-[10px] tracking-[0.2em] text-ink-muted">
              AI RECIPE STUDIO
            </small>
          </span>
        </Link>

        <nav className="hidden items-center gap-1 md:flex" aria-label="主导航">
          {NAV_ITEMS.map((item) => {
            const active =
              item.href === "/"
                ? pathname === "/" || pathname.startsWith("/recipes")
                : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`rounded-full px-4 py-2 text-sm transition ${
                  active
                    ? "bg-forest text-paper font-medium"
                    : "text-ink-muted hover:bg-paper-warm hover:text-ink"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setDonateOpen(true)}
            title="请作者喝杯咖啡"
            className="inline-flex items-center gap-1.5 rounded-full border border-[#e3d7c3] bg-[#faf4ea] px-3 py-1.5 text-xs font-medium text-terracotta transition hover:border-terracotta/50 hover:bg-[#f6ead9]"
          >
            <Coffee className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">请喝咖啡</span>
          </button>
          {user && (user.role === "admin" || user.role === "editor") && (
            <Link
              href="/admin"
              className="rounded-full border border-terracotta/40 bg-terracotta-soft px-3 py-1.5 text-xs font-medium text-terracotta hover:bg-terracotta hover:text-white transition"
            >
              审核台
            </Link>
          )}
          <Link
            href="/me"
            className="rounded-full border border-[#d6ccb8] bg-paper-card px-4 py-1.5 text-xs font-medium text-ink hover:border-forest hover:text-forest transition"
          >
            {user ? user.display_name : "登录 / 我的"}
          </Link>
        </div>
      </div>

      <nav className="flex gap-1 overflow-x-auto border-t border-[#ece4d5] px-4 py-2 md:hidden">
        {NAV_ITEMS.map((item) => {
          const active =
            item.href === "/"
              ? pathname === "/" || pathname.startsWith("/recipes")
              : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`whitespace-nowrap rounded-full px-3 py-1 text-xs ${
                active ? "bg-forest text-paper" : "text-ink-muted"
              }`}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>
      <DonateModal open={donateOpen} onClose={() => setDonateOpen(false)} />
    </header>
  );
}
