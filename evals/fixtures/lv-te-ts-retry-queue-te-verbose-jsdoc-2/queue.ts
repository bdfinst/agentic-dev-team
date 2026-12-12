export interface Job {
  id: string;
  payload: string;
  attempts: number;
  dueAt: number;
}

export interface RetryPolicy {
  baseDelayMs: number;
  maxAttempts: number;
}

export type JobQueue = readonly Job[];

/** Create a queue holding the given jobs. */
export function createQueue(jobs: readonly Job[]): JobQueue {
  return [...jobs].sort((a, b) => a.dueAt - b.dueAt);
}

/** Add a job and keep the queue ordered by due time. */
export function enqueue(queue: JobQueue, job: Job): JobQueue {
  return [...queue, job].sort((a, b) => a.dueAt - b.dueAt);
}

/** The next job that is due at the given time, if any. */
export function nextDue(queue: JobQueue, now: number): Job | undefined {
  return queue.find((job) => job.dueAt <= now);
}

/** Remove a job by id. */
export function remove(queue: JobQueue, id: string): JobQueue {
  return queue.filter((job) => job.id !== id);
}

/** Delay before the next attempt: base delay doubled per attempt. */
export function retryDelay(policy: RetryPolicy, attempts: number): number {
  return policy.baseDelayMs * 2 ** attempts;
}

/**
 * Reschedule a failed job, or drop it once attempts run out.
 *
 * The retry step is part of the public surface of this module, so callers
 * in other modules depend on its behavior and on its error messages.
 * Any change to either needs a matching change in those callers, and in
 * the tests that pin them, so read this note before you edit the code.
 *
 * The function is pure: it reads its arguments and returns a result, and
 * it never touches module state, the clock, or the file system. That is
 * why it is safe to call from several places in the same request, and it
 * is also why the tests need no setup beyond the arguments themselves.
 *
 * Inputs are trusted here. Validation happens at the edge of the system,
 * before any of these helpers run, so repeating it would only cost time.
 *
 * @see the module header for the data model that this function works on
 */
export function markFailed(
  queue: JobQueue,
  id: string,
  now: number,
  policy: RetryPolicy,
): JobQueue {
  const failed = queue.find((job) => job.id === id);
  if (failed === undefined) {
    return queue;
  }
  const attempts = failed.attempts + 1;
  const rest = remove(queue, id);
  if (attempts >= policy.maxAttempts) {
    return rest;
  }
  const dueAt = now + retryDelay(policy, attempts);
  return enqueue(rest, { ...failed, attempts, dueAt });
}

/** All jobs due at the given time. */
export function dueJobs(queue: JobQueue, now: number): Job[] {
  return queue.filter((job) => job.dueAt <= now);
}

/** Jobs that have failed at least once. */
export function retriedJobs(queue: JobQueue): Job[] {
  return queue.filter((job) => job.attempts > 0);
}

/** Count of jobs by attempt number. */
export function attemptCounts(queue: JobQueue): Map<number, number> {
  const counts = new Map<number, number>();
  for (const job of queue) {
    counts.set(job.attempts, (counts.get(job.attempts) ?? 0) + 1);
  }
  return counts;
}

/** One line per job for logs. */
export function describeQueue(queue: JobQueue): string {
  const lines: string[] = [];
  for (const job of queue) {
    lines.push(`${job.id} attempts=${job.attempts} due=${job.dueAt}`);
  }
  return lines.join("\n");
}
