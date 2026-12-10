import type { Issue } from './types'

// A validation issue's field as the job JSON names it, `elements[0].frontal_image_url`, the way gevanni's rule messages
// name it (`_field_name` in `gevanni.core.errors`, SP-GEVANNI-165).
const fieldName = (location: (string | number)[]) =>
  location.reduce<string>((name, part) => typeof part === 'number' ? `${name}[${part}]` : name ? `${name}.${part}` : part, '')

// A validation issue from the REST API as one line: the field it concerns, then its message. An issue that names no
// field shows only its message. The field name stays a text node of its own, as a value apart from the WebUI's words.
export function IssueLine({ issue }: { issue: Issue }) {
  return <p>{issue.location?.length ? <>{fieldName(issue.location)}: </> : null}{issue.message}</p>
}
