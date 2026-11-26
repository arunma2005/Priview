import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentSubmitPage } from "../features/DocumentSubmitPage";

function mockExtraction(overrides = {}) {
  return {
    extraction: {
      title: null,
      source_type: "txt",
      total_chars: 37,
      total_pages: null,
      sections: [
        {
          section_id: "sec-0001",
          heading: "Privacy Policy",
          page: null,
          start_offset: 0,
          end_offset: 37,
          text: "We collect your name.",
        },
      ],
      plain_text: "Privacy Policy\n\nWe collect your name.",
      warnings: [],
      quality_ok: true,
      ...overrides,
    },
  };
}

describe("DocumentSubmitPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("renders the submit form without broken section anchor links", () => {
    const { container } = render(<DocumentSubmitPage />);
    expect(screen.getByRole("heading", { name: /submit your policy document/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /upload file/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /paste text/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/document or service name/i)).toBeInTheDocument();

    expect(container.querySelector('a[href="#overview"]')).toBeNull();
    expect(container.querySelector('a[href="#workflow"]')).toBeNull();
    expect(container.querySelector('a[href="#status"]')).toBeNull();
  });

  it("switches to paste tab and shows textarea", async () => {
    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    expect(screen.getByPlaceholderText(/paste your privacy policy/i)).toBeInTheDocument();
  });

  it("paste submit button disabled when textarea is empty or whitespace-only", async () => {
    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    const btn = screen.getByRole("button", { name: /extract text/i });
    expect(btn).toBeDisabled();
    await userEvent.type(screen.getByPlaceholderText(/paste your privacy policy/i), "   ");
    expect(btn).toBeDisabled();
  });

  it("shows extraction review after successful paste with optional title", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(mockExtraction({ title: "Acme Cloud" })), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<DocumentSubmitPage />);
    await userEvent.type(screen.getByLabelText(/document or service name/i), "Acme Cloud");
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));

    const textarea = screen.getByPlaceholderText(/paste your privacy policy/i);
    await userEvent.type(textarea, "Privacy Policy — We collect your name and email address.");
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /extraction review/i })).toBeInTheDocument();
    });
    expect(screen.getByText("Acme Cloud")).toBeInTheDocument();
    expect(screen.getByText(/sec-0001 · chars 0–37/i)).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/documents/paste"),
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"title":"Acme Cloud"'),
      }),
    );
  });

  it("allows editing extracted text in review before confirming", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(mockExtraction()), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    await userEvent.type(
      screen.getByPlaceholderText(/paste your privacy policy/i),
      "Privacy Policy — We collect your name.",
    );
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));

    const reviewTextarea = await screen.findByLabelText(/full extracted text/i);
    await userEvent.clear(reviewTextarea);
    await userEvent.type(reviewTextarea, "Edited policy text.");

    expect(screen.getByText(/19 characters/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /confirm extraction/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /extraction confirmed/i })).toBeInTheDocument();
    });
    expect(screen.getByText(/19 characters ready for analysis/i)).toBeInTheDocument();
  });

  it("uploads a file via dropzone and displays review", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(mockExtraction({ source_type: "pdf", total_pages: 2 })), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const { container } = render(<DocumentSubmitPage />);
    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(["dummy pdf"], "policy.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /extraction review/i })).toBeInTheDocument();
    });
    expect(screen.getByText("PDF")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
  });

  it("handles file upload error and lets user return to submit form", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ detail: "File size 12,000,000 bytes exceeds the 10 MB limit." }),
        { status: 413, headers: { "Content-Type": "application/json" } },
      ),
    );

    const { container } = render(<DocumentSubmitPage />);
    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(["oversized"], "huge.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /submission failed/i })).toBeInTheDocument();
    });
    expect(screen.getByText(/exceeds the 10 MB limit/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(screen.getByRole("heading", { name: /submit your policy document/i })).toBeInTheDocument();
  });

  it("shows error message on paste API failure", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "Pasted text cannot be empty" }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    const textarea = screen.getByPlaceholderText(/paste your privacy policy/i);
    await userEvent.type(textarea, "x");
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /submission failed/i })).toBeInTheDocument();
    });
  });

  it("shows extraction warnings for poor quality result", async () => {
    const withWarning = mockExtraction({
      quality_ok: false,
      total_chars: 0,
      plain_text: "",
      sections: [],
      warnings: [
        {
          code: "PASSWORD_PROTECTED_PDF",
          message: "This PDF is password-protected.",
          severity: "error",
        },
      ],
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(withWarning), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    const textarea = screen.getByPlaceholderText(/paste your privacy policy/i);
    await userEvent.type(textarea, "some text that triggers warning");
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));

    await waitFor(() => {
      expect(screen.getByText(/This PDF is password-protected/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /confirm extraction/i })).toBeDisabled();
  });

  it("shows confirmed state after clicking confirm extraction", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(mockExtraction()), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    const textarea = screen.getByPlaceholderText(/paste your privacy policy/i);
    await userEvent.type(textarea, "Privacy Policy — We collect name, email and device info to operate our service.");
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /confirm extraction/i })).toBeInTheDocument(),
    );
    await userEvent.click(screen.getByRole("button", { name: /confirm extraction/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /extraction confirmed/i })).toBeInTheDocument();
    });
  });
});
