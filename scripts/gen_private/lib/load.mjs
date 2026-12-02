// Locates the published @sesamehr/sdk package and loads its Private API sources:
// a type-checked Program over the `.d.ts` files and plain ASTs of the `.js` files.

import fs from 'node:fs'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const HERE = path.dirname(fileURLToPath(import.meta.url))
export const GEN_DIR = path.resolve(HERE, '..')

/**
 * `--sdk` accepts a directory holding the package (`.../node_modules/@sesamehr/sdk`), or a
 * version, installed on demand into `.cache/sdk-<version>`. Default: the pinned dependency.
 */
export function resolveSdkDir(spec) {
  if (!spec) return path.join(GEN_DIR, 'node_modules', '@sesamehr', 'sdk')
  if (fs.existsSync(spec) && fs.statSync(spec).isDirectory()) return path.resolve(spec)
  const cache = path.join(GEN_DIR, '.cache', `sdk-${spec}`)
  const dir = path.join(cache, 'node_modules', '@sesamehr', 'sdk')
  if (!fs.existsSync(path.join(dir, 'package.json'))) {
    fs.mkdirSync(cache, { recursive: true })
    execFileSync('npm', ['install', '--no-save', '--no-audit', '--no-fund', '--prefix', cache, `@sesamehr/sdk@${spec}`], {
      stdio: 'inherit',
    })
  }
  return dir
}

function walk(dir, out = []) {
  for (const name of fs.readdirSync(dir).sort()) {
    const full = path.join(dir, name)
    if (fs.statSync(full).isDirectory()) walk(full, out)
    else out.push(full)
  }
  return out
}

export function loadSdk(sdkDir) {
  const pkg = JSON.parse(fs.readFileSync(path.join(sdkDir, 'package.json'), 'utf8'))
  const dist = path.join(sdkDir, 'dist')
  const privateDir = path.join(dist, 'modules', 'private')
  const files = walk(privateDir)
  const dtsFiles = files.filter((f) => f.endsWith('.d.ts'))
  const jsFiles = files.filter((f) => f.endsWith('.js'))

  const program = ts.createProgram({
    rootNames: [path.join(dist, 'index.d.ts'), ...dtsFiles],
    options: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.NodeNext,
      moduleResolution: ts.ModuleResolutionKind.NodeNext,
      lib: ['lib.es2022.d.ts', 'lib.dom.d.ts'],
      types: [],
      strict: true,
      noEmit: true,
      skipLibCheck: true,
    },
  })
  const checker = program.getTypeChecker()

  const js = new Map()
  for (const file of [...jsFiles, path.join(dist, 'index.js')]) {
    js.set(file, ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.ES2022, true, ts.ScriptKind.JS))
  }
  return { pkg, sdkDir, dist, privateDir, program, checker, js }
}
