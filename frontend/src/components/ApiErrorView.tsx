import type { ApiClientError } from "@/api/cases";

const FIELD_LABELS: Record<string, string> = {
  patient_ref: "Patient ref",
  created_by: "Created by",
  assigned_to: "Assigned to",
  to_status: "Target status",
  expected_version: "Version",
  title: "Title",
  summary: "Summary",
  priority: "Priority",
  note: "Note",
  actor: "Actor",
};

/**
 * Maps API snake_case field keys to concise labels for error lists.
 *
 * @param field - Raw field name from the API `fields` map.
 */
function formatFieldLabel(field: string): string {
  return FIELD_LABELS[field] ?? field.replace(/_/g, " ");
}

interface ApiErrorViewProps {
  /** API client error to display, or a plain message for non-API failures. */
  error: ApiClientError | { detail: string; errorCode?: string; fields?: Record<string, string[]> };
}

/**
 * Inline structured display for API validation and conflict errors.
 */
export function ApiErrorView({ error }: ApiErrorViewProps) {
  const errorCode = "errorCode" in error ? error.errorCode : undefined;
  const fields = error.fields;

  return (
    <div className="api-error" role="alert">
      {errorCode !== undefined && errorCode.length > 0 && (
        <p className="api-error__code">
          <span className="api-error__label">Code:</span> {errorCode}
        </p>
      )}
      <p className="api-error__detail">{error.detail}</p>
      {fields !== undefined && Object.keys(fields).length > 0 && (
        <ul className="api-error__fields">
          {Object.entries(fields).map(([fieldName, messages]) => (
            <li key={fieldName}>
              <strong>{formatFieldLabel(fieldName)}:</strong> {messages.join(" ")}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}