import type { ReactNode } from "react";
import { Link } from "react-router-dom";

// Frame for public share pages: brand, content, and a gentle sign-up prompt
export default function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh bg-background text-foreground font-sans">
      <div className="app-backdrop fixed inset-0 z-0 pointer-events-none" aria-hidden="true" />
      <div className="relative z-10 mx-auto max-w-3xl px-4 py-6 md:py-10">
        <header className="flex items-center justify-between mb-8">
          <Link to="/" className="flex items-center gap-2.5 text-lg font-semibold tracking-tight">
            <img src="/icon.svg" alt="" width={28} height={28} className="size-7 rounded-lg" />
            Style Matrix
          </Link>
          <Link to="/login" className="text-sm font-medium text-brand hover:text-brand-soft">
            Get your own AI stylist
          </Link>
        </header>
        <main>{children}</main>
      </div>
    </div>
  );
}
