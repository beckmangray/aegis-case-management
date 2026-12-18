import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiClientError,
  getCase,
  isAbortError,
  listCases,
  toApiClientError,
} from "@/api/cases";
import {
  CaseListPane,
  type PriorityFilter,
  type StatusFilter,
} from "@/components/CaseListPane";
import { CaseDetailPane } from "@/components/CaseDetailPane";
import {
  DEFAULT_PAGE_SIZE,
  type CaseDetail,
  type CaseSummary,
} from "@/types/cases";

/**
 * Two-pane clinical case operations shell coordinating list, detail, and mutations.
 */
export function App() {
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [priorityFilter, setPriorityFilter] = useState<PriorityFilter>("ALL");
  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listRefreshKey, setListRefreshKey] = useState(0);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<ApiClientError | null>(null);
  const detailAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      setListLoading(true);
      setListError(null);
      try {
        const data = await listCases(
          {
            page,
            page_size: DEFAULT_PAGE_SIZE,
            status: statusFilter === "ALL" ? undefined : statusFilter,
            priority: priorityFilter === "ALL" ? undefined : priorityFilter,
          },
          controller.signal,
        );
        setCases(data.results);
        setCount(data.count);
        setTotalPages(Math.max(1, data.total_pages));
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        const apiError = toApiClientError(error, "Unable to load the case list.");
        setListError(apiError.detail);
        setCases([]);
      } finally {
        if (!controller.signal.aborted) {
          setListLoading(false);
        }
      }
    })();
    return () => {
      controller.abort();
    };
  }, [page, priorityFilter, statusFilter, listRefreshKey]);

  const loadDetail = useCallback(async (caseId: string) => {
    detailAbortRef.current?.abort();
    const controller = new AbortController();
    detailAbortRef.current = controller;

    setDetailLoading(true);
    setDetailError(null);
    try {
      const detail = await getCase(caseId, controller.signal);
      if (detailAbortRef.current === controller) {
        setCaseDetail(detail);
      }
    } catch (error) {
      if (isAbortError(error)) {
        return;
      }
      if (detailAbortRef.current === controller) {
        setCaseDetail(null);
        setDetailError(toApiClientError(error, "Unable to load case detail."));
      }
    } finally {
      if (detailAbortRef.current === controller) {
        setDetailLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    return () => {
      detailAbortRef.current?.abort();
    };
  }, []);

  const handleCaseUpdated = (detail: CaseDetail) => {
    setCaseDetail(detail);
    setListRefreshKey((k) => k + 1);
  };

  const handleCaseCreated = (detail: CaseDetail) => {
    detailAbortRef.current?.abort();
    detailAbortRef.current = null;
    setDetailLoading(false);
    setDetailError(null);
    setStatusFilter("ALL");
    setPriorityFilter("ALL");
    setPage(1);
    setSelectedCaseId(detail.id);
    setCaseDetail(detail);
    setListRefreshKey((k) => k + 1);
  };

  return (
    <div className="app">
      <header className="app-header">
        <h1>Clinical Case Management</h1>
        <p className="app-header__subtitle">Workflow operations console</p>
      </header>
      <div className="app-layout">
        <CaseListPane
          cases={cases}
          count={count}
          page={page}
          totalPages={totalPages}
          statusFilter={statusFilter}
          priorityFilter={priorityFilter}
          selectedCaseId={selectedCaseId}
          listLoading={listLoading}
          listError={listError}
          onStatusFilterChange={(value) => {
            setStatusFilter(value);
            setPage(1);
          }}
          onPriorityFilterChange={(value) => {
            setPriorityFilter(value);
            setPage(1);
          }}
          onPageChange={setPage}
          onSelectCase={(caseId) => {
            setSelectedCaseId(caseId);
            void loadDetail(caseId);
          }}
          onCaseCreated={handleCaseCreated}
        />
        <CaseDetailPane
          key={selectedCaseId ?? "empty"}
          caseDetail={caseDetail}
          detailLoading={detailLoading}
          detailError={detailError}
          onCaseUpdated={handleCaseUpdated}
          onReloadCase={() => {
            if (selectedCaseId !== null) {
              void loadDetail(selectedCaseId);
            }
          }}
        />
      </div>
    </div>
  );
}