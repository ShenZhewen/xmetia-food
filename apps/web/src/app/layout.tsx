import type { Metadata } from "next";
import { SiteHeader } from "@/components/layout/SiteHeader";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "灶见 · AI 菜谱工作台",
    template: "%s · 灶见",
  },
  description:
    "灶见 AI 菜谱工作台：结构化精选菜谱、地域风味地图、DeepSeek 流式智能烹饪助手与互动做菜小游戏。",
  icons: {
    icon: [{ url: "/icon.svg", type: "image/svg+xml" }],
    shortcut: "/icon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN">
      <body className="font-sans antialiased">
        <SiteHeader />
        <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">{children}</main>
        <footer className="mt-16 border-t border-[#e5dccb] py-8 text-center text-xs text-ink-muted">
          <p>灶见 · xmetai-food v2 — 模块化全栈 AI 菜谱工作台</p>
        </footer>
      </body>
    </html>
  );
}
