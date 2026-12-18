/** Clinical case workflow status values from the API contract. */
export type CaseStatus =
  | "DRAFT"
  | "IN_REVIEW"
  | "REJECTED"
  | "APPROVED"
  | "COMPLETED";

/** Case urgency tier from the API contract. */
export type CasePriority = "LOW" | "MEDIUM" | "HIGH";

/** Every workflow status value, for filters and validation. */
export const CASE_STATUSES: readonly CaseStatus[] = [
  "DRAFT",
  "IN_REVIEW",
  "REJECTED",
  "APPROVED",
  "COMPLETED",
] as const;

/** Every priority value, for filters and validation. */
export const CASE_PRIORITIES: readonly CasePriority[] = [
  "LOW",
  "MEDIUM",
  "HIGH",
] as const;

/** Default page size when listing cases. */
export const DEFAULT_PAGE_SIZE = 20;

/** Summary row returned in paginated list endpoints. */
export interface CaseSummary {
  id: string;
  case_number: string;
  patient_ref: string;
  title: string;
  summary: string;
  priority: CasePriority;
  status: CaseStatus;
  version: number;
  created_by: string;
  assigned_to: string;
  created_at: string;
  updated_at: string;
}

/** Immutable workflow history entry on a case. */
export interface CaseTransition {
  id: string;
  sequence: number;
  from_status: CaseStatus | null;
  to_status: CaseStatus;
  actor: string;
  note: string;
  created_at: string;
}

/** Full case record including workflow metadata and history. */
export interface CaseDetail extends CaseSummary {
  is_editable: boolean;
  allowed_next_statuses: CaseStatus[];
  transitions: CaseTransition[];
}

/** Paginated list envelope for `GET /api/cases/`. */
export interface PaginatedCaseList {
  count: number;
  page: number;
  page_size: number;
  total_pages: number;
  next: string | null;
  previous: string | null;
  results: CaseSummary[];
}

/** Normalized API error body from the backend exception handler. */
export interface ApiErrorPayload {
  error_code: string;
  detail: string;
  fields?: Record<string, string[]>;
}

/** Payload for `POST /api/cases/`. */
export interface CreateCaseRequest {
  patient_ref: string;
  title: string;
  created_by: string;
  summary?: string;
  priority?: CasePriority;
  assigned_to?: string;
}

/** Payload for `PATCH /api/cases/{id}/` (only changed fields plus version). */
export interface UpdateCaseRequest {
  title?: string;
  summary?: string;
  priority?: CasePriority;
  assigned_to?: string;
  expected_version: number;
}

/** Payload for `POST /api/cases/{id}/transitions/`. */
export interface TransitionCaseRequest {
  to_status: CaseStatus;
  actor: string;
  note?: string;
  expected_version: number;
}

/** Query parameters for `GET /api/cases/`. */
export interface ListCasesParams {
  status?: CaseStatus;
  priority?: CasePriority;
  page: number;
  page_size: number;
}

/**
 * Human-readable label for a case status badge or filter option.
 *
 * @param status - Workflow status value.
 * @returns Display label.
 */
export function caseStatusLabel(status: CaseStatus): string {
  switch (status) {
    case "DRAFT":
      return "Draft";
    case "IN_REVIEW":
      return "In Review";
    case "REJECTED":
      return "Rejected";
    case "APPROVED":
      return "Approved";
    case "COMPLETED":
      return "Completed";
    default: {
      const exhaustiveCheck: never = status;
      return exhaustiveCheck;
    }
  }
}

/**
 * Human-readable label for a case priority badge or filter option.
 *
 * @param priority - Priority value.
 * @returns Display label.
 */
export function casePriorityLabel(priority: CasePriority): string {
  switch (priority) {
    case "LOW":
      return "Low";
    case "MEDIUM":
      return "Medium";
    case "HIGH":
      return "High";
    default: {
      const exhaustiveCheck: never = priority;
      return exhaustiveCheck;
    }
  }
}

/**
 * Action button label for transitioning to the given target status.
 *
 * @param toStatus - Target workflow status from `allowed_next_statuses`.
 * @param currentStatus - Present workflow status (used only for display wording).
 * @returns Button label.
 */
