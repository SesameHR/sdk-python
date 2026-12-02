#!/usr/bin/env node
// Runs the shared contract cases (contract/cases/**/*.json) against the TS SDK (@sesamehr/sdk).
// Case format: contract/README.md. Python twin: tests/test_contract.py.
//
//   node contract/js/run.mjs [--filter <id-prefix>]... [--sdk <path|version|dist-tag>]
//                            [--cases <file|dir>] [--verbose]

import { isDeepStrictEqual, parseArgs } from 'node:util'

import { DEFAULT_CONFIG, loadCases, loadKnownDivergences, loadSdk } from './lib.mjs'

// Date-dependent methods format dates in local time (`getFullYear`) or UTC (`toISOString`);
// both runners pin the process to UTC so a frozen `now` means the same day everywhere.
process.env.TZ = 'UTC'

const { values: options } = parseArgs({
  options: {
    filter: { type: 'string', multiple: true },
    sdk: { type: 'string' },
    cases: { type: 'string' },
    verbose: { type: 'boolean', short: 'v', default: false },
  },
})

const { module: sdkModule, version, source } = await loadSdk(options.sdk)
const { SesameSDK, SesameError } = sdkModule

// --- Global patches -------------------------------------------------------------------------

// Retries wait 0 ms: withRetry() sleeps through `setTimeout(r, 500)`; nothing else in the SDK
// uses timers (AbortSignal.timeout runs on its own internal timer).
const realSetTimeout = globalThis.setTimeout
globalThis.setTimeout = (fn, _ms, ...args) => realSetTimeout(fn, 0, ...args)

const RealDate = globalThis.Date

/** Freeze `new Date()` / `Date.now()` at `iso`; explicit `new Date(x)` keeps working. */
function freezeClock(iso) {
  const frozen = new RealDate(iso).getTime()
  if (Number.isNaN(frozen)) throw new Error(`invalid "now": ${iso}`)
  class FrozenDate extends RealDate {
    constructor(...args) {
      if (args.length === 0) super(frozen)
      else super(...args)
    }
    static now() {
      return frozen
    }
  }
  globalThis.Date = FrozenDate
}

function restoreClock() {
  globalThis.Date = RealDate
}

// --- Mock server ----------------------------------------------------------------------------

const DEFAULT_RESPONSES = [{ status: 200, json: { data: [] } }]
const NULL_BODY_STATUSES = new Set([101, 103, 204, 205, 304])

function buildResponse(spec) {
  if (spec.error === 'connection') throw new TypeError('fetch failed')
  if (spec.error === 'timeout') throw new DOMException('The operation was aborted due to timeout', 'TimeoutError')
  if (spec.error) throw new Error(`unknown response error kind: ${spec.error}`)
  const status = spec.status ?? 200
  let body = null
  const headers = {}
  if ('json' in spec) {
    body = JSON.stringify(spec.json)
    headers['content-type'] = 'application/json'
  } else if ('bytes' in spec) {
    body = Buffer.from(spec.bytes, 'base64')
    headers['content-type'] = 'application/octet-stream'
  } else {
    body = spec.body ?? ''
  }
  if (NULL_BODY_STATUSES.has(status)) body = null
  return new Response(body, { status, headers })
}

class MockServer {
  constructor(responses) {
    this.responses = responses?.length ? responses : DEFAULT_RESPONSES
    this.requests = []
  }

  fetch = async (input, init) => {
    // Normalize exactly as fetch() would put it on the wire (FormData → multipart bytes, etc.).
    const request = new Request(input, init)
    const body = Buffer.from(await request.arrayBuffer())
    const index = Math.min(this.requests.length, this.responses.length - 1)
    this.requests.push({ method: request.method, url: request.url, headers: request.headers, body })
    return buildResponse(this.responses[index])
  }
}

// --- Calls ------------------------------------------------------------------------------------

/** Argument markers: `{"$blob": b64, "type"?}`, `{"$formData": [[k, v, filename?], ...]}`, `{"$bytes": b64}`. */
function materialize(value) {
  if (Array.isArray(value)) return value.map(materialize)
  if (value === null || typeof value !== 'object') return value
  if ('$blob' in value) {
    return new Blob([Buffer.from(value.$blob, 'base64')], value.type ? { type: value.type } : {})
  }
  if ('$bytes' in value) return new Uint8Array(Buffer.from(value.$bytes, 'base64'))
  if ('$formData' in value) {
    const form = new FormData()
    for (const [key, item, filename] of value.$formData) {
      const resolved = materialize(item)
      if (filename !== undefined) form.append(key, resolved, filename)
      else form.append(key, resolved)
    }
    return form
  }
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, materialize(item)]))
}

