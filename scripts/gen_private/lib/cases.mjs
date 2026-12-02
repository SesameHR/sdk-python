// Contract cases for every generated method.
//
// Sample arguments come from the TS signature; the expected traffic and result come
// from running the published TS SDK itself on those arguments with a recording
// `fetch`. So each case states exactly what TS sends, and the Python runner proves
// the generated method sends the same.

import fs from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import ts from 'typescript'
import { GEN_DIR } from './load.mjs'
import { layoutParams } from './methods.mjs'

const F = ts.TypeFlags
const BLOB_B64 = Buffer.from('hello').toString('base64')
const BASE_URL = 'https://back-eu1.sesametime.com'
const CONFIG = { token: 'test-token', region: 'EU1', companyId: 'company-1', employeeId: 'employee-1' }
const DEFAULT_RESPONSE = { status: 200, json: { data: { id: 'sample-1' } } }
const BYTES_RESPONSE = { status: 200, bytes: BLOB_B64 }

function builtinName(type) {
  const sym = type.aliasSymbol ?? type.getSymbol()
  const file = sym?.declarations?.[0]?.getSourceFile().fileName ?? ''
  return file.includes('/typescript/lib/') ? sym.name : null
}

/** A JSON sample value for a TS type (`hint` names it: `startDate` → `"startDate-1"`). */
export function sample(checker, type, hint, depth = 0) {
  if (type.flags & F.Union) {
    const members = type.types.filter((t) => !(t.flags & (F.Undefined | F.Void | F.Null)))
    if (!members.length) return null
    // `true | false` is boolean.
    if (members.every((t) => t.flags & F.BooleanLiteral)) return true
    const literal = members.find((t) => t.flags & (F.StringLiteral | F.NumberLiteral))
    // Prefer a plain member over FormData/Blob (which only multipart helpers can carry).
    const plain = members.find((t) => !builtinName(t))
    return sample(checker, literal ?? plain ?? members[0], hint, depth)
  }
  if (type.flags & F.NonPrimitive) return { key: 'value-1' }
  if (type.flags & (F.String | F.TemplateLiteral | F.StringMapping)) return `${hint}-1`
  if (type.flags & F.Number) return 1
  if (type.flags & F.Boolean) return true
  if (type.flags & F.BooleanLiteral) return checker.typeToString(type) === 'true'
  if (type.flags & (F.StringLiteral | F.NumberLiteral)) return type.value
  if (type.flags & F.Null) return null
  if (type.flags & (F.Any | F.Unknown)) return `${hint}-1`
  if (type.flags & F.Object || type.flags & F.Intersection) {
    if (checker.isArrayType(type)) return [sample(checker, checker.getTypeArguments(type)[0], hint, depth + 1)]
    if (checker.isTupleType(type)) return checker.getTypeArguments(type).map((t, i) => sample(checker, t, `${hint}${i}`, depth + 1))
    const builtin = builtinName(type)
    if (builtin === 'Blob' || builtin === 'File') return { $blob: BLOB_B64 }
    if (builtin === 'FormData') return { $formData: [['name', 'name-1'], ['document', { $blob: BLOB_B64 }, 'document.txt']] }
    if (builtin === 'Date') return '2026-01-01T00:00:00.000Z'
    if (builtin) return {}
    if (depth > 3) return {}
    const out = {}
    const props = checker.getPropertiesOfType(type)
    for (const prop of props) {
      const decl = prop.valueDeclaration ?? prop.declarations?.[0]
      const t = decl ? checker.getTypeOfSymbolAtLocation(prop, decl) : checker.getTypeOfSymbol(prop)
      if (checker.getSignaturesOfType(t, ts.SignatureKind.Call).length) continue
      out[prop.name] = sample(checker, t, prop.name, depth + 1)
    }
    if (!props.length) {
      const info = checker.getIndexInfosOfType(type)[0]
      out.key = info ? sample(checker, info.type, 'key', depth + 1) : 'key-1'
    }
    return out
  }
  return `${hint}-1`
}

/** Turn case markers into the JS values the SDK expects (what the JS runner does). */
function resolveJs(value) {
  if (Array.isArray(value)) return value.map(resolveJs)
  if (value && typeof value === 'object') {
    if ('$blob' in value) return new Blob([Buffer.from(value.$blob, 'base64')], value.type ? { type: value.type } : {})
    if ('$formData' in value) {
      const fd = new FormData()
      for (const [k, v, filename] of value.$formData) {
        const resolved = resolveJs(v)
        if (filename !== undefined) fd.append(k, resolved, filename)
        else fd.append(k, resolved)
      }
      return fd
    }
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, resolveJs(v)]))
  }
  return value
}

/** Python twin of a JS sample (blobs → bytes). */
function toPy(value) {
  if (Array.isArray(value)) return value.map(toPy)
  if (value && typeof value === 'object') {
    if ('$blob' in value) return { $bytes: value.$blob }
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, toPy(v)]))
  }
  return value
}

