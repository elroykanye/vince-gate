import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ChevronRight,
  Circle,
  CircleCheck,
  Clock3,
  FileText,
  Filter,
  LockKeyhole,
  Moon,
  RefreshCw,
  Search,
  ShieldAlert,
  Sun,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";

type Criterion = { id: string; status: string; display_label?: string | null };
type Task = {
  id: string;
  state: string;
  criteria: Criterion[];
  gap_count: number | null;
  recorded_review: string | null;
  review_source: string;
  recorded_revision: string | null;
  revision_source: string;
  timestamp: string | null;
  timestamp_source: string;
  summary_source?: string;
  fixture_detail?: { title: string; criteria: Record<string, string> };
  display_detail?: {
    title: string | null;
    title_state: string;
    source: string;
  };
};
type Workspace = { id: string; label: string };
type Status = {
  state: string;
  tasks: Task[];
  privacy: string;
  display_mode?: "readable" | "fictional";
};

function taskName(task: Task): string {
  if (task.fixture_detail) return task.fixture_detail.title;
  if (task.display_detail?.title) return task.display_detail.title;
  if (task.display_detail?.title_state === "missing") return "Untitled task";
  return "Task name hidden";
}
function stateName(state: string): string {
  return (
    (
      {
        resumable: "Ledger resumable",
        incomplete: "Ledger incomplete",
        error: "Unavailable",
        unavailable: "Unavailable",
      } as Record<string, string>
    )[state] ?? "Unavailable"
  );
}
function statusName(status: string): string {
  return (
    (
      {
        PROVEN: "Proven",
        "NOT-PROVEN": "Not proven",
        RED: "Red",
        GREEN: "Green",
        "TAMPER-PASSED": "Tamper passed",
        BLOCKED: "Blocked",
        UNAVAILABLE: "Unavailable",
      } as Record<string, string>
    )[status] ?? "Unavailable"
  );
}
function humanTime(value: string | null): string {
  if (!value) return "Unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Unavailable"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}
