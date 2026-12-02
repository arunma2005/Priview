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

function mockAnalysisResponse(overrides: {
  extraction?: Record<string, unknown>;
  analysis?: Record<string, unknown>;
} = {}) {
  const baseExtraction = mockExtraction({
    title: "Acme Cloud",
    plain_text: "Privacy Policy\n\nWe collect your name.",
    ...overrides.extraction,
  }).extraction;

  return {
    extraction: baseExtraction,
    analysis: {
      document_title: baseExtraction.title ?? null,
      summary: "Collects user name during registration.",
      findings: [
        {
          finding_id: "find-0001",
          category: "data_collection",
          title: "Name collected",
          summary: "Collects your name.",
          disclosure_status: "disclosed",
          evidence: [
            {
              quote: "We collect your name.",
              start_offset: 16,
              end_offset: 37,
              section_id: "sec-0001",
              heading: "Privacy Policy",
              page: null,
              occurrence_index: 0,
            },
          ],
          uncertainty_note: null,
        },
      ],
      missing_disclosures: [],
      warnings: [],
      ...overrides.analysis,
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

  it("routes edited text to /analysis/paste and preserves edits when returning to review", async () => {
    const editedContent = "Edited policy text with email collection.";
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(mockExtraction({ title: "Acme Cloud" })), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify(
            mockAnalysisResponse({
              extraction: {
                title: "Acme Cloud",
                source_type: "paste",
                total_chars: editedContent.length,
                plain_text: editedContent,
                sections: [
                  {
                    section_id: "sec-0001",
                    heading: null,
                    page: null,
                    start_offset: 0,
                    end_offset: editedContent.length,
                    text: editedContent,
                  },
                ],
              },
              analysis: {
                document_title: "Acme Cloud",
                summary: "Analysed edited text.",
                findings: [],
                missing_disclosures: [],
                warnings: [],
              },
            }),
          ),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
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
    await userEvent.type(reviewTextarea, editedContent);

    await userEvent.click(screen.getByRole("button", { name: /confirm extraction/i }));

    await waitFor(() => {
      expect(screen.getByText("Analysed edited text.")).toBeInTheDocument();
    });

    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/analysis/paste"),
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ text: editedContent, title: "Acme Cloud" }),
      }),
    );
    expect(fetchSpy).toHaveBeenLastCalledWith(
      expect.stringContaining("/analysis/score"),
      expect.objectContaining({ method: "POST" }),
    );

    // Return to extraction review and verify edited text was preserved
    await userEvent.click(screen.getByRole("button", { name: /back to extraction review/i }));
    expect(await screen.findByLabelText(/full extracted text/i)).toHaveValue(editedContent);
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

  it("routes unedited extraction to /analysis/analyze and shows analysis results", async () => {
    const extracted = mockExtraction({
      title: "Acme Cloud",
      source_type: "pdf",
      total_pages: 2,
    });
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(extracted), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify(
            mockAnalysisResponse({
              extraction: extracted.extraction,
            }),
          ),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    const textarea = screen.getByPlaceholderText(/paste your privacy policy/i);
    await userEvent.type(textarea, "Privacy Policy — We collect name, email and device info.");
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /confirm extraction/i })).toBeInTheDocument(),
    );
    await userEvent.click(screen.getByRole("button", { name: /confirm extraction/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /verified findings/i })).toBeInTheDocument();
    });
    expect(screen.getByText("Name collected")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/analysis/analyze"),
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ extraction: extracted.extraction }),
      }),
    );
    expect(fetchSpy).toHaveBeenLastCalledWith(
      expect.stringContaining("/analysis/score"),
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("handles analysis API errors (503/502/413/422), preserves text, and allows retry without re-uploading", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(mockExtraction({ title: "Acme Cloud" })), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ detail: "No AI provider is enabled. Set AI_PROVIDER=gemini." }),
          { status: 503, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(mockAnalysisResponse()), {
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

    const reviewBox = await screen.findByLabelText(/full extracted text/i);
    await userEvent.clear(reviewBox);
    await userEvent.type(reviewBox, "Preserved edited policy text.");

    await userEvent.click(screen.getByRole("button", { name: /confirm extraction/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /analysis failed/i })).toBeInTheDocument();
    });
    expect(screen.getByText(/No AI provider is enabled/i)).toBeInTheDocument();

    // Retry directly without re-uploading
    await userEvent.click(screen.getByRole("button", { name: /retry analysis/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /verified findings/i })).toBeInTheDocument();
    });
    // 1: /documents/paste, 2: /analysis/paste (503), 3: /analysis/paste (200), 4: /analysis/score
    expect(fetchSpy).toHaveBeenCalledTimes(4);

    // Back to review still has the edited text preserved
    await userEvent.click(screen.getByRole("button", { name: /back to extraction review/i }));
    expect(await screen.findByLabelText(/full extracted text/i)).toHaveValue(
      "Preserved edited policy text.",
    );
  });

  it.each([
    [422, "Cannot analyse document because extracted text is empty."],
    [413, "Document length exceeds the supported analysis limit."],
    [502, "AI analysis provider error: Gemini request timed out after 60s."],
  ])("handles HTTP %i during analysis and lets user return to extraction review", async (statusCode, detail) => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(mockExtraction()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail }), {
          status: statusCode,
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

    await userEvent.click(await screen.findByRole("button", { name: /confirm extraction/i }));

    expect(await screen.findByRole("heading", { name: /analysis failed/i })).toBeInTheDocument();
    expect(screen.getByText(detail)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /back to extraction review/i }));
    expect(await screen.findByLabelText(/full extracted text/i)).toHaveValue(
      "Privacy Policy\n\nWe collect your name.",
    );
  });

  it("supports cancelling an in-flight analysis and returns to review with edits intact", async () => {
    let capturedSignal: AbortSignal | undefined;
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(mockExtraction()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockImplementationOnce((_url, init) => {
        capturedSignal = init?.signal ?? undefined;
        return new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        });
      });

    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    await userEvent.type(
      screen.getByPlaceholderText(/paste your privacy policy/i),
      "Privacy Policy — We collect your name.",
    );
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));

    const reviewTextarea = await screen.findByLabelText(/full extracted text/i);
    await userEvent.clear(reviewTextarea);
    await userEvent.type(reviewTextarea, "Keep this text on cancel.");

    await userEvent.click(screen.getByRole("button", { name: /confirm extraction/i }));

    expect(
      await screen.findByText(/analysing policy against verified source text/i),
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /cancel & return to review/i }));

    expect(capturedSignal?.aborted).toBe(true);
    expect(await screen.findByLabelText(/full extracted text/i)).toHaveValue(
      "Keep this text on cancel.",
    );
  });
});
