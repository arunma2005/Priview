import { MouseEvent, ReactNode } from "react";

export interface NavItem {
  label: string;
  href: string;
}

interface LayoutProps {
  children: ReactNode;
  navItems?: NavItem[];
  brandHref?: string;
  onBrandClick?: (event: MouseEvent<HTMLAnchorElement>) => void;
  headerAction?: ReactNode;
}

export function Layout({
  children,
  navItems = [],
  brandHref = "/",
  onBrandClick,
  headerAction,
}: LayoutProps) {
  return (
    <div className="min-h-screen flex flex-col bg-canvas text-ink">
      <header className="border-b border-borderWarm bg-surface/80 backdrop-blur-sm">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-4 sm:px-6">
          <a
            href={brandHref}
            onClick={(e) => {
              if (onBrandClick) {
                e.preventDefault();
                onBrandClick(e);
              }
            }}
            className="inline-flex items-center gap-2.5 text-sm font-semibold tracking-tight text-ink"
          >
            <span
              aria-hidden="true"
              className="h-3 w-3 rounded-full bg-terracotta"
            />
            <span>Priview</span>
            <span className="hidden text-xs font-normal text-taupe sm:inline">
              · Your Data, Your Rules
            </span>
          </a>

          <div className="flex items-center gap-4">
            {navItems.length > 0 && (
              <nav aria-label="Primary navigation" className="flex items-center gap-5">
                {navItems.map((item) => (
                  <a
                    key={item.href}
                    href={item.href}
                    className="text-xs font-medium text-taupe transition-colors hover:text-ink sm:text-sm"
                  >
                    {item.label}
                  </a>
                ))}
              </nav>
            )}
            {headerAction}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-10 sm:px-6 sm:py-14">
        {children}
      </main>

      <footer className="border-t border-borderWarm bg-surface/60">
        <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6">
          <p className="text-xs leading-relaxed text-taupe">
            Priview provides an informational explanation of submitted documents.
            It is not legal advice, a legal compliance assessment, or a guarantee
            of a service&apos;s real-world practices.
          </p>
        </div>
      </footer>
    </div>
  );
}
