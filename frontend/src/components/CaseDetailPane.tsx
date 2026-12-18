import { useState } from "react";
import { ApiClientError, toApiClientError, transitionCase } from "@/api/cases";
import { ApiErrorView } from "@/components/ApiErrorView";
import { MetadataEditForm } from "@/components/MetadataEditForm";
import { PriorityBadge, StatusBadge, VersionBadge } from "@/components/StatusBadge";
import {
  caseStatusLabel,
  transitionActionLabel,
  type CaseDetail,
  type CaseTransition,
} from "@/types/cases";

interface CaseDetailPaneProps {
  caseDetail: CaseDetail | null;
  detailLoading: boolean;
  detailError: ApiClientError | null;
  onCaseUpdated: (detail: CaseDetail) => void;
  onReloadCase: () => void;
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString();
}

function transitionDescription(transition: CaseTransition): string {
  if (transition.from_status === null) {
    return `Created → ${caseStatusLabel(transition.to_status)}`;
  }
  return `${caseStatusLabel(transition.from_status)} → ${caseStatusLabel(transition.to_status)}`;
}

/**
 * Right pane: case header, metadata edit, workflow actions, and history timeline.
 */
export function CaseDetailPane({
  caseDetail,
  detailLoading,
  detailError,
  onCaseUpdated,
  onReloadCase,
}: CaseDetailPaneProps) {
  const [saveError, setSaveError] = useState<ApiClientError | null>(null);
  const [actor, setActor] = useState("");
  const [note, setNote] = useState("");
  const [transitionLoading, setTransitionLoading] = useState(false);
  const [transitionError, setTransitionError] = useState<ApiClientError | null>(null);

  if (detailLoading) {
    return (
      <section className="pane pane-detail">
        <p className="pane-message">Loading case detail…</p>
      </section>
    );
  }

  if (detailError !== null && caseDetail === null) {
    return (
      <section className="pane pane-detail">
        <ApiErrorView error={detailError} />
      </section>
    );
  }

  if (caseDetail === null) {
    return (
      <section className="pane pane-detail">
        <p className="pane-message">Select a case to view details and workflow actions.</p>
      </section>
    );
  }

  const sortedTransitions = [...caseDetail.transitions].sort(
    (a, b) => a.sequence - b.sequence,
  );
  const rejectionAvailable = caseDetail.allowed_next_statuses.includes("REJECTED");
  const versionConflict =
    saveError?.errorCode === "VERSION_CONFLICT" ||
    transitionError?.errorCode === "VERSION_CONFLICT";

  const handleDetailUpdated = (detail: CaseDetail) => {
    setSaveError(null);
    setTransitionError(null);
    onCaseUpdated(detail);
  };

  const runTransition = (toStatus: CaseDetail["allowed_next_statuses"][number]) => {
    setTransitionLoading(true);
    setTransitionError(null);
    void (async () => {
      try {
        const updated = await transitionCase(caseDetail.id, {
          to_status: toStatus,
          actor: actor.trim(),
          note: note.trim(),
          expected_version: caseDetail.version,
        });
        setNote("");
        handleDetailUpdated(updated);
      } catch (error) {
        setTransitionError(toApiClientError(error, "Unable to apply the workflow transition."));
      } finally {
        setTransitionLoading(false);
      }
    })();
  };

  return (
    <section className="pane pane-detail" aria-labelledby="case-detail-heading">
      <header className="detail-header">
        <div>
          <h2 id="case-detail-heading">{caseDetail.case_number}</h2>
          <p className="detail-header__title">{caseDetail.title}</p>
        </div>
        <div className="detail-header__badges">
          <StatusBadge status={caseDetail.status} />
          <PriorityBadge priority={caseDetail.priority} />
          <VersionBadge version={caseDetail.version} />
        </div>
      </header>

      <dl className="detail-meta">
        <div>
          <dt>Patient ref</dt>
          <dd>{caseDetail.patient_ref}</dd>
        </div>
        <div>
          <dt>Created by</dt>
          <dd>{caseDetail.created_by}</dd>
        </div>
        <div>
          <dt>Assigned to</dt>
          <dd>{caseDetail.assigned_to.length > 0 ? caseDetail.assigned_to : "—"}</dd>
        </div>
        <div>
          <dt>Created</dt>
          <dd>{formatTimestamp(caseDetail.created_at)}</dd>
        </div>
        <div>
          <dt>Updated</dt>
          <dd>{formatTimestamp(caseDetail.updated_at)}</dd>
        </div>
      </dl>

      {caseDetail.summary.length > 0 && (
        <div className="detail-summary">
          <h3>Summary</h3>
          <p>{caseDetail.summary}</p>
        </div>
      )}

      {versionConflict && (
        <div className="stale-banner" role="alert">
          <p>This case was updated elsewhere. Reload to get the latest version and actions.</p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              setSaveError(null);
              setTransitionError(null);
              onReloadCase();
            }}
          >
            Reload latest case
          </button>
        </div>
      )}

      <section className="detail-section" aria-labelledby="metadata-heading">
        <h3 id="metadata-heading">Metadata</h3>
        {!caseDetail.is_editable && (
          <p className="read-only-notice">
            Metadata is read-only while the case is in review, approved, or completed.
          </p>
        )}
        {caseDetail.is_editable && (
          <MetadataEditForm
            key={`${caseDetail.id}-${String(caseDetail.version)}`}
            caseDetail={caseDetail}
            onCaseUpdated={handleDetailUpdated}
            onSaveError={setSaveError}
          />
        )}
      </section>

      <section className="detail-section" aria-labelledby="workflow-heading">
        <h3 id="workflow-heading">Workflow</h3>
        {caseDetail.allowed_next_statuses.length === 0 ? (
          <p className="terminal-notice">No further workflow actions are available.</p>
        ) : (
          <div className="workflow-controls">
            <label>
              Actor
              <input
                required
                maxLength={120}
                value={actor}
                onChange={(e) => {
                  setTransitionError(null);
                  setActor(e.target.value);
                }}
              />
            </label>
            <label>
              Note
              <textarea
                maxLength={2000}
                rows={3}
                value={note}
                onChange={(e) => {
                  setTransitionError(null);
                  setNote(e.target.value);
                }}
              />
              {rejectionAvailable && (
                <span className="field-hint">
                  A non-empty note is required when rejecting a case.
                </span>
              )}
            </label>
            {transitionError !== null && <ApiErrorView error={transitionError} />}
            <div className="workflow-actions">
              {caseDetail.allowed_next_statuses.map((toStatus) => (
                <button
                  key={toStatus}
                  type="button"
                  className="btn btn-primary"
                  disabled={transitionLoading || actor.trim().length === 0}
                  onClick={() => {
                    runTransition(toStatus);
                  }}
                >
                  {transitionActionLabel(toStatus, caseDetail.status)}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      <section className="detail-section" aria-labelledby="history-heading">
        <h3 id="history-heading">Progression history</h3>
        <ol className="timeline">
          {sortedTransitions.map((transition) => (
            <li key={transition.id} className="timeline__item">
              <span className="timeline__sequence">#{String(transition.sequence)}</span>
              <span className="timeline__transition">{transitionDescription(transition)}</span>
              <span className="timeline__actor">{transition.actor}</span>
              <time className="timeline__time" dateTime={transition.created_at}>
                {formatTimestamp(transition.created_at)}
              </time>
              {transition.note.length > 0 && (
                <p className="timeline__note">{transition.note}</p>
              )}
            </li>
          ))}
        </ol>
      </section>
    </section>
  );
}