function formDataToPy(fd) {
  const data = {}
  const files = {}
  for (const [k, v, filename] of fd.$formData) {
    if (v && typeof v === 'object' && '$blob' in v) {
      files[k] = filename !== undefined ? { $tuple: [filename, { $bytes: v.$blob }] } : { $bytes: v.$blob }
    } else data[k] = v
  }
  const out = {}
  if (Object.keys(data).length) out.data = data
  if (Object.keys(files).length) out.files = files
  return out
}

/**
 * Sample call for a method, in both shapes.
 * variant 'default' fills every parameter and member; 'minimal' only the required ones.
 * `drop` lists TS keys to leave out (members TS would serialize as `[object Object]`).
 */
function buildCall(checker, info, variant, drop, set = {}) {
  const { method } = info
  const layout = info.layout ?? layoutParams(method)
  const kwobjByName = new Map(layout.kwobjs.map((k) => [k.param.name, k]))
  const kwdictNames = new Set(layout.kwdicts.map((p) => p.name))
  const jsArgs = []
  const pyArgs = []
  const pyKwargs = {}
  const minimal = variant === 'minimal'
  for (const p of method.params) {
    if (minimal && p.optional) {
      jsArgs.push(undefined)
      continue
    }
    const t = p.definedType ?? p.type
    if (kwobjByName.has(p.name)) {
      const { props } = kwobjByName.get(p.name)
      const obj = {}
      for (const prop of props) {
        if (minimal && prop.optional) continue
        if (drop.has(prop.key)) continue
        const v = prop.key in set ? set[prop.key] : sample(checker, prop.type, prop.key, 1)
        if (v === undefined) continue
        obj[prop.key] = v
        pyKwargs[prop.pyName] = toPy(v)
      }
      if (p.hasIndex && !minimal && !drop.has('extraKey')) {
        obj.extraKey = 'extra-1'
        pyKwargs.extraKey = 'extra-1'
      }
      jsArgs.push(obj)
      continue
    }
    if (p.kind === 'formdata') {
      const fd = sample(checker, t, p.name)
      jsArgs.push(fd)
      Object.assign(pyKwargs, formDataToPy(fd))
      continue
    }
    let v
    if (p.kind === 'dict' || p.kind === 'any') {
      v = t.flags & (F.Any | F.Unknown) ? { key: 'value-1' } : sample(checker, t, p.name)
      // Free-form payloads are objects (a string would be spread key by key by TS).
      if (!v || typeof v !== 'object' || Array.isArray(v)) v = { key: 'value-1' }
      for (const k of drop) delete v[k]
    } else v = sample(checker, t, p.name)
    jsArgs.push(v)
    if (kwdictNames.has(p.name)) pyKwargs[p.pyName] = toPy(v)
    else pyArgs.push(toPy(v))
  }
  while (jsArgs.length && jsArgs[jsArgs.length - 1] === undefined) jsArgs.pop()
  if (jsArgs.includes(undefined)) return null
  return { jsArgs, pyArgs, pyKwargs }
}

function normalizeResult(value) {
  if (value === undefined) return undefined
  if (value instanceof ArrayBuffer) return { $bytes: Buffer.from(value).toString('base64') }
  if (ArrayBuffer.isView(value)) return { $bytes: Buffer.from(value.buffer, value.byteOffset, value.byteLength).toString('base64') }
  return JSON.parse(JSON.stringify(value))
}

function fakeResponse(spec) {
  if ('bytes' in spec) return new Response(Buffer.from(spec.bytes, 'base64'), { status: spec.status })
  if ('json' in spec) return new Response(JSON.stringify(spec.json), { status: spec.status, headers: { 'content-type': 'application/json' } })
  return new Response(spec.body ?? '', { status: spec.status })
}

async function capture(SesameSDK, jsPath, args, responses) {
  const requests = []
  const original = globalThis.fetch
  globalThis.fetch = async (url, init = {}) => {
    const spec = responses[Math.min(requests.length, responses.length - 1)]
    requests.push({ url: String(url), init })
    return fakeResponse(spec)
  }
  try {
    const sdk = new SesameSDK({ ...CONFIG })
    const parts = jsPath.split('.')
    let target = sdk
    for (const p of parts.slice(0, -1)) target = target[p]
    const result = await target[parts[parts.length - 1]](...args.map(resolveJs))
    return { requests, result }
  } catch (error) {
    return { requests, error }
  } finally {
    globalThis.fetch = original
  }
}

function expectedRequest({ url, init }) {
  const u = new URL(url)
  const out = { method: init.method ?? 'GET', url: `${u.origin}${u.pathname}`, query: [...u.searchParams.entries()] }
  const body = init.body
  if (body === undefined || body === null) out.json = null
  else if (typeof body === 'string') out.json = JSON.parse(body)
  else if (body instanceof FormData) {
    // Text parts serialize byte for byte the same in undici and httpx, so their values are
    // checked too; file parts by name (and filename when one was given).
    const needles = []
    for (const [k, v] of body.entries()) {
      if (typeof v === 'string') needles.push(`Content-Disposition: form-data; name="${k}"\r\n\r\n${v}\r\n`)
      else needles.push(v.name && v.name !== 'blob' ? `name="${k}"; filename="${v.name}"` : `name="${k}"`)
    }
    out.bodyContains = [...new Set(needles)]
  }
  return out
}

