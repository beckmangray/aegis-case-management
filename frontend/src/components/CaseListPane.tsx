import { useState, type FormEvent } from "react";
import { ApiClientError, createCase, toApiClientError } from "@/api/cases";
import { ApiErrorView } from "@/components/ApiErrorView";
import { PriorityBadge, StatusBadge } from "@/components/StatusBadge";
import {
  CASE_PRIORITIES,
  CASE_STATUSES,
  casePriorityLabel,
  caseStatusLabel,
  type CaseDetail,
  type CasePriority,
  type CaseStatus,
  type CaseSummary,
} from "@/types/cases";

/** Status filter including an unfiltered option. */
export type StatusFilter = CaseStatus | "ALL";

/** Priority filter including an unfiltered option. */
export type PriorityFilter = CasePriority | "ALL";

interface CaseListPaneProps {
  cases: CaseSummary[];
  count: number;
  page: number;
  totalPages: number;
  statusFilter: StatusFilter;
  priorityFilter: PriorityFilter;
  selectedCaseId: string | null;
  listLoading: boolean;
  listError: string | null;
  onStatusFilterChange: (value: StatusFilter) => void;
  onPriorityFilterChange: (value: PriorityFilter) => void;
  onPageChange: (page: number) => void;
  onSelectCase: (id: string) => void;
  onCaseCreated: (detail: CaseDetail) => void;
}

interface NewCaseFormState {
  patient_ref: string;
  title: string;
  summary: string;
  priority: CasePriority;
  created_by: string;
  assigned_to: string;
}

const EMPTY_NEW_CASE: NewCaseFormState = {
  patient_ref: "",
  title: "",
  summary: "",
  priority: "MEDIUM",
  created_by: "",
  assigned_to: "",
};

/**
 * Left pane: filters, pagination, case list, and new-case creation.
 */
