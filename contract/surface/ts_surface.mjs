#!/usr/bin/env node
// Prints the public method surface of the TS SDK as JSON: every method reachable from a
// `SesameSDK` instance (dotted accessor paths, camelCase), `SesameSDK.<static>` methods and
// package-level functions as `module.<name>`.
// Driven by contract/surface/check.py; usable alone:
//
//   node contract/surface/ts_surface.mjs [--sdk <path|version|dist-tag>]

import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { parseArgs } from 'node:util'

import { DEFAULT_CONFIG, loadSdk } from '../js/lib.mjs'

const { values: options } = parseArgs({ options: { sdk: { type: 'string' } } })
const { module: sdkModule, version, source, entry } = await loadSdk(options.sdk)
const { SesameSDK } = sdkModule

/**
 * `private`/`protected` members per class name, read from the shipped `.d.ts` files: at runtime
 * TS visibility is gone, so a protected helper (`PrivateApiModule.getData`) looks public.
 */
function nonPublicMembers(distDir) {
  const byClass = new Map()
  const files = []
  const collect = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name)
      if (statSync(path).isDirectory()) collect(path)
      else if (name.endsWith('.d.ts')) files.push(path)
    }
  }
  collect(distDir)
  const classLine = /^(?:export\s+)?(?:declare\s+)?(?:abstract\s+)?class\s+(\w+)/
  const memberLine = /^\s+(?:private|protected)\s+(?:static\s+)?(?:abstract\s+)?(?:readonly\s+)?(?:(?:get|set)\s+)?(\w+)/
  for (const file of files) {
    let current = null
    for (const line of readFileSync(file, 'utf8').split('\n')) {
      const header = classLine.exec(line)
      if (header) {
        current = header[1]
        if (!byClass.has(current)) byClass.set(current, new Set())
        continue
      }
      if (current && line.startsWith('}')) current = null
      const member = current && memberLine.exec(line)
      if (member) byClass.get(current).add(member[1])
    }
  }
  return byClass
}

// The entry is dist/index.js; its directory holds every .d.ts.
const hidden = nonPublicMembers(dirname(entry))
const transportClasses = [sdkModule.HttpClient, sdkModule.BiClient].filter(Boolean)

function isModule(value) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return false
  const proto = Object.getPrototypeOf(value)
  if (proto === null || proto === Object.prototype) return false
  if (transportClasses.some((cls) => value instanceof cls)) return false
  return !(value instanceof Date || value instanceof Map || value instanceof Set || value instanceof Promise)
}

const methods = new Set()

function walk(obj, prefix, stack) {
  if (stack.has(obj)) return
  stack.add(obj)
  for (const key of Object.getOwnPropertyNames(obj)) {
    const value = obj[key]
    if (isModule(value)) walk(value, `${prefix}${key}.`, stack)
    else if (typeof value === 'function') methods.add(`${prefix}${key}`)
  }
  for (let proto = Object.getPrototypeOf(obj); proto && proto !== Object.prototype; proto = Object.getPrototypeOf(proto)) {
    const secret = hidden.get(proto.constructor?.name) ?? new Set()
    for (const name of Object.getOwnPropertyNames(proto)) {
      if (name === 'constructor' || secret.has(name)) continue
      const descriptor = Object.getOwnPropertyDescriptor(proto, name)
      if (descriptor.get) {
        const value = obj[name]
        if (isModule(value)) walk(value, `${prefix}${name}.`, stack)
      } else if (typeof descriptor.value === 'function') {
        methods.add(`${prefix}${name}`)
      }
    }
  }
  stack.delete(obj)
}

walk(new SesameSDK({ ...DEFAULT_CONFIG }), '', new Set())
for (const name of Object.getOwnPropertyNames(SesameSDK)) {
  if (typeof SesameSDK[name] === 'function') methods.add(`SesameSDK.${name}`)
}
// Package-level functions (`directLogin`, `withRetry`, …), callable in cases as `module.<name>`.
for (const [name, value] of Object.entries(sdkModule)) {
  const isClass = typeof value === 'function' && /^class[\s{]/.test(Function.prototype.toString.call(value))
  if (typeof value === 'function' && !isClass) methods.add(`module.${name}`)
}

console.log(JSON.stringify({ version, source, methods: [...methods].sort() }, null, 2))
