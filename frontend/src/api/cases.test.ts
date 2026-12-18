import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiClientError,
  createCase,
  getCase,
  isAbortError,
  listCases,
  toApiClientError,
  transitionCase,
  updateCase,
} from "@/api/cases";
import type { CaseDetail } from "@/types/cases";

const sampleCaseDetail: CaseDetail = {
  id: "11111111-1111-1111-1111-111111111111",
  case_number: "CASE-000001",
  patient_ref: "SYNTH-PAT-001",
  title: "Test case",
  summary: "",
  priority: "MEDIUM",
  status: "DRAFT",
  version: 1,
  created_by: "clinician.a",
  assigned_to: "",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  is_editable: true,
  allowed_next_statuses: ["IN_REVIEW"],
  transitions: [],
};

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("listCases", () => {
  it("encodes filters and pagination query params and omits empty filters", async () => {
    const emptyPage = {
      count: 0,
      page: 1,
      page_size: 20,
      total_pages: 1,
      next: null,
      previous: null,
      results: [],
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(
          {
            count: 0,
            page: 2,
            page_size: 10,
            total_pages: 1,
            next: null,
            previous: "/api/cases/?page=1",
            results: [],
          },
          200,
        ),
      )
      .mockResolvedValueOnce(jsonResponse(emptyPage, 200));
    vi.stubGlobal("fetch", fetchMock);

    await listCases({
      status: "DRAFT",
      priority: "HIGH",
      page: 2,
      page_size: 10,
    });

    const calledUrl = fetchMock.mock.calls[0]?.[0];
    expect(calledUrl).toBe("/api/cases/?page=2&page_size=10&status=DRAFT&priority=HIGH");

    await listCases({ page: 1, page_size: 20 });
    expect(fetchMock.mock.calls[1]?.[0]).toBe("/api/cases/?page=1&page_size=20");
  });
});

describe("createCase", () => {
  it("POSTs allowlisted payload and returns CaseDetail", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(sampleCaseDetail, 201));
    vi.stubGlobal("fetch", fetchMock);

    const result = await createCase({
      patient_ref: "SYNTH-PAT-001",
      title: "Test case",
      created_by: "clinician.a",
      priority: "MEDIUM",
    });

    expect(result.case_number).toBe("CASE-000001");
    expect(fetchMock).toHaveBeenCalledWith("/api/cases/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        patient_ref: "SYNTH-PAT-001",
        title: "Test case",
        created_by: "clinician.a",
        priority: "MEDIUM",
      }),
    });
  });
});

describe("updateCase", () => {
  it("PATCHes changed fields with expected_version", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ...sampleCaseDetail, version: 2 }, 200));
    vi.stubGlobal("fetch", fetchMock);

    await updateCase(sampleCaseDetail.id, {
      title: "Updated title",
      expected_version: 1,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      `/api/cases/${sampleCaseDetail.id}/`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: "Updated title", expected_version: 1 }),
      },
    );
  });
});

describe("transitionCase", () => {
  it("POSTs to transitions URL with expected_version", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(
        {
          ...sampleCaseDetail,
          status: "IN_REVIEW",
          version: 2,
        },
        200,
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await transitionCase(sampleCaseDetail.id, {
      to_status: "IN_REVIEW",
      actor: "reviewer.b",
      note: "",
      expected_version: 1,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      `/api/cases/${sampleCaseDetail.id}/transitions/`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          to_status: "IN_REVIEW",
          actor: "reviewer.b",
          note: "",
          expected_version: 1,
        }),
      },
    );
  });
});

