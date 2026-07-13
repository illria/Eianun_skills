import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Eianun ReCut · 第17期剪辑草稿",
  description: "本地运行的 YouTube 长视频转抖音可视化剪辑台",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
