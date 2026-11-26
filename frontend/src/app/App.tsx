import { useEffect, useState } from "react";
import { Layout } from "../components/Layout";
import { fetchHealth, HealthResponse } from "../lib/api";
import { env } from "../lib/env";

type ConnectionState =
  | { kind: "loading" }
  | { kind: "ready"; data: HealthResponse }
  | { kind: "offline"; message: string };

const OVERVIEW_NAV = [
  { label: "Overview", href: "#overview" },
  { label: "How it works", href: "#workflow" },
  { label: "System status", href: "#status" },
];

export function App() {
  const [apiState, setApiState] = useState<ConnectionState>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();

    fetchHealth(controller.signal)
      .then((data) => {
        setApiState({ kind: "ready", data });
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        setApiState({
          kind: "offline",
          message:
            error instanceof Error ? error.message : "Backend API unreachable",
        });
      });

    return () => controller.abort();
  }, []);

  return (
    <Layout navItems={OVERVIEW_NAV} brandHref="#overview">
      <section id="overview" className="grid gap-8 lg:grid-cols-12 lg:items-start">
        <div className="lg:col-span-7">
          <p className="text-xs font-semibold uppercase tracking-widest text-terracotta">
            Understand before you agree
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
            Your data. Your rules.
          </h1>
          <p className="mt-4 max-w-xl text-base leading-relaxed text-ink/85">
            Privacy policies shouldn&apos;t feel like a puzzle. Priview is built to
            turn dense agreements into evidence-backed findings, transparent
            scores, and clear comparisons against your personal privacy
            preferences.
          </p>
        </div>

        <aside className="rounded-lg border border-borderWarm bg-blush/60 p-6 lg:col-span-5">
          <h2 className="text-lg font-semibold text-ink">
            A clearer view of the fine print
          </h2>
          <ul className="mt-3 space-y-2 text-sm text-ink/85">
            <li>• What data is collected and why</li>
            <li>• Who may receive it, backed by source clauses</li>
            <li>• How practices align with your preferences</li>
          </ul>
        </aside>
      </section>

      <section
        id="workflow"
        className="mt-12 border-t border-borderWarm pt-10"
        aria-labelledby="workflow-heading"
      >
        <h2 id="workflow-heading" className="text-sm font-semibold uppercase tracking-wider text-taupe">
          Planned Workflow (M1+)
        </h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          <div className="rounded-lg border border-borderWarm bg-surface p-5">
            <p className="text-xs font-semibold text-terracotta">01 · Extract</p>
            <p className="mt-1.5 text-sm font-medium text-ink">
              Submit policy text or document
            </p>
            <p className="mt-1 text-xs leading-relaxed text-taupe">
              Inspect extraction quality and preserve section/page locations for
              citations.
            </p>
          </div>
          <div className="rounded-lg border border-borderWarm bg-surface p-5">
            <p className="text-xs font-semibold text-terracotta">02 · Personalise</p>
            <p className="mt-1.5 text-sm font-medium text-ink">
              Answer up to five preference questions
            </p>
            <p className="mt-1 text-xs leading-relaxed text-taupe">
              Skip or mark unsure anytime—unknown is never treated as consent.
            </p>
          </div>
          <div className="rounded-lg border border-borderWarm bg-surface p-5">
            <p className="text-xs font-semibold text-terracotta">03 · Inspect</p>
            <p className="mt-1.5 text-sm font-medium text-ink">
              Review scores, findings &amp; evidence
            </p>
            <p className="mt-1 text-xs leading-relaxed text-taupe">
              Explore data flows and ask grounded questions with exact clause
              references.
            </p>
          </div>
        </div>
      </section>

      <section
        id="status"
        className="mt-12 border-t border-borderWarm pt-10"
        aria-labelledby="status-heading"
      >
        <h2 id="status-heading" className="text-sm font-semibold uppercase tracking-wider text-taupe">
          Foundation Status (M0)
        </h2>
        <div className="mt-4 rounded-lg border border-borderWarm bg-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm font-medium text-ink">Backend API Health</p>
              <p className="text-xs text-taupe">Endpoint: {env.apiBaseUrl}/health</p>
            </div>

            {apiState.kind === "loading" && (
              <span className="rounded border border-borderWarm bg-canvas px-2.5 py-1 text-xs font-medium text-taupe">
                Checking…
              </span>
            )}
            {apiState.kind === "ready" && (
              <span className="rounded border border-borderWarm bg-canvas px-2.5 py-1 text-xs font-medium text-ink">
                Online · {apiState.data.version}
              </span>
            )}
            {apiState.kind === "offline" && (
              <span className="rounded border border-borderWarm bg-canvas px-2.5 py-1 text-xs font-medium text-terracotta">
                Offline (start backend on :8000)
              </span>
            )}
          </div>

          {apiState.kind === "ready" && (
            <dl className="mt-4 grid gap-3 border-t border-borderWarm pt-4 text-xs sm:grid-cols-3">
              <div>
                <dt className="text-taupe">Database</dt>
                <dd className="mt-0.5 font-medium text-ink">{apiState.data.database}</dd>
              </div>
              <div>
                <dt className="text-taupe">Supabase Auth/Storage</dt>
                <dd className="mt-0.5 font-medium text-ink">
                  {apiState.data.supabase_configured ? "Configured" : "Local mode (unconfigured)"}
                </dd>
              </div>
              <div>
                <dt className="text-taupe">AI Provider</dt>
                <dd className="mt-0.5 font-medium text-ink">{apiState.data.ai_provider}</dd>
              </div>
            </dl>
          )}
        </div>
      </section>
    </Layout>
  );
}

export default App;
