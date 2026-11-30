export type Parameters = Record<string, unknown>
export type InputDescriptor = { digest: string; filename: string; mime_type: string }
export type Job = {
  app_id: string
  parameters: Parameters
  output_dir: string
  slug: string
  version?: number
  iterations?: number
  max_concurrency?: number
  matrix_axes?: unknown
}

export type Issue = { location: (string | number)[] | null; message: string }
export type Failure = { type: string; message?: string; issues?: Issue[]; [key: string]: unknown }
export type Artifact = { path: string; mime_type: string }
export type GenerationResult = {
  status: string
  request_id?: string | null
  artifacts: Artifact[]
  metadata?: Record<string, unknown>
  reference?: Record<string, unknown>
  receipt?: { path: string | null; destination: string; metadata: unknown } | null
}
export type Generation = {
  iteration: number | null
  cell: number | null
  status?: string | null
  finished: boolean
  skipped: boolean
  result?: GenerationResult | null
  error: Failure | null
  cancellation?: { result: GenerationResult | null; error: Failure | null } | null
  helper_warnings?: { path: string; message: string }[]
}
export type Trial = {
  id: string
  provider: string
  model?: string
  job?: Job
  accepted_at: string | null
  status: string
  generations: Generation[]
  error?: Failure | null
}