export function CaseListPane({
  cases,
  count,
  page,
  totalPages,
  statusFilter,
  priorityFilter,
  selectedCaseId,
  listLoading,
  listError,
  onStatusFilterChange,
  onPriorityFilterChange,
  onPageChange,
  onSelectCase,
  onCaseCreated,
}: CaseListPaneProps) {
  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState<NewCaseFormState>(EMPTY_NEW_CASE);
  const [createLoading, setCreateLoading] = useState(false);
  const [createError, setCreateError] = useState<ApiClientError | null>(null);

  const clearCreateError = () => {
    setCreateError(null);
  };

  const handleCreateSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setCreateLoading(true);
    setCreateError(null);
    void (async () => {
      try {
        const detail = await createCase({
          patient_ref: form.patient_ref.trim(),
          title: form.title.trim(),
          created_by: form.created_by.trim(),
          summary: form.summary.trim(),
          priority: form.priority,
          assigned_to: form.assigned_to.trim(),
        });
        setForm(EMPTY_NEW_CASE);
        setFormOpen(false);
        onCaseCreated(detail);
      } catch (error) {
        setCreateError(toApiClientError(error, "Unable to create the case."));
      } finally {
        setCreateLoading(false);
      }
    })();
  };

  return (
    <section className="pane pane-list" aria-labelledby="case-list-heading">
      <header className="pane-header">
        <h2 id="case-list-heading">Cases</h2>
        <button
          type="button"
          className="btn btn-secondary"
          aria-expanded={formOpen}
          onClick={() => {
            setFormOpen((open) => !open);
          }}
        >
          {formOpen ? "Close New Case" : "New Case"}
        </button>
      </header>

      {formOpen && (
        <form className="new-case-form" noValidate onSubmit={handleCreateSubmit}>
          <h3>Create case</h3>
          <label>
            Patient ref
            <input
              required
              maxLength={64}
              value={form.patient_ref}
              onChange={(e) => {
                clearCreateError();
                setForm((prev) => ({ ...prev, patient_ref: e.target.value }));
              }}
            />
          </label>
          <label>
            Title
            <input
              required
              maxLength={200}
              value={form.title}
              onChange={(e) => {
                clearCreateError();
                setForm((prev) => ({ ...prev, title: e.target.value }));
              }}
            />
          </label>
          <label>
            Summary
            <textarea
              maxLength={4000}
              rows={3}
              value={form.summary}
              onChange={(e) => {
                clearCreateError();
                setForm((prev) => ({ ...prev, summary: e.target.value }));
              }}
            />
          </label>
          <label>
            Case priority
            <select
              aria-label="Case priority"
              value={form.priority}
              onChange={(e) => {
                clearCreateError();
                const value = e.target.value;
                if (value === "LOW" || value === "MEDIUM" || value === "HIGH") {
                  setForm((prev) => ({ ...prev, priority: value }));
                }
              }}
            >
              {CASE_PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {casePriorityLabel(p)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Created by
            <input
              required
              maxLength={120}
              value={form.created_by}
              onChange={(e) => {
                clearCreateError();
                setForm((prev) => ({ ...prev, created_by: e.target.value }));
              }}
            />
          </label>
          <label>
            Assigned to
            <input
              maxLength={120}
              value={form.assigned_to}
              onChange={(e) => {
                clearCreateError();
                setForm((prev) => ({ ...prev, assigned_to: e.target.value }));
              }}
            />
          </label>
          {createError !== null && <ApiErrorView error={createError} />}
          <button type="submit" className="btn btn-primary" disabled={createLoading}>
            {createLoading ? "Creating…" : "Create case"}
          </button>
        </form>
      )}

      <div className="filters">
        <label>
          Filter status
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              const value = e.target.value;
              if (value === "ALL") {
                onStatusFilterChange("ALL");
                return;
              }
              if (
                value === "DRAFT" ||
                value === "IN_REVIEW" ||
                value === "REJECTED" ||
                value === "APPROVED" ||
                value === "COMPLETED"
              ) {
                onStatusFilterChange(value);
              }
            }}
          >
            <option value="ALL">All</option>
            {CASE_STATUSES.map((s) => (
              <option key={s} value={s}>
                {caseStatusLabel(s)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Filter priority
          <select
            aria-label="Filter by priority"
            value={priorityFilter}
            onChange={(e) => {
              const value = e.target.value;
              if (value === "ALL") {
                onPriorityFilterChange("ALL");
                return;
              }
              if (value === "LOW" || value === "MEDIUM" || value === "HIGH") {
                onPriorityFilterChange(value);
              }
            }}
          >
            <option value="ALL">All</option>
            {CASE_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {casePriorityLabel(p)}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="pagination" aria-live="polite">
        <span>
          Page {page} of {totalPages} · {count} total
        </span>
        <div className="pagination__actions">
          <button
            type="button"
            className="btn btn-secondary"
            disabled={page <= 1 || listLoading}
            onClick={() => {
              onPageChange(page - 1);
            }}
          >
            Previous
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={page >= totalPages || listLoading}
            onClick={() => {
              onPageChange(page + 1);
            }}
          >
            Next
          </button>
        </div>
      </div>

      {listError !== null && (
        <p className="pane-message pane-message--error" role="alert">
          {listError}
        </p>
      )}

      {listLoading && <p className="pane-message">Loading cases…</p>}

      {!listLoading && listError === null && cases.length === 0 && (
        <p className="pane-message">No cases match the current filters.</p>
      )}

      <ul className="case-list">
        {cases.map((row) => {
          const selected = row.id === selectedCaseId;
          return (
            <li key={row.id}>
              <button
                type="button"
                className={`case-list__item${selected ? " case-list__item--selected" : ""}`}
                onClick={() => {
                  onSelectCase(row.id);
                }}
              >
                <span className="case-list__number">{row.case_number}</span>
                <span className="case-list__title">{row.title}</span>
                <span className="case-list__patient">{row.patient_ref}</span>
                <span className="case-list__badges">
                  <StatusBadge status={row.status} />
                  <PriorityBadge priority={row.priority} />
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}