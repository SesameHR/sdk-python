// Shared helpers for the TS side of the contract harness (run.mjs, ../surface/ts_surface.mjs).

import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

export const JS_DIR = dirname(fileURLToPath(import.meta.url))
export const CONTRACT_DIR = resolve(JS_DIR, '..')
export const SDK_NAME = '@sesamehr/sdk'

export const DEFAULT_CONFIG = Object.freeze({
  token: 'test-token',
  region: 'EU1',
  companyId: 'company-1',
  employeeId: 'employee-1',
})

function findPackageDir(fromFile) {
  let dir = dirname(fromFile)
  while (dir !== dirname(dir)) {
    const manifest = join(dir, 'package.json')
    if (existsSync(manifest) && JSON.parse(readFileSync(manifest, 'utf8')).name === SDK_NAME) return dir
    dir = dirname(dir)
  }
  return null
}

function entryOfPackageDir(dir) {
  const pkg = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8'))
  const root = pkg.exports?.['.']
  const entry = (typeof root === 'string' ? root : root?.import ?? root?.default) ?? pkg.module ?? pkg.main ?? 'index.js'
  return { entry: join(dir, entry), version: pkg.version }
}

/**
 * Load the TS SDK.
 * - no spec: the version pinned in contract/js/package.json (needs `npm ci --prefix contract/js`);
 * - an existing path: a package directory (e.g. a built sdk-javascript checkout) or a JS entry file;
 * - anything else: an npm version or dist-tag (`beta`, `0.8.0-beta.11`), installed into a temp dir.
 */
export async function loadSdk(spec) {
  let entry
  let source
  if (!spec) {
    entry = fileURLToPath(import.meta.resolve(SDK_NAME))
    source = 'pinned (contract/js/node_modules)'
  } else if (existsSync(resolve(spec))) {
    const target = resolve(spec)
    entry = statSync(target).isDirectory() ? entryOfPackageDir(target).entry : target
    source = `path ${target}`
  } else {
    const prefix = join(tmpdir(), 'sesamehr-contract-sdk', spec.replace(/[^\w.-]/g, '_'))
    mkdirSync(prefix, { recursive: true })
    execFileSync(
      'npm',
      ['install', '--prefix', prefix, '--no-save', '--no-package-lock', '--no-audit', '--no-fund', '--loglevel=error', `${SDK_NAME}@${spec}`],
      { stdio: ['ignore', 'ignore', 'inherit'] },
    )
    entry = entryOfPackageDir(join(prefix, 'node_modules', SDK_NAME)).entry
    source = `npm ${SDK_NAME}@${spec}`
  }
  const packageDir = findPackageDir(entry)
  const version = packageDir ? entryOfPackageDir(packageDir).version : 'unknown'
  const module = await import(pathToFileURL(entry).href)
  return { module, version, source, entry }
}

function jsonFiles(dir) {
  if (!existsSync(dir)) return []
  const out = []
  for (const name of readdirSync(dir).sort()) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) out.push(...jsonFiles(path))
    else if (name.endsWith('.json')) out.push(path)
  }
  return out
}

/** Every case under contract/cases/** (or under `root`: a case file or directory), tagged with its file. */
export function loadCases(root = join(CONTRACT_DIR, 'cases')) {
  const cases = []
  const target = resolve(root)
  const files = statSync(target).isDirectory() ? jsonFiles(target) : [target]
  for (const path of files) {
    for (const item of JSON.parse(readFileSync(path, 'utf8'))) {
      cases.push({ ...item, _file: relative(CONTRACT_DIR, path) })
    }
  }
  return cases
}

/** contract/known-divergences/*.json merged into one `{caseId: {side, reason, ticket}}` map. */
export function loadKnownDivergences() {
  const known = {}
  for (const path of jsonFiles(join(CONTRACT_DIR, 'known-divergences'))) {
    Object.assign(known, JSON.parse(readFileSync(path, 'utf8')))
  }
  return known
}

export function loadExclusions() {
  return JSON.parse(readFileSync(join(CONTRACT_DIR, 'exclusions.json'), 'utf8'))
}
