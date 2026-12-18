import { useState, type FormEvent } from "react";
import { ApiClientError, updateCase } from "@/api/cases";
import { ApiErrorView } from "@/components/ApiErrorView";
import { CASE_PRIORITIES, casePriorityLabel, type CaseDetail, type CasePriority } from "@/types/cases";

interface EditFormState {
  title: string;
  summary: string;
  priority: CasePriority;
  assigned_to: string;
}

interface MetadataEditFormProps {
  /** Case snapshot used for initial form values and diffing PATCH payload. */
  caseDetail: CaseDetail;
  /** Called after a successful metadata save. */
  onCaseUpdated: (detail: CaseDetail) => void;
  /** Surfaces save failures (for example version conflicts) to the parent pane. */
  onSaveError: (error: ApiClientError | null) => void;
}

function buildEditState(detail: CaseDetail): EditFormState {
  return {
    title: detail.title,
    summary: detail.summary,
    priority: detail.priority,
    assigned_to: detail.assigned_to,
  };
}

function buildUpdatePayload(
  detail: CaseDetail,
  form: EditFormState,
): Parameters<typeof updateCase>[1] | null {
  const payload: Parameters<typeof updateCase>[1] = {
    expected_version: detail.version,
  };
  let changed = false;
  if (form.title.trim() !== detail.title) {
    payload.title = form.title.trim();
    changed = true;
  }
  if (form.summary.trim() !== detail.summary) {
    payload.summary = form.summary.trim();
    changed = true;
  }
  if (form.priority !== detail.priority) {
    payload.priority = form.priority;
    changed = true;
  }
  if (form.assigned_to.trim() !== detail.assigned_to) {
    payload.assigned_to = form.assigned_to.trim();
    changed = true;
  }
  return changed ? payload : null;
}

/**
 * Editable metadata form for cases in `DRAFT` or `REJECTED`.
 */
export function MetadataEditForm({
  caseDetail,
  onCaseUpdated,
  onSaveError,
}: MetadataEditFormProps) {
  const [editForm, setEditForm] = useState(() => buildEditState(caseDetail));
  const [saveLoading, setSaveLoading] = useState(false);
  const [saveError, setSaveError] = useState<ApiClientError | null>(null);

  const handleSaveMetadata = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const payload = buildUpdatePayload(caseDetail, editForm);
    if (payload === null) {
      return;
    }
    setSaveLoading(true);
    setSaveError(null);
    onSaveError(null);
    void (async () => {
      try {
        const updated = await updateCase(caseDetail.id, payload);
        onCaseUpdated(updated);
      } catch (error) {
        const apiError = error instanceof ApiClientError ? error : null;
        setSaveError(apiError);
        onSaveError(apiError);
      } finally {
        setSaveLoading(false);
      }
    })();
  };

  return (
    <form className="metadata-form" onSubmit={handleSaveMetadata}>
      <label>
        Title
        <input
          required
          maxLength={200}
          value={editForm.title}
          onChange={(e) => {
            setEditForm((prev) => ({ ...prev, title: e.target.value }));
          }}
        />
      </label>
      <label>
        Summary
        <textarea
          maxLength={4000}
          rows={4}
          value={editForm.summary}
          onChange={(e) => {
            setEditForm((prev) => ({ ...prev, summary: e.target.value }));
          }}
        />
      </label>
      <label>
        Priority
        <select
          value={editForm.priority}
          onChange={(e) => {
            const value = e.target.value;
            if (value === "LOW" || value === "MEDIUM" || value === "HIGH") {
              setEditForm((prev) => ({ ...prev, priority: value }));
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
        Assigned to
        <input
          maxLength={120}
          value={editForm.assigned_to}
          onChange={(e) => {
            setEditForm((prev) => ({ ...prev, assigned_to: e.target.value }));
          }}
        />
      </label>
      {saveError !== null && <ApiErrorView error={saveError} />}
      <button type="submit" className="btn btn-primary" disabled={saveLoading}>
        {saveLoading ? "Saving…" : "Save metadata"}
      </button>
    </form>
  );
}