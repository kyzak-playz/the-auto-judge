"use server";

export async function getSubmissionSocketUrl(
  submissionId: string,
  socketToken?: string | null
): Promise<string> {
  const backendUrl = process.env.BACKEND_URL;
  if (!backendUrl) {
    throw new Error("BACKEND_URL must be configured for submission sockets.");
  }

  const socketUrl = new URL(
    `/api/v1/submission/${encodeURIComponent(submissionId)}/ws`,
    backendUrl
  );
  socketUrl.protocol = socketUrl.protocol === "https:" ? "wss:" : "ws:";
  if (socketToken) {
    socketUrl.searchParams.set("token", socketToken);
  }

  return socketUrl.toString();
}
