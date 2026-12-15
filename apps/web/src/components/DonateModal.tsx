"use client";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Coffee, Heart, X } from "lucide-react";

interface DonateModalProps {
  open: boolean;
  onClose: () => void;
}

export function DonateModal({ open, onClose }: DonateModalProps) {
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  if (!open || !mounted) return null;

  return createPortal(
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-ink/45 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="打赏作者"
      onClick={onClose}
    >
      <div
        className="relative max-h-[88vh] w-full max-w-lg overflow-y-auto rounded-3xl border border-[#e5dccb] bg-[#fcfaf5] p-6 shadow-2xl"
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
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-2xl bg-[#f5ebe0] text-terracotta">
            <Coffee className="h-5 w-5" />
          </div>
          <h2 className="mt-2.5 font-serif text-xl font-bold text-ink">
            请作者喝杯咖啡
          </h2>
          <p className="mt-1 text-xs leading-relaxed text-ink-muted">
            灶见由独立开发者用心维护，无广告免费开放。你的每一份随心赞赏，都会用于服务器与 AI 菜谱质检，谢谢支持！
          </p>
        </div>

        {/* Dual QR Codes: side-by-side on desktop, stacked large on mobile for effortless long-press scan */}
        <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="flex flex-col items-center rounded-2xl border border-[#e6decb] bg-white p-3 shadow-soft">
            <span className="mb-2 rounded-full bg-[#22a055]/10 px-3 py-0.5 text-xs font-semibold text-[#1b8a48]">
              微信支付
            </span>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/images/donate/wechat.jpg"
              alt="微信支付收款码"
              className="block h-auto w-full max-w-[200px] rounded-xl object-contain"
            />
          </div>

          <div className="flex flex-col items-center rounded-2xl border border-[#e6decb] bg-white p-3 shadow-soft">
            <span className="mb-2 rounded-full bg-[#1677ff]/10 px-3 py-0.5 text-xs font-semibold text-[#1677ff]">
              支付宝
            </span>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/images/donate/alipay.jpg"
              alt="支付宝收款码"
              className="block h-auto w-full max-w-[200px] rounded-xl object-contain"
            />
          </div>
        </div>

        <p className="mt-4 flex items-center justify-center gap-1.5 text-center text-[11px] text-ink-muted">
          <Heart className="h-3.5 w-3.5 text-terracotta/80" />
          <span>微信 / 支付宝扫一扫 · 手机端可长按图片识别</span>
        </p>
      </div>
    </div>,
    document.body,
  );
}
