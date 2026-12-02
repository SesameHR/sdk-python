// Python signature + body for one TS method.

import ts from 'typescript'
import { pyIdent, pyStr } from './naming.mjs'
import { Translator, Untranslatable } from './translate.mjs'

const F = ts.TypeFlags
// Names the generated bodies use at runtime: a keyword argument must not shadow them,
// so a member called `list` becomes `list_`.
const RESERVED_LOCALS = new Set([
  'self', 'extra', 'encode', 'omit_unset', 'UNSET', 'parse', 'coalesce', 'js_get', 'js_string', 'is_nullish',
  'join_list_filters', 'list', 'dict', 'str', 'bool', 'int', 'float', 'isinstance',
])

/**
 * Lay out the Python parameters for a TS method.
 *
 * - primitives, arrays, free-form dicts, `unknown`, Blob → positional, in TS order;
 * - `*Params` objects with known members → keyword-only arguments (snake_case),
 *   mapped back to the TS keys; an index signature adds `**extra`;
 * - FormData → keyword-only `data` / `files` (httpx multipart convention).
 *
 * An object whose members would collide with another argument stays a keyword-only dict.
 */
export function layoutParams(method) {
  const positional = []
  const kwobjs = []
  const kwdicts = []
  let formdata = null
  const taken = new Set()
  for (const p of method.params) {
    if (['primitive', 'array', 'dict', 'any', 'blob'].includes(p.kind)) {
      positional.push(p)
      taken.add(p.pyName)
    }
  }
  let extraOwner = null
  for (const p of method.params) {
    if (p.kind === 'formdata') {
      formdata = p
      taken.add('data').add('files')
    }
  }
  for (const p of method.params) {
    if (p.kind !== 'object') continue
    const names = p.props.map((prop) => {
      const n = pyIdent(prop.key)
      return RESERVED_LOCALS.has(n) ? `${n}_` : n
    })
    const clash =
      new Set(names).size !== names.length ||
      names.some((n) => taken.has(n) || n.startsWith('_')) ||
      (p.hasIndex && extraOwner)
    if (clash) {
      kwdicts.push(p)
      taken.add(p.pyName)
      continue
    }
    names.forEach((n) => taken.add(n))
    if (p.hasIndex) extraOwner = p
    kwobjs.push({ param: p, props: p.props.map((prop, i) => ({ ...prop, pyName: names[i] })) })
  }
  return { positional, kwobjs, kwdicts, formdata, extraOwner }
}

/** Python literal for a JS default (`all = false`), or null when it needs code. */
function literalDefault(node) {
  if (!node) return null
  const k = ts.SyntaxKind
  if (node.kind === k.TrueKeyword) return 'True'
  if (node.kind === k.FalseKeyword) return 'False'
  if (node.kind === k.NullKeyword) return 'None'
  if (node.kind === k.NumericLiteral) return node.text
  if (node.kind === k.StringLiteral) return pyStr(node.text)
  return null
}

const BUILTIN_TYPES = ['list', 'dict', 'str', 'bool', 'float', 'int', 'bytes', 'type']

/**
 * Inside a class with a method called `list` (or `dict`, `type`, ...), an annotation
 * `list[str]` names that method for type checkers. Qualify such builtins as
 * `builtins.list` (outside string literals).
 */
