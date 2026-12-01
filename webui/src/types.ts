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
export type Failure = { type: string; message?: string; issues?: Issue[]; [key: string]: unknown }
export type Artifact = { number: number; digest: string; mime_type: string | null; size_bytes: number; extension_hint?: string | null; url: string; filename?: string }
export type Receipt = { number: number; receipt: { destination: string; metadata: unknown } }
export type GenerationResult = {
  status: string
  request_id?: string | null
  metadata?: Record<string, unknown>
  reference?: Record<string, unknown>
}
export type Task = {
  number: number
  label?: Record<string, unknown> | null
  status: string
  parameters?: Parameters
  attempts?: unknown[]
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
