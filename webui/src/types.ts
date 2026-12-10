export type Parameters = Record<string, unknown>
export type InputDescriptor = { digest: string; filename: string; mime_type: string }
export type Job = {
  app_id: string
  parameters: Parameters
  iterations?: number
  max_concurrency?: number
  matrix_axes?: unknown
}
export type Issue = { location: (string | number)[] | null; message: string }
// A failure record of the REST API. A failure after the provider accepted the generation holds the failure that caused it.
export type Failure = { type: string; message?: string; issues?: Issue[]; cause?: Failure | null; [key: string]: unknown }
export type Artifact = { number: number; digest: string; mime_type: string | null; size_bytes: number; extension_hint?: string | null; url: string; filename?: string }
export type Receipt = { number: number; receipt: { destination: string; metadata: unknown } }
export type GenerationResult = {
  status: string
  request_id?: string | null
  metadata?: Record<string, unknown>
  reference?: Record<string, unknown>
}
// One try at a task's generation; `started_at` is when the service began it.
export type TaskAttempt = { started_at?: string | null; [key: string]: unknown }
export type Task = {
  number: number
  label?: Record<string, unknown> | null
  status: string
  parameters?: Parameters
  attempts?: TaskAttempt[]
  provider_result?: GenerationResult | null
  artifacts: (Artifact | Receipt)[]
  error: Failure | null
  cancellation?: { result: GenerationResult | null; error: Failure | null } | null
  helper_warnings?: { message: string }[]
}
export type Trial = {
  id: string
  provider: string
  model?: string
  job?: Job
  accepted_at: string | null
  status: string
  tasks: Task[]
}
// The service's settings (SP-GEVANNI-139). `active` is the store the running service uses and `source` how it was
// chosen when it started: the store location option of `gev serve`, the location saved in Settings, or the default.
export type StoreSource = 'option' | 'settings' | 'default'
export type Settings = { language: string | null; store_dir: { saved: string | null; active: string; source: StoreSource } }
// A PUT saves only the settings it names; null clears one.
export type SettingsChange = { language?: string | null; store_dir?: string | null }