export function qualifyBuiltins(annotation, classNames, imports) {
  const clashing = BUILTIN_TYPES.filter((b) => classNames.has(b))
  if (!clashing.length) return annotation
  const re = new RegExp(`(?<![\\w.])(${clashing.join('|')})(?![\\w])`, 'g')
  const out = annotation.split(/("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')/).map((part, i) => (i % 2 ? part : part.replace(re, 'builtins.$1'))).join('')
  if (out !== annotation) imports.std.add('builtins')
  return out
}

/** Apply qualifyBuiltins to the annotation of a `name: type = default` signature item. */
function qualifyParam(item, classNames, imports) {
  const m = item.match(/^(\*{0,2}\w+): (.*?)( = .*)?$/)
  if (!m) return item
  return `${m[1]}: ${qualifyBuiltins(m[2], classNames, imports)}${m[3] ?? ''}`
}

function isVoidType(type) {
  return !!(type.flags & (F.Void | F.Undefined))
}

function docLines(text, indent) {
  return text.split('\n').map((l) => (l.trim() ? `${indent}${l}` : ''))
}

function cleanDoc(text) {
  return text
    .replace(/\{@link\s+([^}|\s]+)(?:[\s|]+([^}]*))?\}/g, (_, a, b) => (b ? b.trim() : a))
    .replace(/\\/g, '\\\\')
    .replace(/"""/g, '\\"\\"\\"')
    .trim()
}

/** Docstring: the method JSDoc, then one line per keyword argument that has docs. */
function methodDoc(method, layout, override) {
  const parts = []
  if (method.doc) parts.push(cleanDoc(method.doc))
  for (const tag of method.tags) {
    if (tag.name === 'deprecated') parts.push(`Deprecated: ${cleanDoc(tag.text) || 'see the TS SDK.'}`)
  }
  const argDocs = []
  for (const { props } of layout.kwobjs) {
    for (const prop of props) if (prop.doc) argDocs.push(`${prop.pyName}: ${cleanDoc(prop.doc).replace(/\s*\n\s*/g, ' ')}`)
  }
  if (layout.formdata) argDocs.push('data / files: multipart fields and files (httpx `data=` / `files=` convention).')
  if (argDocs.length) parts.push(['Args:', ...argDocs.map((d) => `    ${d}`)].join('\n'))
  if (override) parts.push('Hand-written override (scripts/gen_private/overrides).')
  return parts.join('\n\n')
}

/**
 * Generate one method. Returns { lines, imports, flagged? }.
 * `overrideText`, when present, replaces the generated def (signature + body).
 */
export function genMethod(method, module, mapper, imports, helperNames, overrideBody = null) {
  const classNames = new Set([...module.methods.map((m) => m.pyName), ...module.helpers.map((h) => h.pyName)])
  const layout = layoutParams(method)
  const sig = ['self']
  for (const p of layout.positional) {
    const t = p.kind === 'blob' ? (imports.base.add('FileContent'), 'FileContent') : mapper.pyDefined(p.type, 'param', imports)
    const literal = literalDefault(p.jsInit)
    if (literal) sig.push(`${p.pyName}: ${t} = ${literal}`)
    else if (p.optional) {
      imports.unset.add('UNSET')
      sig.push(`${p.pyName}: ${t} = UNSET`)
    } else sig.push(`${p.pyName}: ${t}`)
  }
  const kw = []
  for (const { props } of layout.kwobjs) {
    for (const prop of props) {
      const t = mapper.pyDefined(prop.type, 'param', imports)
      if (prop.optional) {
        imports.unset.add('UNSET')
        kw.push(`${prop.pyName}: ${t} = UNSET`)
      } else kw.push(`${prop.pyName}: ${t}`)
    }
  }
  for (const p of layout.kwdicts) {
    imports.typing.add('Any')
    if (p.optional) {
      imports.unset.add('UNSET')
      kw.push(`${p.pyName}: dict[str, Any] = UNSET`)
    } else kw.push(`${p.pyName}: dict[str, Any]`)
  }
  if (layout.formdata) {
    imports.typing.add('Any')
    kw.push('data: dict[str, Any] | None = None', 'files: Any = None')
  }
  if (kw.length) sig.push('*', ...kw)
  if (layout.extraOwner) {
    imports.typing.add('Any')
    sig.push('**extra: Any')
  }

  // Return type: models are validated leniently (`parse`), everything else passes through.
  const retImports = { typing: new Set(), refs: new Set(), base: new Set(), typeVars: new Set(), unset: new Set(), extra: new Set() }
  const isVoid = isVoidType(method.returnType)
  let retPy = isVoid ? 'None' : mapper.py(method.returnType, 'return', retImports)
  const needsParse = [...retImports.refs].some((r) => {
    const [mod, name] = r.split(':')
    if (mod === 'sesamehr.types') return true
    return [...mapper.decls.values()].some((d) => d.kind === 'model' && d.module === mod && d.name === name)
  })
  for (const key of Object.keys(retImports)) for (const v of retImports[key]) imports[key].add(v)

  const env = new Map()
  for (const p of layout.positional) env.set(p.name, { kind: 'value', py: p.pyName })
  for (const p of layout.kwdicts) env.set(p.name, { kind: 'value', py: p.pyName })
  for (const { param, props } of layout.kwobjs) {
    env.set(param.name, { kind: 'kwobj', py: `_${param.pyName}`, props: new Map(props.map((p) => [p.key, p.pyName])), extra: param.hasIndex })
  }
  if (layout.formdata) env.set(layout.formdata.name, { kind: 'formdata' })

  const used = new Set()
  const helpers = new Map([...helperNames])
  const tr = new Translator({ env, helpers, used })
  const sigOut = sig.map((item) => qualifyParam(item, classNames, imports))
  const retOut = qualifyBuiltins(retPy, classNames, imports)
  const defLines = renderDef(method.pyName, sigOut, retOut, 1)
  if (!overrideBody && method.params.some((p) => p.jsPattern)) return { flagged: 'destructured parameter', layout, retPy, isVoid, defLines }
  let body
  const defaults = []
  try {
    if (overrideBody) {
      // Body-only override: keep the generated signature, docstring and kwarg dicts.
      const text = overrideBody.join('\n')
      for (const { param } of layout.kwobjs) if (new RegExp(`\\b_${param.pyName}\\b`).test(text)) used.add(param.name)
    }
    // JS defaults that are not plain literals are applied in the body (`params = {}`).
    for (const p of [...layout.positional, ...layout.kwdicts]) {
      if (p.jsInit && !literalDefault(p.jsInit)) {
        imports.unset.add('UNSET')
        defaults.push(`        if ${p.pyName} is UNSET:`, `            ${p.pyName} = ${tr.expr(p.jsInit)}`)
      }
    }
    for (const k of layout.kwobjs) if (k.param.jsInit) k.initPy = tr.expr(k.param.jsInit)
    body = overrideBody ?? tr.block(method.js.body.statements, 2, {
      isVoid,
      atTop: true,
      wrap: (v) => (needsParse ? `parse(${retPy}, ${v})` : v),
    })
  } catch (err) {
    if (err instanceof Untranslatable) return { flagged: err.message, layout, retPy, isVoid, defLines }
    throw err
  }
  if (method.overloads > 1 && !overrideBody) return { flagged: 'overloaded signature', layout, retPy, isVoid, defLines }
  if (needsParse) imports.base.add('parse')
  for (const r of tr.runtime) {
    if (r === 'UNSET' || r === 'omit_unset') imports.unset.add(r)
    else if (r === 'join_list_filters') imports.extra.add('join_list_filters')
    else imports.base.add(r)
  }

  const prelude = [...defaults]
  for (const { param, props, initPy } of layout.kwobjs) {
    if (!used.has(param.name)) continue
    const entries = props.map((p) => `${pyStr(p.key)}: ${p.pyName}`)
    if (param.hasIndex) entries.push('**extra')
    imports.unset.add('omit_unset')
    let suffix = ''
    if (initPy) suffix = ` or ${initPy}`
    else if (param.optional) {
      imports.unset.add('UNSET')
      suffix = ' or UNSET'
    }
    prelude.push(...wrapDict(`_${param.pyName}`, entries, suffix, 2))
  }

  const lines = []
  lines.push(...defLines)
  const doc = methodDoc(method, layout, !!overrideBody)
  if (doc) lines.push(...renderDocstring(doc, 2))
  lines.push(...prelude, ...body)
  if (lines[lines.length - 1].endsWith('"""') && !prelude.length && !body.length) lines.push('        return None')
  return { lines, layout, retPy, isVoid }
}

export function renderDef(name, sig, ret, indent) {
  const pad = '    '.repeat(indent)
  const oneLine = `${pad}def ${name}(${sig.join(', ')}) -> ${ret}:`
  if (oneLine.length <= 100) return [oneLine]
  return [`${pad}def ${name}(`, ...sig.map((s) => `${pad}    ${s}${s === '*' || s.startsWith('**') ? ',' : ','}`), `${pad}) -> ${ret}:`]
}

export function renderDocstring(text, indent) {
  const pad = '    '.repeat(indent)
  const lines = text.split('\n')
  if (lines.length === 1) return [`${pad}"""${lines[0]}"""`]
  return [`${pad}"""${lines[0]}`, ...docLines(lines.slice(1).join('\n'), pad), `${pad}"""`]
}

/** `name = omit_unset({...})<suffix>`, broken over several lines when long. */
function wrapDict(name, entries, suffix, indent) {
  const pad = '    '.repeat(indent)
  const line = `${pad}${name} = omit_unset({${entries.join(', ')}})${suffix}`
  if (line.length <= 100) return [line]
  return [`${pad}${name} = omit_unset({`, ...entries.map((e) => `${pad}    ${e},`), `${pad}})${suffix}`]
}

/** Private TS helpers (`companyPath(companyId)`) become `_company_path(self, company_id)`. */
export function genHelper(helper, helperNames, imports) {
  const env = new Map()
  for (const p of helper.params) env.set(p.name, { kind: 'value', py: p.pyName })
  const tr = new Translator({ env, helpers: helperNames, used: new Set() })
  const body = tr.block(helper.js.body.statements, 2, { isVoid: false, atTop: true, wrap: (v) => v })
  for (const r of tr.runtime) {
    if (r === 'UNSET' || r === 'omit_unset') imports.unset.add(r)
    else imports.base.add(r)
  }
  imports.typing.add('Any')
  const sig = ['self', ...helper.params.map((p) => `${p.pyName}: Any${p.optional ? ' = None' : ''}`)]
  return [...renderDef(helper.pyName, sig, 'Any', 1), ...body]
}
