// A job's matrix (SP-GEVANNI-44) as the form writes it (SP-GEVANNI-166): axes of one field and its values, or of several
// fields and their value sets. A value of null keeps the field at the job's value. A value the person has yet to enter
// is undefined while the form holds it, and so is, for a field with choices, any value other than its choices. The form
// sends no job until each one is entered or removed.
export type FieldAxis = { field: string; values: unknown[] }
export type GroupAxis = { fields: string[]; value_set: unknown[][] }
export type Axis = FieldAxis | GroupAxis

export const isGroup = (axis: Axis): axis is GroupAxis => 'fields' in axis
export const fieldsOf = (axis: Axis) => isGroup(axis) ? axis.fields : [axis.field]
export const rowsOf = (axis: Axis) => isGroup(axis) ? axis.value_set : axis.values.map(value => [value])
export const sizeOf = (axis: Axis) => isGroup(axis) ? axis.value_set.length : axis.values.length

const isList = (value: unknown): value is unknown[] => Array.isArray(value)
const isText = (value: unknown): value is string => typeof value === 'string'

// The axes of a job's matrix, or null for a matrix of another shape, which the form keeps as it is until the person
// varies a field. A job without a matrix has no axes.
export function axesOf(matrix: unknown): Axis[] | null {
  if (matrix == null) return []
  if (typeof matrix !== 'object' || (matrix as { mode?: unknown }).mode !== 'cartesian') return null
  const axes = (matrix as { axes?: unknown }).axes
  if (!isList(axes)) return null
  const shown: Axis[] = []
  for (const axis of axes) {
    const { field, values, fields, value_set: sets } = (axis && typeof axis === 'object' ? axis : {}) as Record<string, unknown>
    if (isText(field) && isList(values) && fields === undefined && sets === undefined) shown.push({ field, values })
    else if (isList(fields) && fields.length > 0 && fields.every(isText) && isList(sets) && sets.every(set => isList(set) && set.length === fields.length) && field === undefined && values === undefined) shown.push({ fields, value_set: sets as unknown[][] })
    else return null
  }
  return shown
}

// The matrix a job holds for the axes: none when no field varies.
export const matrixOf = (axes: Axis[]) => axes.length > 0 ? { mode: 'cartesian' as const, axes } : undefined

export const indexOfField = (axes: Axis[], field: string) => axes.findIndex(axis => fieldsOf(axis).includes(field))

// The field varies from now on, starting from the value it had.
export const vary = (axes: Axis[], field: string, value: unknown): Axis[] => [...axes, { field, values: [value] }]

// The field no longer varies. A table keeps its other fields; one left alone varies over its column again.
export function unvary(axes: Axis[], field: string): Axis[] {
  return axes.flatMap(axis => {
    if (!fieldsOf(axis).includes(field)) return [axis]
    if (!isGroup(axis)) return []
    const column = axis.fields.indexOf(field)
    const fields = axis.fields.filter(name => name !== field)
    const sets = axis.value_set.map(set => set.filter((_, index) => index !== column))
    return [fields.length === 1 ? { field: fields[0], values: sets.map(set => set[0]) } : { fields, value_set: sets }]
  })
}

// The axes of the two fields become one table in the place of the earlier one: its fields, then the later one's, and
// row by row their values side by side. A shorter axis takes the job's value in the rows it lacks.
export function group(axes: Axis[], field: string, other: string): Axis[] {
  const [first, second] = [indexOfField(axes, field), indexOfField(axes, other)].sort((a, b) => a - b)
  if (first === -1 || first === second) return axes
  const [a, b] = [axes[first], axes[second]]
  const [rowsA, rowsB] = [rowsOf(a), rowsOf(b)]
  const blank = (axis: Axis) => fieldsOf(axis).map(() => null)
  const sets = Array.from({ length: Math.max(rowsA.length, rowsB.length) }, (_, index) => [...(rowsA[index] ?? blank(a)), ...(rowsB[index] ?? blank(b))])
  const merged: GroupAxis = { fields: [...fieldsOf(a), ...fieldsOf(b)], value_set: sets }
  return axes.flatMap((axis, index) => index === first ? [merged] : index === second ? [] : [axis])
}

// The table at `index` becomes one axis for each of its fields, over the field's column.
export function ungroup(axes: Axis[], index: number): Axis[] {
  return axes.flatMap((axis, at) => at !== index || !isGroup(axis) ? [axis] : axis.fields.map((field, column) => ({ field, values: axis.value_set.map(set => set[column]) })))
}

export const replaceAxis = (axes: Axis[], index: number, axis: Axis) => axes.map((item, at) => at === index ? axis : item)

// The choices a field's values are chosen from, or null for a field whose values are typed.
export type ChoicesOf = (field: string) => unknown[] | null

// Whether a value waits for the person: one yet to be entered, or, in a field with choices, one other than its choices,
// such as a job put back into the form can hold. A value of null keeps the job's value and waits for nothing.
export const waits = (value: unknown, choices: unknown[] | null) => value === undefined || (value !== null && choices !== null && !choices.includes(value))

// Whether a value waits for the person, or an axis has no value yet.
export const incomplete = (axes: Axis[], choicesOf: ChoicesOf) => axes.some(axis => sizeOf(axis) === 0 || rowsOf(axis).some(set => set.some((value, column) => waits(value, choicesOf(fieldsOf(axis)[column])))))

// How many tasks the job makes: the product of the axes' sizes, or its iterations without a matrix (SP-GEVANNI-42).
export function taskCount(axes: Axis[], iterations: number) {
  const sizes = axes.map(sizeOf)
  return { sizes, count: sizes.length > 0 ? sizes.reduce((product, size) => product * size, 1) : iterations }
}
