"use client";

import { use, useEffect } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  Clock3,
  Code2,
  Info,
  LoaderCircle,
  TriangleAlert,
  XCircle,
} from "lucide-react";

import useClientFetch from "@/hooks/useClientFetch";
import type { SubmissionDetail } from "@/types/submission-types";

type PageProps = {
  params: Promise<{ id: string }>;
};

export default function SubmissionResultPage({ params }: PageProps) {
  const { id } = use(params);
  const {
    data: result,
    error,
    loading,
    runFetch,
  } = useClientFetch<SubmissionDetail>();

  useEffect(() => {
    void runFetch(`/api/v1/submission/${encodeURIComponent(id)}`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
  }, [id, runFetch]);

  const isInProgress =
    result?.status === "pending" || result?.status === "running";

  useEffect(() => {
    if (!isInProgress) {
      return;
    }

    const interval = window.setInterval(() => {
      void runFetch(`/api/v1/submission/${encodeURIComponent(id)}`, {
        method: "GET",
        headers: { "Content-Type": "application/json" },
      });
    }, 3000);

    return () => window.clearInterval(interval);
  }, [id, isInProgress, runFetch]);

  if (loading && !result) {
    return (
      <main className="flex min-h-[calc(100vh-8rem)] items-center justify-center px-4 text-slate-400">
        Fetching submission result...
      </main>
    );
  }

  if (error && !result) {
    return (
      <main className="flex min-h-[calc(100vh-8rem)] items-center justify-center px-4 text-center text-rose-400">
        Could not load submission result: {error.message}
      </main>
    );
  }

  if (!result) {
    return (
      <main className="flex min-h-[calc(100vh-8rem)] items-center justify-center px-4 text-center text-slate-400">
        Submission result not found.
      </main>
    );
  }

  const accepted = result.status === "accepted";
  const systemError = result.status === "system_error";
  const inProgress = result.status === "pending" || result.status === "running";

  return (
    <main className="min-h-[calc(100vh-8rem)] bg-slate-950 px-4 py-8 text-slate-100 sm:px-6 lg:px-10">
      <div className="mx-auto max-w-6xl">
        {error && (
          <p className="mb-4 text-sm text-amber-300">
            Could not refresh submission status: {error.message}
          </p>
        )}
        <div className="mb-8 flex flex-wrap items-center justify-between gap-4">
          <div>
            <Link
              href={`/problems/${encodeURIComponent(result.problem_id)}`}
              className="text-sm font-medium text-slate-400 transition-colors hover:text-cyan-400"
            >
              ← Back to problem
            </Link>
            <p className="mt-5 text-sm font-semibold uppercase tracking-[0.2em] text-cyan-400">
              Submission result
            </p>
            <h1 className="mt-2 text-3xl font-bold tracking-tight text-white sm:text-4xl">
              {result.problem_title}
            </h1>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900 px-4 py-3 text-right">
            <p className="text-xs uppercase tracking-wide text-slate-500">
              Submission ID
            </p>
            <p className="mt-1 font-mono text-sm text-slate-300">
              {result.submission_id}
            </p>
          </div>
        </div>

        <section className="mb-6 grid gap-4 sm:grid-cols-3">
          <div
            className={`rounded-2xl border p-5 ${
              inProgress
                ? "border-cyan-500/20 bg-cyan-500/10"
                : systemError
                  ? "border-amber-500/20 bg-amber-500/10"
                  : accepted
                    ? "border-emerald-500/20 bg-emerald-500/10"
                    : "border-rose-500/20 bg-rose-500/10"
            }`}
          >
            <div className="flex items-center gap-3">
              {inProgress ? (
                <LoaderCircle className="size-5 animate-spin text-cyan-400" />
              ) : systemError ? (
                <TriangleAlert className="size-5 text-amber-400" />
              ) : accepted ? (
                <CheckCircle2 className="size-5 text-emerald-400" />
              ) : (
                <XCircle className="size-5 text-rose-400" />
              )}
              <p
                className={`text-sm font-medium ${
                  inProgress
                    ? "text-cyan-300"
                    : systemError
                      ? "text-amber-300"
                      : accepted
                        ? "text-emerald-300"
                        : "text-rose-300"
                }`}
              >
                {result.status.replaceAll("_", " ")}
              </p>
            </div>
            <p className="mt-3 text-2xl font-bold text-white">
              {inProgress
                ? "Evaluation in progress"
                : systemError
                  ? "Judge unavailable"
                  : `${result.passed_tests}/${result.total_tests} tests passed`}
            </p>
          </div>
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="flex items-center gap-3">
              <Clock3 className="size-5 text-cyan-400" />
              <p className="text-sm font-medium text-slate-300">
                Execution time
              </p>
            </div>
            <p className="mt-3 text-2xl font-bold text-white">
              {result.execution_time_ms} ms
            </p>
          </div>
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="flex items-center gap-3">
              <Code2 className="size-5 text-violet-400" />
              <p className="text-sm font-medium text-slate-300">Language</p>
            </div>
            <p className="mt-3 text-2xl font-bold text-white">
              {result.language}
            </p>
          </div>
        </section>

        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
          <section className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
            <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
              <div>
                <h2 className="font-semibold text-white">Submitted code</h2>
                <p className="mt-1 text-xs text-slate-500">
                  Source submitted to the judge
                </p>
              </div>
              <span className="rounded-md bg-slate-800 px-2 py-1 text-xs text-slate-400">
                {result.language}
              </span>
            </div>
            <pre className="min-h-80 overflow-x-auto bg-slate-950 p-5 text-sm leading-6 text-slate-300">
              <code>{result.code}</code>
            </pre>
          </section>

          <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="mb-5 flex items-center gap-3">
              <Info className="size-5 text-amber-400" />
              <div>
                <h2 className="font-semibold text-white">Evaluation summary</h2>
                <p className="mt-1 text-xs text-slate-500">Live judge result</p>
              </div>
            </div>
            <p className="leading-7 text-slate-300">
              {systemError
                ? (result.message ??
                  "The judge could not evaluate this submission. Please try again later.")
                : inProgress
                  ? (result.message ??
                    "The judge is evaluating your submission.")
                  : result.status === "accepted"
                    ? "All test cases passed."
                    : result.status === "wrong_answer"
                      ? "The submitted output did not match one or more expected results."
                      : result.status === "runtime_error"
                        ? "The submitted code raised an error or could not be executed."
                        : "The submission exceeded the configured execution time limit."}
            </p>
          </section>
        </div>

        <section className="mt-6 overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
          <div className="border-b border-slate-800 px-5 py-4">
            <h2 className="font-semibold text-white">Test results</h2>
            <p className="mt-1 text-xs text-slate-500">
              Results returned by the submission detail endpoint
            </p>
          </div>
          {result.tests.length === 0 ? (
            <p className="px-5 py-6 text-sm text-slate-400">
              {inProgress
                ? "Test results will appear here when evaluation is complete."
                : systemError
                  ? "No test results are available because the judge could not evaluate this submission."
                  : "No individual test results were returned."}
            </p>
          ) : (
            <div className="divide-y divide-slate-800">
              {result.tests.map((test) => (
                <div
                  key={test.name}
                  className="grid gap-4 px-5 py-5 md:grid-cols-[1.2fr_1fr_1fr_auto] md:items-center"
                >
                  <div className="flex items-start gap-3">
                    {test.passed ? (
                      <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-emerald-400" />
                    ) : (
                      <XCircle className="mt-0.5 size-5 shrink-0 text-rose-400" />
                    )}
                    <div>
                      <p className="font-medium text-white">{test.name}</p>
                      <p className="mt-1 text-xs text-slate-500">
                        {test.input}
                      </p>
                    </div>
                  </div>
                  <div>
                    <p className="text-xs uppercase tracking-wide text-slate-500">
                      Expected
                    </p>
                    <p className="mt-1 font-mono text-sm text-slate-300">
                      {test.expected}
                    </p>
                  </div>
                  <div>
                    <p className="text-xs uppercase tracking-wide text-slate-500">
                      Actual
                    </p>
                    <p className="mt-1 font-mono text-sm text-slate-300">
                      {test.actual}
                    </p>
                  </div>
                  <div className="text-left md:text-right">
                    <p className="text-sm font-medium text-slate-300">
                      {test.passed ? "Passed" : "Failed"}
                    </p>
                    <p className="mt-1 text-xs text-slate-500">{test.time}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