function resolvePath(root, dotted) {
  let parent
  let target = root
  for (const part of dotted.split('.')) {
    if (target === null || target === undefined || !(part in Object(target))) {
      throw new Error(`no such member: ${dotted} (missing "${part}")`)
    }
    parent = target
    target = target[part]
  }
  if (typeof target !== 'function') throw new Error(`${dotted} is not a function`)
  return (...args) => target.apply(parent, args)
}

async function callCase(testCase) {
  const spec = testCase.js
  if (!spec?.call) throw new Error('case has no js.call')
  let root
  let call = spec.call
  if (call.startsWith('SesameSDK.')) {
    root = SesameSDK
    call = call.slice('SesameSDK.'.length)
  } else if (call.startsWith('module.')) {
    root = sdkModule
    call = call.slice('module.'.length)
  } else {
    root = new SesameSDK({ ...DEFAULT_CONFIG, ...testCase.config })
  }
  for (const step of spec.via ?? []) {
    root = await resolvePath(root, step.call)(...materialize(step.args ?? []))
  }
  return resolvePath(root, call)(...materialize(spec.args ?? []))
}

// --- Comparison -------------------------------------------------------------------------------

/** JSON view of a return value: binary → `{"$bytes": b64}`, SDK instances → "$SesameSDK". */
function normalize(value) {
  if (value === undefined) return null
  if (value instanceof SesameSDK) return '$SesameSDK'
  if (value instanceof ArrayBuffer) return { $bytes: Buffer.from(value).toString('base64') }
  if (ArrayBuffer.isView(value)) {
    return { $bytes: Buffer.from(value.buffer, value.byteOffset, value.byteLength).toString('base64') }
  }
  if (Array.isArray(value)) return value.map(normalize)
  if (value instanceof RealDate) return value.toJSON()
  if (value !== null && typeof value === 'object') {
    if (typeof value.toJSON === 'function') return normalize(value.toJSON())
    const out = {}
    for (const [key, item] of Object.entries(value)) {
      if (item !== undefined && typeof item !== 'function') out[key] = normalize(item)
    }
    return out
  }
  return value
}

const show = (value) => JSON.stringify(value)
const sortPairs = (pairs) => pairs.map((pair) => JSON.stringify(pair)).sort()

function checkRequest(index, actual, expected, problems) {
  const where = `request #${index}`
  const url = new URL(actual.url)
  if ('method' in expected && actual.method !== expected.method) {
    problems.push(`${where}: method ${actual.method} != ${expected.method}`)
  }
  if ('url' in expected) {
    const bare = `${url.origin}${url.pathname}`
    if (bare !== expected.url) problems.push(`${where}: url\n      got  ${bare}\n      want ${expected.url}`)
  }
  if ('query' in expected) {
    const got = [...url.searchParams.entries()]
    if (!isDeepStrictEqual(sortPairs(got), sortPairs(expected.query))) {
      problems.push(`${where}: query\n      got  ${show(got)}\n      want ${show(expected.query)}`)
    }
  }
  for (const [name, value] of Object.entries(expected.headers ?? {})) {
    const got = actual.headers.get(name)
    if (got !== value) problems.push(`${where}: header ${name} = ${show(got)}, want ${show(value)}`)
  }
  if ('json' in expected) {
    let got = null
    if (actual.body.length) {
      try {
        got = JSON.parse(actual.body.toString('utf8'))
      } catch {
        got = `<non-JSON body: ${actual.body.toString('utf8').slice(0, 120)}>`
      }
    }
    if (!isDeepStrictEqual(got, expected.json)) {
      problems.push(`${where}: json body\n      got  ${show(got)}\n      want ${show(expected.json)}`)
    }
  }
  for (const needle of expected.bodyContains ?? []) {
    if (!actual.body.includes(Buffer.from(needle))) problems.push(`${where}: body lacks ${show(needle)}`)
  }
}

function checkError(error, expected, problems) {
  const isSdkError = SesameError && error instanceof SesameError
  const name = error?.constructor?.name ?? String(error)
  if (!isSdkError) {
    problems.push(`raised non-SDK error ${name}: ${error?.message ?? error}`)
    return
  }
  if (name !== expected.name) problems.push(`error class ${name}, want ${expected.name} (${error.message})`)
  if ('status' in expected && error.status !== expected.status) {
    problems.push(`error status ${error.status}, want ${expected.status}`)
  }
  if ('message' in expected && error.message !== expected.message) {
    problems.push(`error message\n      got  ${show(error.message)}\n      want ${show(expected.message)}`)
  }
  if ('errors' in expected && !isDeepStrictEqual(normalize(error.errors), expected.errors)) {
    problems.push(`error errors\n      got  ${show(normalize(error.errors))}\n      want ${show(expected.errors)}`)
  }
}

