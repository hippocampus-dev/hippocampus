import { invoke } from "@tauri-apps/api/core";

export async function executeAutomation(
  parameters: {
    template: string;
    csv: string;
    fileName: string;
    concurrency?: number;
    timeout?: number;
    responseTimeoutSeconds: number;
  },
  signal: AbortSignal,
): Promise<string> {
  const executionId = crypto.randomUUID();
  const cancel = () => {
    invoke("cancel_execute_automation", { executionId });
  };
  signal.addEventListener("abort", cancel, { once: true });
  if (signal.aborted) {
    cancel();
  }
  try {
    return await invoke("execute_automation", { executionId, ...parameters });
  } finally {
    signal.removeEventListener("abort", cancel);
  }
}
