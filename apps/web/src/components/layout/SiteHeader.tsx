"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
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
  const [hoverOpen, setHoverOpen] = useState(false);
  const hoverTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  function openHover() {
    if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    setHoverOpen(true);
  }

  function scheduleCloseHover() {
    if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    hoverTimerRef.current = setTimeout(() => setHoverOpen(false), 160);
  }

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
          <div
            className="relative"
            onMouseEnter={openHover}
            onMouseLeave={scheduleCloseHover}
          >
            <button
              type="button"
              onClick={() => {
                setHoverOpen(false);
                setDonateOpen(true);
              }}
              title="请作者喝杯咖啡"
              className="inline-flex items-center gap-1.5 rounded-full border border-[#e3d7c3] bg-[#faf4ea] px-3 py-1.5 text-xs font-medium text-terracotta transition hover:border-terracotta/50 hover:bg-[#f6ead9]"
            >
              <Coffee className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">请喝咖啡</span>
            </button>

            {/* Desktop Hover Popover: instant side-by-side dual QR codes */}
            {hoverOpen && (
              <div className="absolute right-0 top-full z-50 mt-2 hidden w-[368px] rounded-2xl border border-[#e5dccb] bg-[#fcfaf5] p-4 shadow-xl md:block">
                <p className="text-center font-serif text-sm font-bold text-ink">
                  请作者喝杯咖啡 ☕
                </p>
                <p className="mt-0.5 text-center text-[11px] text-ink-muted">
                  无广告免费开放，感谢支持服务器与 AI 质检
                </p>
                <div className="mt-3 grid grid-cols-2 gap-3">
                  <div className="flex flex-col items-center rounded-xl border border-[#e6decb] bg-white p-2">
                    <span className="mb-1.5 text-[11px] font-semibold text-[#1b8a48]">
                      微信支付
                    </span>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src="/images/donate/wechat.jpg"
                      alt="微信支付收款码"
                      className="block h-auto w-full rounded-lg object-contain"
                    />
                  </div>
                  <div className="flex flex-col items-center rounded-xl border border-[#e6decb] bg-white p-2">
                    <span className="mb-1.5 text-[11px] font-semibold text-[#1677ff]">
                      支付宝
                    </span>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src="/images/donate/alipay.jpg"
                      alt="支付宝收款码"
                      className="block h-auto w-full rounded-lg object-contain"
                    />
                  </div>
                </div>
              </div>
            )}
          </div>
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