describe("ApiClientError parsing", () => {
  it("parses 400 VALIDATION_ERROR with fields", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error_code: "VALIDATION_ERROR",
            detail: "Invalid input.",
            fields: { title: ["This field is required."] },
          },
          400,
        ),
      ),
    );

    await expect(listCases({ page: 1, page_size: 20 })).rejects.toMatchObject({
      status: 400,
      errorCode: "VALIDATION_ERROR",
      detail: "Invalid input.",
      fields: { title: ["This field is required."] },
    } satisfies Partial<ApiClientError>);
  });

  it("parses 409 VERSION_CONFLICT", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error_code: "VERSION_CONFLICT",
            detail: "Version mismatch.",
          },
          409,
        ),
      ),
    );

    await expect(
      updateCase(sampleCaseDetail.id, { expected_version: 99 }),
    ).rejects.toMatchObject({
      status: 409,
      errorCode: "VERSION_CONFLICT",
      detail: "Version mismatch.",
    });
  });

  it("parses 409 INVALID_TRANSITION", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error_code: "INVALID_TRANSITION",
            detail: "Transition not allowed.",
          },
          409,
        ),
      ),
    );

    await expect(
      transitionCase(sampleCaseDetail.id, {
        to_status: "COMPLETED",
        actor: "a",
        expected_version: 1,
      }),
    ).rejects.toMatchObject({
      errorCode: "INVALID_TRANSITION",
    });
  });

  it("falls back when response is not JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("upstream error", { status: 502 })),
    );

    try {
      await listCases({ page: 1, page_size: 20 });
      expect.fail("expected throw");
    } catch (error) {
      expect(error).toBeInstanceOf(ApiClientError);
      if (error instanceof ApiClientError) {
        expect(error.status).toBe(502);
        expect(error.errorCode).toBe("UNEXPECTED_ERROR");
      }
    }
  });

  it("maps network failures to NETWORK_ERROR", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));

    await expect(getCase(sampleCaseDetail.id)).rejects.toMatchObject({
      status: 0,
      errorCode: "NETWORK_ERROR",
    });
  });
});

describe("isAbortError", () => {
  it("returns true only for AbortError DOMExceptions", () => {
    expect(isAbortError(new DOMException("aborted", "AbortError"))).toBe(true);
    expect(isAbortError(new DOMException("other", "NetworkError"))).toBe(false);
    expect(isAbortError(new Error("offline"))).toBe(false);
    expect(isAbortError(null)).toBe(false);
  });
});

describe("toApiClientError", () => {
  it("returns the same ApiClientError instance when already structured", () => {
    const existing = new ApiClientError(409, "VERSION_CONFLICT", "Version mismatch.");
    expect(toApiClientError(existing, "Fallback.")).toBe(existing);
  });

  it("wraps unexpected values with UNEXPECTED_ERROR and the fallback detail", () => {
    const wrapped = toApiClientError(new TypeError("boom"), "Something went wrong.");
    expect(wrapped).toBeInstanceOf(ApiClientError);
    expect(wrapped.status).toBe(0);
    expect(wrapped.errorCode).toBe("UNEXPECTED_ERROR");
    expect(wrapped.detail).toBe("Something went wrong.");
  });
});

describe("AbortSignal handling", () => {
  it("passes signal into listCases fetch init", async () => {
    const controller = new AbortController();
    const abortError = new DOMException("The operation was aborted.", "AbortError");
    const fetchMock = vi.fn().mockRejectedValue(abortError);
    vi.stubGlobal("fetch", fetchMock);

    await expect(listCases({ page: 1, page_size: 20 }, controller.signal)).rejects.toBe(abortError);

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit | undefined;
    expect(init?.signal).toBe(controller.signal);
  });

  it("passes signal into getCase fetch init and re-throws AbortError", async () => {
    const controller = new AbortController();
    const abortError = new DOMException("The operation was aborted.", "AbortError");
    const fetchMock = vi.fn().mockRejectedValue(abortError);
    vi.stubGlobal("fetch", fetchMock);

    await expect(getCase(sampleCaseDetail.id, controller.signal)).rejects.toBe(abortError);

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit | undefined;
    expect(init?.signal).toBe(controller.signal);
  });
});