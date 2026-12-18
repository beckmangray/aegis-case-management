import type { ApiClientError } from "@/api/cases";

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
              <strong>{fieldName}:</strong> {messages.join(" ")}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}