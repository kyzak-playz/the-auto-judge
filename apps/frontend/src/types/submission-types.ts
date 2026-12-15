export type SubmissionStartResponse = {
  submission_id: string;
  status: "queued";
  socket_token?: string | null;
};

export type SubmissionTestResult = {
  name: string;
  input: string;
  expected: string;
  actual: string;
  passed: boolean;
  time: string;
};

export type SubmissionStatus =
  | "pending"
  | "running"
  | "accepted"
  | "wrong_answer"
  | "runtime_error"
  | "time_limit_exceeded"
  | "system_error";

export type SubmissionResultStatus = Exclude<
  SubmissionStatus,
  "pending" | "running"
>;

export type SubmissionResult = {
  submission_id: string;
  status: SubmissionResultStatus;
  passed_tests: number;
  total_tests: number;
  execution_time_ms: number;
  tests: SubmissionTestResult[];
  message?: string | null;
};

export type SubmissionDetail = Omit<SubmissionResult, "status"> & {
  status: SubmissionStatus;
  problem_id: string;
  problem_title: string;
  code: string;
  language: string;
  submitted_at: string;
};

export type SubmissionListItem = {
  submission_id: string;
  problem_id: string;
  problem_title: string;
  status: SubmissionStatus;
  submitted_at: string;
  language: string;
  passed_tests: number;
  total_tests: number;
};

export type SubmissionSocketUpdate =
  | {
      status: "running";
      progress: number;
      message: string;
    }
  | {
      status: "failed";
      progress: number;
      message: string;
    }
  | {
      status: "completed";
      progress: 100;
      result: SubmissionResult;
    };