function loadCaseOverrides() {
  const file = path.join(GEN_DIR, 'overrides', 'cases.json')
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {}
}

function renderCases(cases) {
  return `[\n${cases.map((c) => `  ${JSON.stringify(c)}`).join(',\n')}\n]\n`
}

export async function buildCases({ sdk, ir, methodInfo }) {
  const { SesameSDK } = await import(pathToFileURL(path.join(sdk.dist, 'index.js')).href)
  const caseOverrides = loadCaseOverrides()
  const files = new Map()
  const issues = []
  const stats = { cases: 0, methods: 0, skipped: 0 }
  const checker = sdk.checker

  for (const acc of ir.accessors) {
    const targets = acc.kind === 'context'
      ? acc.context.fields.map((f) => ({ module: f.module, js: `${acc.tsName}.${f.tsName}`, py: `${acc.pyName}.${f.pyName}` }))
      : [{ module: acc.module, js: acc.tsName, py: acc.pyName }]
    const cases = []
    for (const target of targets) {
      for (const method of target.module.methods) {
        const info = methodInfo.get(`${target.module.pyModule}#${target.module.className}.${method.name}`)
        const pyPath = `${target.py}.${method.pyName}`
        const jsPath = `${target.js}.${method.name}`
        const ov = caseOverrides[pyPath] ?? {}
        if (info.status === 'flagged' || ov.skip) {
          stats.skipped++
          if (ov.skip) issues.push({ where: pyPath, reason: `no case: ${ov.skip}` })
          continue
        }
        const usesBytes = info.retPy === 'bytes' || /getArrayBuffer\(/.test(method.js.body.getText())
        const responses = ov.responses ?? [usesBytes ? BYTES_RESPONSE : DEFAULT_RESPONSE]
        let made = 0
        const seenArgs = new Set()
        // default: every argument and member; minimal: only the required ones; plus the
        // extra scenarios of overrides/cases.json (other responses, other argument values).
        const variants = [
          { name: 'default', base: 'default', responses },
          { name: 'minimal', base: 'minimal', responses },
          ...Object.entries(ov.extra ?? {}).map(([name, spec]) => ({
            name,
            base: spec.from ?? 'default',
            responses: spec.responses ?? responses,
            set: spec.set ?? {},
            extra: true,
          })),
        ]
        for (const { name: variant, base, responses: variantResponses, set, extra } of variants) {
          const drop = new Set()
          let call
          let run
          for (let attempt = 0; attempt < 5; attempt++) {
            call = buildCall(checker, info, base, drop, set)
            if (!call) break
            run = await capture(SesameSDK, jsPath, call.jsArgs, variantResponses)
            // TS stringifies a nested object in a query as `[object Object]`: leave such members out.
            const bad = run.requests.flatMap((r) => [...new URL(r.url).searchParams.entries()]).filter(([, v]) => v === '[object Object]')
            if (!bad.length) break
            for (const [k] of bad) {
              const key = k.replace(/\[\]$/, '')
              drop.add(key)
              issues.push({ where: `${pyPath}.${variant}`, reason: `\`${key}\` left out of the sample: TS sends an object as \`[object Object]\` in the query` })
            }
          }
          if (!call) continue
          const sig = JSON.stringify(call.jsArgs)
          if (!extra && seenArgs.has(sig)) continue
          seenArgs.add(sig)
          if (run.error && !run.requests.length) {
            issues.push({ where: `${pyPath}.${variant}`, reason: `TS threw before any request: ${run.error.message}` })
            continue
          }
          const c = {
            id: `${pyPath}.${variant}`,
            js: { call: jsPath, args: call.jsArgs },
            py: { call: pyPath, ...(call.pyArgs.length ? { args: call.pyArgs } : {}), ...(Object.keys(call.pyKwargs).length ? { kwargs: call.pyKwargs } : {}) },
            responses: variantResponses,
            expect: { requests: run.requests.map(expectedRequest) },
          }
          if (run.error) {
            issues.push({ where: c.id, reason: `TS threw after the request (${run.error.message}); the case checks the request only` })
          } else if (!info.isVoid) {
            const result = normalizeResult(run.result)
            if (result !== undefined) c.expect.result = result
          }
          cases.push(c)
          made++
        }
        if (made) stats.methods++
        else stats.skipped++
      }
    }
    stats.cases += cases.length
    files.set(acc.kind === 'context' ? acc.context.pyPackage : acc.pyName, renderCases(cases))
  }
  return { files, stats, issues }
}
