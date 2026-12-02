// Name mapping between the TS SDK and the Python SDK.

const PY_KEYWORDS = new Set([
  'False', 'None', 'True', 'and', 'as', 'assert', 'async', 'await', 'break', 'class', 'continue',
  'def', 'del', 'elif', 'else', 'except', 'finally', 'for', 'from', 'global', 'if', 'import', 'in',
  'is', 'lambda', 'nonlocal', 'not', 'or', 'pass', 'raise', 'return', 'try', 'while', 'with', 'yield',
])

// Attributes of pydantic's BaseModel that a field must not shadow.
const MODEL_RESERVED = new Set([
  'construct', 'copy', 'dict', 'from_orm', 'json', 'parse_file', 'parse_obj', 'parse_raw', 'schema',
  'schema_json', 'update_forward_refs', 'validate', 'model_config', 'model_fields', 'model_extra',
  'model_fields_set', 'model_computed_fields',
])

/**
 * camelCase / PascalCase / kebab / bracketed keys → snake_case.
 * Digits stay inside a lowercase word (`n8nWebhook` → `n8n_webhook`, `sign3g` → `sign3g`).
 * Acronym runs stay one word (`imageProfileURL` → `image_profile_url`,
 * `employeeIDs` → `employee_ids`, `HTMLParser` → `html_parser`).
 */
export function snake(name) {
  const words = []
  const re = /[A-Z]{2,}s(?![a-z])[0-9]*|[A-Z]+(?![a-z])[0-9]*|[A-Z]?[a-z][a-z0-9]*|[0-9]+/g
  for (const part of String(name).split(/[^A-Za-z0-9]+/)) {
    if (!part) continue
    const found = part.match(re)
    if (found) words.push(...found)
  }
  return words.map((w) => w.toLowerCase()).join('_')
}

/** A snake_case name that is a valid Python identifier (keywords get a trailing `_`). */
export function pyIdent(name) {
  let id = snake(name)
  if (!id) id = 'value'
  if (/^[0-9]/.test(id)) id = `_${id}`
  if (PY_KEYWORDS.has(id)) id = `${id}_`
  return id
}

/** Field name for a pydantic model: also avoids BaseModel attributes. */
export function pyFieldName(name) {
  let id = pyIdent(name)
  if (MODEL_RESERVED.has(id) || id.startsWith('model_')) id = `${id}_`
  if (id.startsWith('_')) id = `f${id}`
  return id
}

/** Python module name for a TS file stem (`employee-google-calendar` → `employee_google_calendar`). */
export function pyModuleName(stem) {
  return pyIdent(stem)
}

/**
 * Whether SesameModel's `alias_generator=to_camel` maps `field` back to `key` on its own.
 * Only plain lowerCamel keys without digits or acronyms qualify, where every pydantic
 * version agrees; anything else gets an explicit `alias=`.
 */
export function aliasIsImplicit(key, field) {
  if (!/^[a-z]+(?:[A-Z][a-z]+)*$/.test(key)) return false
  const camel = field.replace(/_([a-z])/g, (_, c) => c.toUpperCase())
  return camel === key
}

export function pyStr(value) {
  // JSON string syntax is valid Python except for the two JS line separators.
  return JSON.stringify(value).replace(/[\u2028\u2029]/g, (c) => `\\u${c.charCodeAt(0).toString(16)}`)
}