export function transitionActionLabel(
  toStatus: CaseStatus,
  currentStatus?: CaseStatus,
): string {
  switch (toStatus) {
    case "IN_REVIEW":
      return currentStatus === "REJECTED"
        ? "Resubmit for Review"
        : "Submit for Review";
    case "REJECTED":
      return "Reject";
    case "APPROVED":
      return "Approve";
    case "COMPLETED":
      return "Mark Completed";
    case "DRAFT":
      return "Return to Draft";
    default: {
      const exhaustiveCheck: never = toStatus;
      return exhaustiveCheck;
    }
  }
}

/**
 * Narrow an unknown string to {@link CaseStatus} when it matches the contract.
 *
 * @param value - Raw string from query or JSON.
 * @returns Whether `value` is a valid {@link CaseStatus}.
 */
export function isCaseStatus(value: string): value is CaseStatus {
  return (CASE_STATUSES as readonly string[]).includes(value);
}

/**
 * Narrow an unknown string to {@link CasePriority} when it matches the contract.
 *
 * @param value - Raw string from query or JSON.
 * @returns Whether `value` is a valid {@link CasePriority}.
 */
export function isCasePriority(value: string): value is CasePriority {
  return (CASE_PRIORITIES as readonly string[]).includes(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readString(record: Record<string, unknown>, key: string): string | null {
  const raw = record[key];
  return typeof raw === "string" ? raw : null;
}

function readNumber(record: Record<string, unknown>, key: string): number | null {
  const raw = record[key];
  return typeof raw === "number" && Number.isFinite(raw) ? raw : null;
}

function readBoolean(record: Record<string, unknown>, key: string): boolean | null {
  const raw = record[key];
  return typeof raw === "boolean" ? raw : null;
}

function parseCaseStatusField(
  record: Record<string, unknown>,
  key: string,
): CaseStatus | null {
  const raw = record[key];
  return typeof raw === "string" && isCaseStatus(raw) ? raw : null;
}

function parseCasePriorityField(
  record: Record<string, unknown>,
  key: string,
): CasePriority | null {
  const raw = record[key];
  return typeof raw === "string" && isCasePriority(raw) ? raw : null;
}

/**
 * Parse and validate an API error payload from JSON.
 *
 * @param body - Parsed JSON body.
 * @returns Normalized error payload, or `null` when the shape is invalid.
 */
export function parseApiErrorPayload(body: unknown): ApiErrorPayload | null {
  if (!isRecord(body)) {
    return null;
  }
  const errorCode = readString(body, "error_code");
  const detail = readString(body, "detail");
  if (errorCode === null || detail === null) {
    return null;
  }
  const fieldsRaw = body.fields;
  if (fieldsRaw === undefined) {
    return { error_code: errorCode, detail };
  }
  if (!isRecord(fieldsRaw)) {
    return null;
  }
  const fields: Record<string, string[]> = {};
  for (const [fieldName, messages] of Object.entries(fieldsRaw)) {
    if (!Array.isArray(messages) || !messages.every((m) => typeof m === "string")) {
      return null;
    }
    fields[fieldName] = messages;
  }
  return { error_code: errorCode, detail, fields };
}

function parseCaseTransition(value: unknown): CaseTransition | null {
  if (!isRecord(value)) {
    return null;
  }
  const id = readString(value, "id");
  const sequence = readNumber(value, "sequence");
  const toStatus = parseCaseStatusField(value, "to_status");
  const actor = readString(value, "actor");
  const note = readString(value, "note");
  const createdAt = readString(value, "created_at");
  if (
    id === null ||
    sequence === null ||
    toStatus === null ||
    actor === null ||
    note === null ||
    createdAt === null
  ) {
    return null;
  }
  const fromRaw = value.from_status;
  let fromStatus: CaseStatus | null = null;
  if (fromRaw !== null) {
    if (typeof fromRaw !== "string" || !isCaseStatus(fromRaw)) {
      return null;
    }
    fromStatus = fromRaw;
  }
  return {
    id,
    sequence,
    from_status: fromStatus,
    to_status: toStatus,
    actor,
    note,
    created_at: createdAt,
  };
}

/**
 * Parse and validate a {@link CaseSummary} from JSON.
 *
 * @param body - Parsed JSON body.
 * @returns Case summary, or `null` when the shape is invalid.
 */
export function parseCaseSummary(body: unknown): CaseSummary | null {
  if (!isRecord(body)) {
    return null;
  }
  const id = readString(body, "id");
  const caseNumber = readString(body, "case_number");
  const patientRef = readString(body, "patient_ref");
  const title = readString(body, "title");
  const summary = readString(body, "summary");
  const priority = parseCasePriorityField(body, "priority");
  const status = parseCaseStatusField(body, "status");
  const version = readNumber(body, "version");
  const createdBy = readString(body, "created_by");
  const assignedTo = readString(body, "assigned_to");
  const createdAt = readString(body, "created_at");
  const updatedAt = readString(body, "updated_at");
  if (
    id === null ||
    caseNumber === null ||
    patientRef === null ||
    title === null ||
    summary === null ||
    priority === null ||
    status === null ||
    version === null ||
    createdBy === null ||
    assignedTo === null ||
    createdAt === null ||
    updatedAt === null
  ) {
    return null;
  }
  return {
    id,
    case_number: caseNumber,
    patient_ref: patientRef,
    title,
    summary,
    priority,
    status,
    version,
    created_by: createdBy,
    assigned_to: assignedTo,
    created_at: createdAt,
    updated_at: updatedAt,
  };
}

/**
 * Parse and validate a {@link CaseDetail} from JSON.
 *
 * @param body - Parsed JSON body.
 * @returns Case detail, or `null` when the shape is invalid.
 */
export function parseCaseDetail(body: unknown): CaseDetail | null {
  const summary = parseCaseSummary(body);
  if (summary === null || !isRecord(body)) {
    return null;
  }
  const isEditable = readBoolean(body, "is_editable");
  const allowedRaw = body.allowed_next_statuses;
  if (isEditable === null || !Array.isArray(allowedRaw)) {
    return null;
  }
  const allowedNext: CaseStatus[] = [];
  for (const item of allowedRaw) {
    if (typeof item !== "string" || !isCaseStatus(item)) {
      return null;
    }
    allowedNext.push(item);
  }
  const transitionsRaw = body.transitions;
  if (!Array.isArray(transitionsRaw)) {
    return null;
  }
  const transitions: CaseTransition[] = [];
  for (const item of transitionsRaw) {
    const transition = parseCaseTransition(item);
    if (transition === null) {
      return null;
    }
    transitions.push(transition);
  }
  return {
    ...summary,
    is_editable: isEditable,
    allowed_next_statuses: allowedNext,
    transitions,
  };
}

/**
 * Parse and validate a {@link PaginatedCaseList} from JSON.
 *
 * @param body - Parsed JSON body.
 * @returns Paginated list, or `null` when the shape is invalid.
 */
export function parsePaginatedCaseList(body: unknown): PaginatedCaseList | null {
  if (!isRecord(body)) {
    return null;
  }
  const count = readNumber(body, "count");
  const page = readNumber(body, "page");
  const pageSize = readNumber(body, "page_size");
  const totalPages = readNumber(body, "total_pages");
  const nextRaw = body.next;
  const previousRaw = body.previous;
  const resultsRaw = body.results;
  if (
    count === null ||
    page === null ||
    pageSize === null ||
    totalPages === null ||
    !Array.isArray(resultsRaw)
  ) {
    return null;
  }
  const next =
    nextRaw === null ? null : typeof nextRaw === "string" ? nextRaw : null;
  const previous =
    previousRaw === null
      ? null
      : typeof previousRaw === "string"
        ? previousRaw
        : null;
  if (nextRaw !== null && next === null) {
    return null;
  }
  if (previousRaw !== null && previous === null) {
    return null;
  }
  const results: CaseSummary[] = [];
  for (const item of resultsRaw) {
    const row = parseCaseSummary(item);
    if (row === null) {
      return null;
    }
    results.push(row);
  }
  return {
    count,
    page,
    page_size: pageSize,
    total_pages: totalPages,
    next,
    previous,
    results,
  };
}