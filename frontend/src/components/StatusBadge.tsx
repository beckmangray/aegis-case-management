import {
  casePriorityLabel,
  caseStatusLabel,
  type CasePriority,
  type CaseStatus,
} from "@/types/cases";

interface StatusBadgeProps {
  /** Workflow status to render. */
  status: CaseStatus;
}

interface PriorityBadgeProps {
  /** Priority tier to render. */
  priority: CasePriority;
}

/**
 * Semantic badge for case workflow status.
 */
export function StatusBadge({ status }: StatusBadgeProps) {
  const modifier = status.toLowerCase().replaceAll("_", "-");
  return (
    <span className={`badge badge-status badge-status--${modifier}`}>
      {caseStatusLabel(status)}
    </span>
  );
}

/**
 * Semantic badge for case priority.
 */
export function PriorityBadge({ priority }: PriorityBadgeProps) {
  const modifier = priority.toLowerCase();
  return (
    <span className={`badge badge-priority badge-priority--${modifier}`}>
      {casePriorityLabel(priority)}
    </span>
  );
}

/**
 * Compact version indicator for optimistic concurrency.
 */
export function VersionBadge({ version }: { version: number }) {
  return <span className="badge badge-version">{`v${String(version)}`}</span>;
}