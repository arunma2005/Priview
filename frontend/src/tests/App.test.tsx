import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../app/App";

describe("Priview M0 Application Shell", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders editorial header, product promise, and non-legal-advice disclaimer", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          status: "ok",
          service: "Priview API",
          version: "0.1.0",
          environment: "development",
          database: "unconfigured",
          supabase_configured: false,
          ai_provider: "none",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<App />);

    expect(screen.getByText("Priview")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /your data\. your rules\./i }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/not legal advice, a legal compliance assessment/i),
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/Online · 0\.1\.0/i)).toBeInTheDocument();
    });
  });

  it("handles offline backend gracefully without requiring Supabase credentials", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Network error"));

    render(<App />);

    await waitFor(() => {
      expect(
        screen.getByText(/Offline \(start backend on :8000\)/i),
      ).toBeInTheDocument();
    });
  });
});
