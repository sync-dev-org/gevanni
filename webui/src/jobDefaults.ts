// How many of a job's tasks the service runs at a time when the job does not say: the service's default for
// `max_concurrency` (SP-GEVANNI-88). A new job starts at it, and a job without it is shown and waited for with it.
export const DEFAULT_MAX_CONCURRENCY = 8
// How many tasks a job without a matrix makes of its parameters when the job does not say: the service's default for
// `iterations` (SP-GEVANNI-42). A new job starts at it, and a job without it is shown and edited with it.
export const DEFAULT_ITERATIONS = 1
