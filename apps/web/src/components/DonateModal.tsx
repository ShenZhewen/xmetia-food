"use client";

import { useEffect, useState } from "react";
import { Coffee, Heart, X } from "lucide-react";

interface DonateModalProps {
  open: boolean;
  onClose: () => void;
}

export function DonateModal({ open, onClose }: DonateModalProps) {
  const [channel, setChannel] = useState<"wechat" | "alipay">("wechat");

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/45 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="打赏作者"
      onClick={onClose}
    >
      <div
        className="relative w-full max-w-sm overflow-hidden rounded-3xl border border-[#e5dccb] bg-[#fcfaf5] p-6 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="关闭"
          className="absolute right-4 top-4 flex h-8 w-8 items-center justify-center rounded-full text-ink-muted transition hover:bg-paper-warm hover:text-ink"
        >
          <X className="h-4 w-4" />
        </button>

        {/* Header */}
        <div className="text-center">
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-[#f5ebe0] text-terracotta">
            <Coffee className="h-5 w-5" />
          </div>
          <h2 className="mt-3 font-serif text-xl font-bold text-ink">
            请作者喝杯咖啡
          </h2>
          <p className="mt-1.5 text-xs leading-relaxed text-ink-muted">
            灶见由独立开发者用心维护，无广告免费开放。你的每一份随心赞赏，都会用于服务器与 AI 菜谱质检，谢谢支持！
          </p>
        </div>

        {/* WeChat / Alipay Channel Switcher */}
        <div className="mt-5 flex justify-center">
          <div className="inline-flex rounded-full border border-[#e5dccb] bg-paper-warm p-1 text-xs">
            <button
              type="button"
              onClick={() => setChannel("wechat")}
              className={`rounded-full px-4 py-1.5 font-medium transition ${
                channel === "wechat"
                  ? "bg-[#22a055] text-white shadow-sm"
                  : "text-ink-muted hover:text-ink"
              }`}
            >
              微信支付
            </button>
            <button
              type="button"
              onClick={() => setChannel("alipay")}
              className={`rounded-full px-4 py-1.5 font-medium transition ${
                channel === "alipay"
                  ? "bg-[#1677ff] text-white shadow-sm"
                  : "text-ink-muted hover:text-ink"
              }`}
            >
              支付宝
            </button>
          </div>
        </div>

        {/* Warm Paper Framed QR Code */}
        <div className="mt-4 flex justify-center">
          <div className="w-[248px] overflow-hidden rounded-2xl border border-[#e6decb] bg-white p-2.5 shadow-soft">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={
                channel === "wechat"
                  ? "/images/donate/wechat.jpg"
                  : "/images/donate/alipay.jpg"
              }
              alt={channel === "wechat" ? "微信支付收款码" : "支付宝收款码"}
              className="block h-auto w-full rounded-xl object-contain"
            />
          </div>
        </div>

        <p className="mt-4 flex items-center justify-center gap-1.5 text-center text-[11px] text-ink-muted">
          <Heart className="h-3.5 w-3.5 text-terracotta/80" />
          <span>
            打开{channel === "wechat" ? "微信" : "支付宝"}扫一扫 · 手机端可长按识别
          </span>
        </p>
      </div>
    </div>
  );
}
