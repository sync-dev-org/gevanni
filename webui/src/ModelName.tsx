// A model ID as one piece of text, with the leading owner of a path-like ID (`kotoba-technologies/`) set back so the
// model's own name reads first. The text content stays the exact ID.
export function ModelName({ id }: { id: string }) {
  const slash = id.indexOf('/')
  if (slash <= 0 || slash === id.length - 1) return <span className="model-name">{id}</span>
  return <span className="model-name"><span className="model-owner">{id.slice(0, slash + 1)}</span>{id.slice(slash + 1)}</span>
}