async function runCase(testCase) {
  const expect = testCase.expect ?? {}
  const server = new MockServer(testCase.responses)
  const problems = []
  globalThis.fetch = server.fetch
  if (testCase.now) freezeClock(testCase.now)
  let result
  try {
    try {
      result = await callCase(testCase)
      if (expect.error) problems.push(`expected ${expect.error.name} but the call returned ${show(normalize(result))}`)
    } catch (error) {
      if (expect.error) checkError(error, expect.error, problems)
      else problems.push(`raised ${error?.constructor?.name ?? 'error'}: ${error?.message ?? error}`)
    }
  } finally {
    restoreClock()
  }

  if (expect.requests) {
    if (server.requests.length !== expect.requests.length) {
      problems.push(`number of requests ${server.requests.length}, want ${expect.requests.length}`)
    }
    expect.requests.forEach((expected, index) => {
      if (server.requests[index]) checkRequest(index, server.requests[index], expected, problems)
    })
  }
  if ('result' in expect && !expect.error) {
    const got = normalize(result)
    if (!isDeepStrictEqual(got, expect.result)) {
      problems.push(`result\n      got  ${show(got)}\n      want ${show(expect.result)}`)
    }
  }
  return { problems, requests: server.requests }
}

// --- Main -------------------------------------------------------------------------------------

function describeRequests(requests) {
  return requests.map((r, i) => {
    const body = r.body.length ? ` ${r.body.toString('utf8').slice(0, 300)}` : ''
    return `      #${i} ${r.method} ${r.url}${body}`
  })
}

const allCases = loadCases(options.cases)
const known = loadKnownDivergences()
const filters = options.filter ?? []
const cases = filters.length ? allCases.filter((c) => filters.some((f) => c.id?.startsWith(f))) : allCases

console.log(`@sesamehr/sdk ${version} — ${source}`)

const counts = { pass: 0, fail: 0, xfail: 0, xpass: 0 }
const failures = []
const seen = new Map()
for (const testCase of allCases) {
  if (!testCase.id) failures.push(`case without id in ${testCase._file}`)
  else if (seen.has(testCase.id)) failures.push(`duplicate case id ${testCase.id} (${seen.get(testCase.id)}, ${testCase._file})`)
  else seen.set(testCase.id, testCase._file)
}
if (!filters.length) {
  for (const id of Object.keys(known)) {
    if (!seen.has(id)) console.log(`WARN  known divergence for unknown case id ${id}`)
  }
}

for (const testCase of cases) {
  const divergence = known[testCase.id]?.side === 'js' ? known[testCase.id] : null
  let outcome
  try {
    outcome = await runCase(testCase)
  } catch (error) {
    outcome = { problems: [`runner error: ${error?.stack ?? error}`], requests: [] }
  }
  const failed = outcome.problems.length > 0
  if (divergence && failed) {
    counts.xfail++
    console.log(`XFAIL ${testCase.id} (${divergence.reason ?? 'known divergence'})`)
    if (options.verbose) for (const p of outcome.problems) console.log(`    - ${p}`)
  } else if (divergence) {
    counts.xpass++
    console.log(`XPASS ${testCase.id} — passes now: remove it from known-divergences`)
  } else if (failed) {
    counts.fail++
    console.log(`FAIL  ${testCase.id}  [${testCase._file}]`)
    for (const p of outcome.problems) console.log(`    - ${p}`)
    if (outcome.requests.length) {
      console.log('    requests sent:')
      for (const line of describeRequests(outcome.requests)) console.log(line)
    }
  } else {
    counts.pass++
    if (options.verbose) console.log(`PASS  ${testCase.id}`)
  }
}

for (const failure of failures) console.log(`ERROR ${failure}`)
if (!cases.length) console.log(`ERROR no case matches ${filters.map((f) => show(f)).join(', ') || '(no cases)'}`)

console.log(
  `\n${cases.length} cases: ${counts.pass} passed, ${counts.fail} failed, ` +
    `${counts.xfail} known divergences, ${counts.xpass} unexpectedly passing`,
)
process.exitCode = counts.fail || counts.xpass || failures.length || !cases.length ? 1 : 0
