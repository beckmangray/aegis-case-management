import {
  parseApiErrorPayload,
  parseCaseDetail,
  parsePaginatedCaseList,
  type CaseDetail,
  type CreateCaseRequest,
  type ListCasesParams,
  type PaginatedCaseList,
  type TransitionCaseRequest,
  type UpdateCaseRequest,
} from "@/types/cases";

const CASES_BASE_PATH = "/api/cases/";

/** Structured client error mirroring the backend exception envelope. */
export class ApiClientError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly detail: string;
  readonly fields?: Record<string, string[]>;

  /**
   * @param status - HTTP status code.
   * @param errorCode - Machine-readable `error_code` from the API.
   * @param detail - Human-readable summary safe to show in the UI.
   * @param fields - Optional field-level validation messages.
   */
  constructor(
    status: number,
    errorCode: string,
    detail: string,
    fields?: Record<string, string[]>,
  ) {
    super(detail);
    this.name = "ApiClientError";
    this.status = status;
    this.errorCode = errorCode;
    this.detail = detail;
    this.fields = fields;
  }
}

/**
 * Returns whether `error` represents an intentional `fetch` abort.
 *
 * @param error - Value caught from `fetch` or related APIs.
 */
export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

/**
 * Normalizes caught values into {@link ApiClientError} for UI handling.
 *
 * @param error - Caught rejection or throw value.
 * @param fallbackDetail - Message when the error is not already an {@link ApiClientError}.
 */
export function toApiClientError(error: unknown, fallbackDetail: string): ApiClientError {
  if (error instanceof ApiClientError) {
    return error;
  }
  return new ApiClientError(0, "UNEXPECTED_ERROR", fallbackDetail);
}

interface FetchJsonOptions {
  method: "GET" | "POST" | "PATCH";
  body?: unknown;
  signal?: AbortSignal;
}

async function readResponseJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (text.length === 0) {
    return null;
  }
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

async function fetchJson<T>(
  url: string,
  options: FetchJsonOptions,
  parse: (body: unknown) => T | null,
): Promise<T> {
  const init: RequestInit = {
    method: options.method,
    headers: options.body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  };
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (error) {
    if (isAbortError(error) || options.signal?.aborted === true) {
      if (isAbortError(error)) {
        throw error;
      }
      throw new DOMException("The operation was aborted.", "AbortError");
    }
    throw new ApiClientError(0, "NETWORK_ERROR", "Unable to reach the case API.");
  }
  const body = await readResponseJson(response);
  if (!response.ok) {
    const payload = parseApiErrorPayload(body);
    if (payload !== null) {
      throw new ApiClientError(
        response.status,
        payload.error_code,
        payload.detail,
        payload.fields,
      );
    }
    throw new ApiClientError(
      response.status,
      "UNEXPECTED_ERROR",
      "The server returned an unexpected error.",
    );
  }
  const parsed = parse(body);
  if (parsed === null) {
    throw new ApiClientError(
      response.status,
      "INVALID_RESPONSE",
      "The server returned data in an unexpected format.",
    );
  }
  return parsed;
}

function buildListCasesUrl(params: ListCasesParams): string {
  const search = new URLSearchParams();
  search.set("page", String(params.page));
  search.set("page_size", String(params.page_size));
  if (params.status !== undefined) {
    search.set("status", params.status);
  }
  if (params.priority !== undefined) {
    search.set("priority", params.priority);
  }
  return `${CASES_BASE_PATH}?${search.toString()}`;
}

/**
 * List cases with optional filters and page-number pagination.
 *
 * @param params - Filter and pagination parameters (never uses `next`/`previous` URLs).
 * @param signal - Optional abort signal for canceling an in-flight request.
 * @returns Paginated case summaries.
 * @throws {@link ApiClientError} When the API returns a non-success status.
 */
export function listCases(
  params: ListCasesParams,
  signal?: AbortSignal,
): Promise<PaginatedCaseList> {
  const url = buildListCasesUrl(params);
  return fetchJson(url, { method: "GET", signal }, parsePaginatedCaseList);
}

/**
 * Fetch a single case with workflow metadata and transition history.
 *
 * @param id - Case UUID.
 * @param signal - Optional abort signal for canceling an in-flight request.
 * @returns Full case detail.
 * @throws {@link ApiClientError} When the case is missing or the response is invalid.
 */
export function getCase(id: string, signal?: AbortSignal): Promise<CaseDetail> {
  const url = `${CASES_BASE_PATH}${encodeURIComponent(id)}/`;
  return fetchJson(url, { method: "GET", signal }, parseCaseDetail);
}

/**
 * Create a new case in `DRAFT` status.
 *
 * @param request - Allowlisted create payload.
 * @returns Created case detail (`201`).
 * @throws {@link ApiClientError} On validation or server errors.
 */
export function createCase(request: CreateCaseRequest): Promise<CaseDetail> {
  return fetchJson(CASES_BASE_PATH, { method: "POST", body: request }, parseCaseDetail);
}

/**
 * Update editable metadata on a case (requires matching `expected_version`).
 *
 * @param id - Case UUID.
 * @param request - Changed fields and `expected_version`.
 * @returns Updated case detail.
 * @throws {@link ApiClientError} On version conflict, lock, or validation errors.
 */
export function updateCase(id: string, request: UpdateCaseRequest): Promise<CaseDetail> {
  const url = `${CASES_BASE_PATH}${encodeURIComponent(id)}/`;
  return fetchJson(url, { method: "PATCH", body: request }, parseCaseDetail);
}

/**
 * Apply a workflow transition (requires matching `expected_version`).
 *
 * @param id - Case UUID.
 * @param request - Target status, actor, optional note, and `expected_version`.
 * @returns Updated case detail including new history entry.
 * @throws {@link ApiClientError} On invalid transition, version conflict, or validation.
 */
export function transitionCase(
  id: string,
  request: TransitionCaseRequest,
): Promise<CaseDetail> {
  const url = `${CASES_BASE_PATH}${encodeURIComponent(id)}/transitions/`;
  return fetchJson(url, { method: "POST", body: request }, parseCaseDetail);
}