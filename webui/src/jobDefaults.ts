// How many of a job's tasks the service runs at a time when the job does not say: the service's default for
// `max_concurrency` (SP-GEVANNI-88). A new job starts at it, and a job without it is shown and waited for with it.
export const DEFAULT_MAX_CONCURRENCY = 8
