// Until the first list arrives there is no count to show; a known nonzero count stays visible during a refresh
// (SP-GEVANNI-128).
export function HistoryCount({ count, loading, className }: { count: number; loading: boolean; className: string }) {
  return count > 0 || !loading ? <>{' '}<span className={className}>{count}</span></> : null
}
