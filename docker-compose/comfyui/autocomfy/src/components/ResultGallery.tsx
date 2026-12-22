import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { ComfyUIOutputFile, LabelData } from "@/lib/types";
import { fetchLabels, fetchResults } from "@/server/functions";
import LabelDialog from "./LabelDialog";
import ResultCard from "./ResultCard";

export type Filter = "all" | "unlabeled" | "good" | "bad";

const PAGE_SIZE = 24;

export default function ResultGallery({
  refreshKey,
  topologyHash,
  filter: filterProp,
  page: pageProp,
  onFilterChange: onFilterChangeProp,
  onPageChange: onPageChangeProp,
}: {
  refreshKey?: number;
  topologyHash?: string;
  filter?: Filter;
  page?: number;
  onFilterChange?: (filter: Filter) => void;
  onPageChange?: (page: number) => void;
} = {}) {
  const queryClient = useQueryClient();

  const {
    data: filesData,
    error: filesError,
    refetch,
  } = useQuery({
    queryKey: ["results", topologyHash, refreshKey],
    queryFn: () => fetchResults({ data: { topologyHash } }),
    staleTime: 30_000,
  });

  const { data: labelsData } = useQuery({
    queryKey: ["labels", refreshKey],
    queryFn: () => fetchLabels(),
    staleTime: 30_000,
  });

  const files = useMemo(
    () => (filesData ? [...filesData].reverse() : []),
    [filesData],
  );
  const labels = useMemo(
    () => new Map((labelsData ?? []).map((entry) => [entry.filename, entry])),
    [labelsData],
  );

  const [internalFilter, setInternalFilter] = useState<Filter>("all");
  const [internalPage, setInternalPage] = useState(0);

  const filter = filterProp ?? internalFilter;
  const page = pageProp ?? internalPage;
  const setFilter = onFilterChangeProp ?? setInternalFilter;
  const setPage = onPageChangeProp ?? setInternalPage;

  const [selectedFile, setSelectedFile] = useState<ComfyUIOutputFile | null>(
    null,
  );
  const [dialogOpen, setDialogOpen] = useState(false);
  // Radix returns focus only to a registered Dialog.Trigger, which a card opening the dialog through state is not
  const opener = useRef<HTMLElement | null>(null);

  const error = filesError
    ? filesError instanceof Error
      ? filesError.message
      : "Failed to load results"
    : null;

  const handleFilterChange = (value: Filter) => {
    setFilter(value);
    if (!onPageChangeProp) setInternalPage(0);
    else onPageChangeProp(0);
  };

  const handleCardClick = (file: ComfyUIOutputFile) => {
    opener.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    setSelectedFile(file);
    setDialogOpen(true);
  };

  const handleLabelSave = (label: LabelData) => {
    queryClient.setQueriesData<LabelData[]>(
      { queryKey: ["labels"] },
      (previous) =>
        previous
          ? previous
              .filter((entry) => entry.filename !== label.filename)
              .concat(label)
          : [label],
    );
  };

  const filteredFiles = files.filter((file) => {
    const label = labels.get(file.filename);
    switch (filter) {
      case "unlabeled":
        return !label;
      case "good":
        return label?.label === "good";
      case "bad":
        return label?.label === "bad";
      default:
        return true;
    }
  });

  const totalPages = Math.max(1, Math.ceil(filteredFiles.length / PAGE_SIZE));
  const currentPage = Math.min(page, totalPages - 1);
  const pagedFiles = filteredFiles.slice(
    currentPage * PAGE_SIZE,
    (currentPage + 1) * PAGE_SIZE,
  );

  const filters: { value: Filter; label: string }[] = [
    { value: "all", label: `All (${files.length})` },
    {
      value: "unlabeled",
      label: `Unlabeled (${files.filter((file) => !labels.has(file.filename)).length})`,
    },
    {
      value: "good",
      label: `Good (${files.filter((file) => labels.get(file.filename)?.label === "good").length})`,
    },
    {
      value: "bad",
      label: `Bad (${files.filter((file) => labels.get(file.filename)?.label === "bad").length})`,
    },
  ];

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex gap-2">
          {filters.map((option) => (
            <Button
              key={option.value}
              variant={filter === option.value ? "default" : "outline"}
              size="sm"
              onClick={() => handleFilterChange(option.value)}
            >
              {option.label}
            </Button>
          ))}
        </div>
        <Button variant="outline" size="sm" onClick={() => refetch()}>
          Refresh
        </Button>
      </div>

      {error ? (
        <div className="text-center py-12 space-y-2">
          <p className="text-muted-foreground">Failed to load results</p>
          <p className="text-sm text-destructive">{error}</p>
        </div>
      ) : filteredFiles.length === 0 ? (
        <div className="text-center py-12 text-muted-foreground">
          No results found
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-4">
            {pagedFiles.map((file) => (
              <ResultCard
                key={file.filename}
                file={file}
                label={labels.get(file.filename)}
                onClick={() => handleCardClick(file)}
              />
            ))}
          </div>

          {totalPages > 1 && (
            <div className="flex items-center justify-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPage(Math.max(0, currentPage - 1))}
                disabled={currentPage === 0}
                aria-label="Previous page"
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <span className="text-sm text-muted-foreground px-2">
                {currentPage + 1} / {totalPages}
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={() =>
                  setPage(Math.min(totalPages - 1, currentPage + 1))
                }
                disabled={currentPage >= totalPages - 1}
                aria-label="Next page"
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          )}
        </>
      )}

      <LabelDialog
        file={selectedFile}
        existingLabel={
          selectedFile ? labels.get(selectedFile.filename) : undefined
        }
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        onCloseAutoFocus={(event) => {
          if (opener.current !== null) {
            event.preventDefault();
            opener.current.focus();
          }
        }}
        onSave={handleLabelSave}
      />
    </div>
  );
}
