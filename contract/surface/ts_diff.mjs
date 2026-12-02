#!/usr/bin/env node
// Markdown summary of what changed in the TS SDK between the pinned version and another one
// (versions + methods added/removed). Used by .github/workflows/contract-weekly.yml.
//
//   node contract/surface/ts_diff.mjs <path|version|dist-tag>

import { execFileSync } from 'node:child_process'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const target = process.argv[2]
if (!target) {
  console.error('usage: node contract/surface/ts_diff.mjs <path|version|dist-tag>')
  process.exit(2)
}

const script = join(dirname(fileURLToPath(import.meta.url)), 'ts_surface.mjs')
const surface = (...args) => JSON.parse(execFileSync('node', [script, ...args], { encoding: 'utf8', maxBuffer: 64 << 20 }))

const pinned = surface()
const latest = surface('--sdk', target)
const before = new Set(pinned.methods)
const after = new Set(latest.methods)
const added = latest.methods.filter((m) => !before.has(m))
const removed = pinned.methods.filter((m) => !after.has(m))

const lines = ['## TS SDK drift', '', '| | version | methods |', '| --- | --- | --- |']
lines.push(`| pinned (contract/js/package-lock.json) | \`${pinned.version}\` | ${pinned.methods.length} |`)
lines.push(`| \`${target}\` | \`${latest.version}\` | ${latest.methods.length} |`, '')
if (pinned.version === latest.version) {
  lines.push(`No new release: \`${target}\` is still the pinned version.`)
} else {
  lines.push(
    `\`${target}\` differs from the pin: https://github.com/SesameHR/sdk-javascript/compare/v${pinned.version}...v${latest.version}`,
  )
}
const list = (title, items) => {
  lines.push('', `### ${title} (${items.length})`)
  if (items.length) lines.push('', '```', ...items, '```')
}
list('Methods added', added)
list('Methods removed', removed)
console.log(lines.join('\n'))
