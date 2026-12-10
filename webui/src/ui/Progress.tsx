import { Progress as BaseProgress } from '@base-ui/react/progress'

// A progress line (Base UI's Progress, as SP-GEVANNI-94 has it). Without a value it claims no amount, and a short stretch
// sweeps along the track. `label` names it, and `valueText` is what assistive technology reads as its value, in the
// display language.
export function Progress({ value = null, label, valueText, className = '' }: { value?: number | null; label: string; valueText: string; className?: string }) {
  return <BaseProgress.Root value={value} aria-label={label} getAriaValueText={() => valueText} className={`ui-progress ${className}`}>
    <BaseProgress.Track className="ui-progress-track"><BaseProgress.Indicator className="ui-progress-indicator" /></BaseProgress.Track>
  </BaseProgress.Root>
}
