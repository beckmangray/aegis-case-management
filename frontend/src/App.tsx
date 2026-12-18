import { useCallback, useEffect, useState } from "react";
import { ApiClientError, getCase, listCases } from "@/api/cases";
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
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<ApiClientError | null>(null);

  const refreshList = useCallback(async () => {
    setListLoading(true);
    setListError(null);
    try {
      const data = await listCases({
        page,
        page_size: DEFAULT_PAGE_SIZE,
        status: statusFilter === "ALL" ? undefined : statusFilter,
        priority: priorityFilter === "ALL" ? undefined : priorityFilter,
      });
      setCases(data.results);
      setCount(data.count);
      setTotalPages(Math.max(1, data.total_pages));
    } catch (error) {
      const message =
        error instanceof ApiClientError ? error.detail : "Unable to load the case list.";
      setListError(message);
      setCases([]);
    } finally {
      setListLoading(false);
    }
  }, [page, priorityFilter, statusFilter]);

  const loadDetail = useCallback(async (caseId: string) => {
    setDetailLoading(true);
    setDetailError(null);
    try {
      const detail = await getCase(caseId);
      setCaseDetail(detail);
    } catch (error) {
      setCaseDetail(null);
      setDetailError(error instanceof ApiClientError ? error : null);
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      setListLoading(true);
      setListError(null);
      try {
        const data = await listCases({
          page,
          page_size: DEFAULT_PAGE_SIZE,
          status: statusFilter === "ALL" ? undefined : statusFilter,
          priority: priorityFilter === "ALL" ? undefined : priorityFilter,
        });
        if (cancelled) {
          return;
        }
        setCases(data.results);
        setCount(data.count);
        setTotalPages(Math.max(1, data.total_pages));
      } catch (error) {
        if (cancelled) {
          return;
        }
        const message =
          error instanceof ApiClientError ? error.detail : "Unable to load the case list.";
        setListError(message);
        setCases([]);
      } finally {
        if (!cancelled) {
          setListLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [page, priorityFilter, statusFilter]);

  const handleCaseUpdated = (detail: CaseDetail) => {
    setCaseDetail(detail);
    void refreshList();
  };

  const handleCaseCreated = (detail: CaseDetail) => {
    setStatusFilter("ALL");
    setPriorityFilter("ALL");
    setPage(1);
    setSelectedCaseId(detail.id);
    setCaseDetail(detail);
    void (async () => {
      try {
        const data = await listCases({
          page: 1,
          page_size: DEFAULT_PAGE_SIZE,
        });
        setCases(data.results);
        setCount(data.count);
        setTotalPages(Math.max(1, data.total_pages));
        setListError(null);
      } catch (error) {
        const message =
          error instanceof ApiClientError ? error.detail : "Unable to refresh the case list.";
        setListError(message);
      }
    })();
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