function Status({ state }: { state: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-xs font-medium whitespace-nowrap",
        state === "incomplete"
          ? "text-[#835510] dark:text-[#e0b96f]"
          : "text-muted-foreground",
      )}
    >
      <span
        className={cn(
          "size-1.5 rounded-full",
          state === "incomplete" ? "bg-[#bb832f]" : "bg-muted-foreground",
        )}
        aria-hidden="true"
      />
      {stateName(state)}
    </span>
  );
}
function criterionLabel(task: Task, item: Criterion): string | null {
  return task.fixture_detail?.criteria[item.id] ?? item.display_label ?? null;
}
function CriterionGroup({
  title,
  items,
  task,
}: {
  title: string;
  items: Criterion[];
  task: Task;
}) {
  return (
    <section aria-label={title} className="min-w-0">
      <div className="flex items-center justify-between gap-3 border-b border-border pb-3">
        <h3 className="text-[15px] font-semibold text-foreground">{title}</h3>
        <span className="text-xs text-muted-foreground">
          {items.length} {items.length === 1 ? "item" : "items"}
        </span>
      </div>
      {items.length === 0 ? (
        <p className="py-4 text-[13px] leading-5 text-muted-foreground">
          None found in a supported format.
        </p>
      ) : (
        <ul className="divide-y divide-border">
          {items.map((item, index) => (
            <li
              key={`${item.id}-${index}`}
              className="flex min-w-0 items-start gap-3 py-4"
            >
              <span className="pt-0.5 text-muted-foreground" aria-hidden="true">
                {item.status === "PROVEN" ? (
                  <CircleCheck className="size-4 text-[#3c8b69] dark:text-[#8ed2ae]" />
                ) : (
                  <Circle className="size-4" />
                )}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1">
                  <span className="font-mono text-xs font-medium text-muted-foreground">
                    {item.id}
                  </span>
                  <span className="min-w-0 break-words text-sm font-medium leading-5 [overflow-wrap:anywhere]">
                    {criterionLabel(task, item) ?? "Criterion text hidden"}
                  </span>
                </div>
                <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
                  Independent evidence unavailable in this view
                </p>
              </div>
              <span
                className={cn(
                  "shrink-0 text-xs font-medium",
                  item.status === "RED" || item.status === "BLOCKED"
                    ? "text-[#a5303f] dark:text-[#ffabb4]"
                    : "text-muted-foreground",
                )}
              >
                {statusName(item.status)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
function App() {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspace, setWorkspace] = useState("");
  const [tasks, setTasks] = useState<Task[]>([]);
  const [workspaceState, setWorkspaceState] = useState("ok");
  const [displayMode, setDisplayMode] = useState<
    "redacted" | "readable" | "fictional"
  >("redacted");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [refresh, setRefresh] = useState(0);
  const [mobilePane, setMobilePane] = useState<"list" | "detail">("detail");
  const [dark, setDark] = useState(false);
  const navigationRequested = useRef(false);
  const taskHeading = useRef<HTMLHeadingElement>(null);
  const taskSearch = useRef<HTMLInputElement>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);
  useEffect(() => {
    const abort = new AbortController();
    fetch("/api/workspaces", { signal: abort.signal, cache: "no-store" })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((data: { workspaces: Workspace[] }) => {
        if (!data.workspaces.length) throw Error();
        setWorkspaces(data.workspaces);
        setWorkspace(data.workspaces[0].id);
      })
      .catch((e) => {
        if (e.name !== "AbortError") {
          setError(true);
          setLoading(false);
        }
      });
    return () => abort.abort();
  }, []);
  useEffect(() => {
    if (!workspace) return;
    const abort = new AbortController();
    setLoading(true);
    setError(false);
    fetch("/api/status?workspace=" + encodeURIComponent(workspace), {
      signal: abort.signal,
      cache: "no-store",
    })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((data: Status) => {
        setTasks(data.tasks);
        setWorkspaceState(data.state);
        setDisplayMode(data.display_mode ?? "redacted");
        setSelected((current) =>
          data.tasks.some((t) => t.id === current)
            ? current
            : ((
                data.tasks.find(
                  (t) => t.fixture_detail || t.display_detail?.title,
                ) ??
                data.tasks.find((t) => t.criteria.length) ??
                data.tasks[0]
              )?.id ?? null),
        );
        setLoading(false);
      })
      .catch((e) => {
        if (e.name !== "AbortError") {
          setError(true);
          setLoading(false);
        }
      });
    return () => abort.abort();
  }, [workspace, refresh]);
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return tasks.filter(
      (t) =>
        (filter === "all" ||
          t.state === filter ||
          (filter === "error" && t.state === "unavailable")) &&
        (!q ||
          [
            taskName(t),
            t.id,
            t.state,
            stateName(t.state),
            ...t.criteria.map((c) => statusName(c.status)),
          ].some((value) => value.toLowerCase().includes(q))),
    );
  }, [tasks, query, filter]);
  const current = visible.find((t) => t.id === selected) ?? visible[0] ?? null;
  useEffect(() => {
    if (
      !navigationRequested.current ||
      !window.matchMedia("(max-width: 1023px)").matches
    )
      return;
    navigationRequested.current = false;
    if (mobilePane === "detail") taskHeading.current?.focus();
    else taskSearch.current?.focus();
  }, [mobilePane, current?.id]);
  const counts = {
    incomplete: tasks.filter((t) => t.state === "incomplete").length,
    resumable: tasks.filter((t) => t.state === "resumable").length,
    unavailable: tasks.filter(
      (t) => t.state === "error" || t.state === "unavailable",
    ).length,
  };
  const changeWorkspace = (id: string) => {
    setWorkspace(id);
    setSelected(null);
    setTasks([]);
    setQuery("");
    setFilter("all");
    setMobilePane("detail");
  };
  const selecting = (task: Task) => {
    navigationRequested.current = true;
    setSelected(task.id);
    setMobilePane("detail");
  };
  const showTasks = () => {
    navigationRequested.current = true;
    setMobilePane("list");
  };
  const bad = error || workspaceState === "error";

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="border-b border-border bg-background">
        <div className="mx-auto flex min-h-14 max-w-[1728px] items-center gap-3 px-4 py-2 sm:px-6">
          <div className="flex shrink-0 items-center gap-2.5">
            <span className="grid size-7 place-items-center rounded-md bg-[#272735] text-sm font-bold text-white dark:bg-[#eeeef1] dark:text-[#25252d]">
              V
            </span>
            <span className="text-sm font-semibold tracking-[-0.02em]">
              Vince Gate
            </span>
          </div>
          <span className="hidden h-5 w-px bg-border sm:block" />
          <span className="hidden text-sm text-muted-foreground sm:block">
            Verification
          </span>
          <div className="ml-auto flex min-w-0 items-center gap-2 sm:gap-3">
            <span className="hidden items-center gap-1.5 text-xs text-muted-foreground md:flex">
              <LockKeyhole className="size-3.5" /> Local · read only
            </span>
            <Select value={workspace} onValueChange={changeWorkspace}>
              <SelectTrigger
                aria-label={
                  "Selected workspace: " +
                  (workspaces.find((w) => w.id === workspace)?.label ??
                    "Unavailable")
                }
                className="min-h-11 h-auto min-w-0 max-w-[46vw] whitespace-normal bg-background text-xs [&_[data-slot=select-value]]:line-clamp-none [&_[data-slot=select-value]]:break-words [&_[data-slot=select-value]]:[overflow-wrap:anywhere] sm:max-w-[220px] sm:text-sm"
              >
                <SelectValue placeholder="Workspace" />
              </SelectTrigger>
              <SelectContent position="popper">
                {workspaces.map((w) => (
                  <SelectItem className="min-h-11" key={w.id} value={w.id}>
                    {w.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              variant="ghost"
              size="icon"
              className="min-h-11 min-w-11"
              onClick={() => setDark(!dark)}
              aria-label={
                dark ? "Switch to light theme" : "Switch to dark theme"
              }
            >
              {dark ? <Sun /> : <Moon />}
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1728px] px-4 pb-8 pt-6 sm:px-6 lg:pt-7">
        <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="mb-2 flex items-center gap-1.5 text-xs text-muted-foreground">
              <span>Workspace</span>
              <ChevronRight className="size-3" />
              <span>Verification</span>
            </div>
            <h1 className="text-[26px] leading-8 font-semibold tracking-[-0.035em]">
              Verification
            </h1>
            <p className="mt-1.5 text-sm text-muted-foreground">
              Local task records and their verification context. Ledger
              resumability does not mean the task passed.
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            className="min-h-11"
            onClick={() => setRefresh((n) => n + 1)}
            disabled={loading}
          >
            <RefreshCw /> Refresh
          </Button>
        </div>
        <div
          className="mb-3 flex min-h-7 flex-wrap items-center gap-x-4 gap-y-2 text-[13px] text-muted-foreground"
          aria-live="polite"
        >
          {!loading && !bad && (
            <>
              <span>
                <strong className="font-semibold text-foreground">
                  {tasks.length}
                </strong>{" "}
                tasks
              </span>
              <span>
                <strong className="font-semibold text-foreground">
                  {counts.incomplete}
                </strong>{" "}
                incomplete ledgers
              </span>
              <span>
                <strong className="font-semibold text-foreground">
                  {counts.resumable}
                </strong>{" "}
                resumable ledgers
              </span>
              {counts.unavailable > 0 && (
                <span>
                  <strong className="font-semibold text-foreground">
                    {counts.unavailable}
                  </strong>{" "}
                  unavailable
                </span>
              )}
              <span className="hidden text-border sm:inline">|</span>
            </>
          )}
          <span className="flex items-center gap-1.5">
            <ShieldAlert className="size-3.5" /> Reviews are not independently
            verified
          </span>
          {!loading && !bad && (
            <span className="flex items-center gap-1.5">
              <LockKeyhole className="size-3.5" />
              {displayMode === "readable"
                ? "Readable labels enabled locally"
                : displayMode === "fictional"
                  ? "Fictional fixture details enabled"
                  : "Task text redacted"}
            </span>
          )}
        </div>
        {bad ? (
          <div role="alert" className="border-t border-border py-8">
            <h2 className="text-base font-semibold">
              Workspace could not be read
            </h2>
            <p className="mt-2 text-sm text-muted-foreground">
              Check access to the selected workspace, then refresh.
            </p>
          </div>
        ) : loading ? (
          <div
            role="status"
            className="border-t border-border py-8 text-sm text-muted-foreground"
          >
            Loading task records…
          </div>
        ) : workspaceState === "empty" ? (
          <div className="border-t border-border py-8">
            <h2 className="text-base font-semibold">No task ledgers found</h2>
            <p className="mt-2 text-sm text-muted-foreground">
              No supported task ledgers were found in this workspace.
            </p>
          </div>
        ) : (
          <div className="flex min-h-[min(680px,calc(100vh-220px))] overflow-hidden rounded-lg border border-border bg-card">
            <section
              aria-label="Task records"
              className={cn(
                "w-full min-w-0 flex-col lg:flex lg:w-[340px] lg:shrink-0 lg:border-r lg:border-border xl:w-[380px]",
                mobilePane === "detail" ? "hidden" : "flex",
              )}
            >
              <div className="border-b border-border px-4 pb-3 pt-4">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-sm font-semibold">
                    Tasks{" "}
                    <span className="ml-1 font-normal text-muted-foreground">
                      {visible.length}
                    </span>
                  </h2>
                  <span className="text-xs text-muted-foreground">
                    Selected workspace
                  </span>
                </div>
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    ref={taskSearch}
                    aria-label="Search tasks or status"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search tasks or status"
                    className="h-11 pl-9 pr-9 text-sm"
                  />
                  {query && (
                    <button
                      type="button"
                      onClick={() => setQuery("")}
                      aria-label="Clear search"
                      className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground"
                    >
                      <X className="size-3.5" />
                    </button>
                  )}
                </div>
                <div className="mt-2 flex items-center gap-2">
                  <Filter
                    className="size-3.5 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <span className="text-xs text-muted-foreground">Status</span>
                  <Select value={filter} onValueChange={setFilter}>
                    <SelectTrigger
                      aria-label="Filter by status"
                      size="sm"
                      className="ml-auto h-11 min-w-[132px] text-xs"
                    >
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent position="popper">
                      <SelectItem className="min-h-11" value="all">
                        All statuses
                      </SelectItem>
                      <SelectItem className="min-h-11" value="incomplete">
                        Incomplete
                      </SelectItem>
                      <SelectItem className="min-h-11" value="resumable">
                        Resumable
                      </SelectItem>
                      <SelectItem className="min-h-11" value="error">
                        Unavailable
                      </SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>
              <div className="max-h-[min(72vh,760px)] overflow-y-auto">
                {visible.length === 0 ? (
                  <p className="px-4 py-6 text-sm leading-6 text-muted-foreground">
                    No tasks match this search or filter. Try a different name,
                    ID or status.
                  </p>
                ) : (
                  visible.map((task) => (
                    <button
                      type="button"
                      key={task.id}
                      onClick={() => selecting(task)}
                      aria-current={
                        current?.id === task.id ? "true" : undefined
                      }
                      className={cn(
                        "flex w-full min-w-0 items-start gap-3 border-b border-border px-4 py-3 text-left hover:bg-accent focus-visible:z-10",
                        current?.id === task.id && "bg-[var(--selected)]",
                      )}
                    >
                      <FileText
                        className="mt-0.5 size-4 shrink-0 text-muted-foreground"
                        aria-hidden="true"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block break-words text-sm font-medium leading-5 [overflow-wrap:anywhere]">
                          {taskName(task)}
                        </span>
                        <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                          <span className="font-mono">
                            {task.id.slice(0, 8)}
                          </span>
                          <span aria-hidden="true">·</span>
                          <span>{task.criteria.length} supported criteria</span>
                        </span>
                      </span>
                      <Status state={task.state} />
                    </button>
                  ))
                )}
              </div>
            </section>
            <section
              aria-label="Task detail"
              className={cn(
                "min-w-0 flex-1 flex-col lg:flex",
                mobilePane === "detail" ? "flex" : "hidden",
              )}
            >
              {current ? (
                <>
                  <div className="border-b border-border bg-card px-4 py-4 sm:px-6">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="-ml-2 mb-2 min-h-11 lg:hidden"
                      onClick={showTasks}
                    >
                      <ArrowLeft /> All tasks
                    </Button>
                    <div className="flex min-w-0 flex-wrap items-start justify-between gap-x-4 gap-y-2">
                      <div className="min-w-0">
                        <h2
                          ref={taskHeading}
                          tabIndex={-1}
                          className="break-words text-xl leading-7 font-semibold tracking-[-0.025em] [overflow-wrap:anywhere]"
                        >
                          {taskName(current)}
                        </h2>
                        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                          <span className="font-mono break-all">
                            {current.id}
                          </span>
                          {current.fixture_detail && (
                            <>
                              <span aria-hidden="true">·</span>
                              <span>Fictional example</span>
                            </>
                          )}
                        </div>
                        {current.summary_source && (
                          <p className="mt-2 text-xs leading-5 text-muted-foreground">
                            {current.summary_source}
                          </p>
                        )}
                      </div>
                      <Status state={current.state} />
                    </div>
                  </div>
                  <div className="min-w-0 px-4 py-5 sm:px-6">
                    <div className="grid min-w-0 gap-x-6 gap-y-4 border-b border-border pb-5 sm:grid-cols-2 xl:grid-cols-3">
                      <div className="min-w-0">
                        <p className="text-xs text-muted-foreground">
                          Recorded revision
                        </p>
                        <p className="mt-1.5 break-all font-mono text-[13px] leading-5">
                          {current.recorded_revision ?? "Unavailable"}
                        </p>
                        <p className="mt-1 text-xs text-muted-foreground">
                          {current.revision_source}
                        </p>
                      </div>
                      <div className="min-w-0">
                        <p className="text-xs text-muted-foreground">
                          Recorded review
                        </p>
                        <p className="mt-1.5 text-sm font-medium">
                          {current.recorded_review ?? "Unavailable"}
                        </p>
                        <p className="mt-1 text-xs leading-5 text-muted-foreground">
                          {current.recorded_review
                            ? "Ledger claim · not independently verified"
                            : "No verified review in this view"}
                        </p>
                      </div>
                      <div className="min-w-0">
                        <p className="text-xs text-muted-foreground">
                          Timestamp
                        </p>
                        <p className="mt-1.5 text-sm font-medium">
                          {humanTime(current.timestamp)}
                        </p>
                        <p className="mt-1 text-xs leading-5 text-muted-foreground">
                          {current.timestamp_source}
                        </p>
                        {current.timestamp && (
                          <details className="mt-1 text-xs text-muted-foreground">
                            <summary className="inline-flex min-h-11 w-fit cursor-pointer items-center underline decoration-border underline-offset-2">
                              Exact timestamp
                            </summary>
                            <code className="mt-1 block break-all">
                              {current.timestamp}
                            </code>
                          </details>
                        )}
                      </div>
                    </div>
                    <div className="grid min-w-0 gap-8 pt-6 xl:grid-cols-[minmax(0,1fr)_minmax(220px,260px)]">
                      <div className="min-w-0 space-y-7">
                        <CriterionGroup
                          title="Acceptance criteria"
                          items={current.criteria.filter((c) =>
                            c.id.startsWith("AC-"),
                          )}
                          task={current}
                        />
                        <CriterionGroup
                          title="Definition of done"
                          items={current.criteria.filter((c) =>
                            c.id.startsWith("DOD-"),
                          )}
                          task={current}
                        />
                        {current.criteria.some(
                          (c) =>
                            !c.id.startsWith("AC-") && !c.id.startsWith("DOD-"),
                        ) && (
                          <CriterionGroup
                            title="Other criteria"
                            items={current.criteria.filter(
                              (c) =>
                                !c.id.startsWith("AC-") &&
                                !c.id.startsWith("DOD-"),
                            )}
                            task={current}
                          />
                        )}
                      </div>
                      <aside
                        aria-label="Review and evidence"
                        className="min-w-0 border-t border-border pt-5 xl:border-l xl:border-t-0 xl:pl-6 xl:pt-0"
                      >
                        <h3 className="text-[15px] font-semibold">
                          Review &amp; evidence
                        </h3>
                        <div className="mt-4 space-y-5">
                          <div className="flex gap-3">
                            <ShieldAlert className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                            <div>
                              <h4 className="text-sm font-medium">
                                Independent review
                              </h4>
                              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                                Not established. A ledger verdict is a recorded
                                claim, not approval for a revision.
                              </p>
                            </div>
                          </div>
                          <div className="flex gap-3">
                            <Clock3 className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                            <div>
                              <h4 className="text-sm font-medium">
                                Review history
                              </h4>
                              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                                Review and check history are not available in
                                this view.
                              </p>
                            </div>
                          </div>
                          <div className="flex gap-3">
                            <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                            <div>
                              <h4 className="text-sm font-medium">
                                Criterion evidence
                              </h4>
                              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                                Independent evidence is not available in this
                                view.
                              </p>
                            </div>
                          </div>
                        </div>
                      </aside>
                    </div>
                  </div>
                </>
              ) : (
                <div className="flex flex-1 flex-col items-center justify-center p-10 text-center">
                  <FileText className="size-6 text-muted-foreground" />
                  <h2 className="mt-3 text-base font-semibold">
                    {visible.length === 0
                      ? "No matching tasks"
                      : "Select a task"}
                  </h2>
                  <p className="mt-1 text-sm text-muted-foreground">
                    {visible.length === 0
                      ? "Change the search or status filter to see a task."
                      : "Choose a record to inspect its criteria and review context."}
                  </p>
                  <Button
                    variant="outline"
                    size="sm"
                    className="mt-4 lg:hidden"
                    onClick={showTasks}
                  >
                    View tasks
                  </Button>
                </div>
              )}
            </section>
          </div>
        )}
        <footer className="mt-4 flex flex-wrap items-center gap-x-2 text-xs leading-5 text-muted-foreground">
          <LockKeyhole className="size-3.5" /> Local and read only{" "}
          <span aria-hidden="true">·</span> Redacted by default{" "}
          <span aria-hidden="true">·</span> Opt-in text filtering may miss
          sensitive content
        </footer>
      </main>
    </div>
  );
}
export default App;
