#!/usr/bin/env node
// Generates the Python Private API modules (src/sesamehr/private/**) and their
// contract cases (contract/cases/private/**) from the published @sesamehr/sdk.
//
//   node scripts/gen_private/generate.mjs [--sdk <version-or-dir>] [--check]
//
// --check regenerates into memory and exits 1 if anything differs from the tree,
// so CI can prove the committed code is exactly what this script produces.

import fs from 'node:fs'
import path from 'node:path'
import ts from 'typescript'
import { GEN_DIR, loadSdk, resolveSdkDir } from './lib/load.mjs'
import { extract } from './lib/extract.mjs'
import { pyModuleName, pyStr } from './lib/naming.mjs'
import { TypeMapper, newImports } from './lib/types.mjs'
import { genHelper, genMethod, renderDocstring } from './lib/methods.mjs'
import { MARKER, parseOverride, renderAccessors, renderContext, renderModule } from './lib/emit.mjs'
import { buildCases } from './lib/cases.mjs'
import { renderReport } from './lib/report.mjs'

const ROOT = path.resolve(GEN_DIR, '..', '..')
const PY_ROOT = path.join(ROOT, 'src', 'sesamehr', 'private')
const CASES_ROOT = path.join(ROOT, 'contract', 'cases', 'private')
const OVERRIDES = path.join(GEN_DIR, 'overrides')

function parseArgs(argv) {
  const args = { sdk: null, check: false, noCases: false }
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--sdk') args.sdk = argv[++i]
    else if (argv[i] === '--check') args.check = true
    else if (argv[i] === '--no-cases') args.noCases = true
    else throw new Error(`unknown argument ${argv[i]}`)
  }
  return args
}

function loadOverrides() {
  const out = new Map() // python module → parsed override
  if (!fs.existsSync(OVERRIDES)) return out
  const walk = (dir) => {
    for (const name of fs.readdirSync(dir).sort()) {
      const full = path.join(dir, name)
      if (fs.statSync(full).isDirectory()) walk(full)
      else if (name.endsWith('.py')) {
        const rel = path.relative(OVERRIDES, full).replace(/\\/g, '/').replace(/\.py$/, '')
        out.set(['sesamehr', 'private', ...rel.split('/')].join('.'), { file: path.relative(ROOT, full), ...parseOverride(fs.readFileSync(full, 'utf8')) })
      }
    }
  }
  walk(OVERRIDES)
  return out
}

function classDoc(ir) {
  return ir.doc ? renderDocstring(ir.doc.replace(/\{@link\s+([^}|\s]+)(?:[\s|]+([^}]*))?\}/g, (_, a, b) => (b ? b.trim() : a)).replace(/\\/g, '\\\\').replace(/"""/g, '\\"\\"\\"'), 1) : []
}

async function main() {
  const args = parseArgs(process.argv.slice(2))
  const sdk = loadSdk(resolveSdkDir(args.sdk))
  const version = sdk.pkg.version
  const ir = extract(sdk)
  const mapper = new TypeMapper(sdk, pyModuleName)
  const overrides = loadOverrides()
  const usedOverrides = new Set()

  const report = { version, flagged: [], overridden: [], clean: 0, total: 0, helpers: { clean: 0, flagged: [] }, issues: ir.issues, unwired: ir.unwired, demoted: [], perContext: new Map() }
  const methodInfo = new Map() // `${pyModule}#${className}.${method}` → { method, layout, retPy, isVoid, status }

  // Shared types files are emitted whole (their interfaces are the point of the file).
  for (const sf of sdk.program.getSourceFiles()) {
    if (!sf.fileName.endsWith(`${path.sep}employee-small.d.ts`) || !sf.fileName.startsWith(sdk.privateDir)) continue
    for (const st of sf.statements) {
      if (ts.isInterfaceDeclaration(st)) mapper.declare(sdk.checker.getSymbolAtLocation(st.name), 'model')
    }
  }

  // Generate classes (methods register the models they return).
  const classesByModule = new Map()
  const contextOfModule = new Map()
  for (const acc of ir.accessors) {
    if (acc.kind === 'context') for (const f of acc.context.fields) contextOfModule.set(f.module, acc.context.pyPackage)
    else contextOfModule.set(acc.module, acc.pyName)
  }
  for (const mod of ir.modules) {
    const override = overrides.get(mod.pyModule)
    const imports = newImports()
    imports.base.add('PrivateApiModule')
    const lines = [`class ${mod.className}(PrivateApiModule):`, ...classDoc(mod)]
    if (mod.doc) lines.push('')
    if (mod.basePathConst) {
      imports.raw = [{ module: mod.basePathConst.pyModule, name: mod.basePathConst.name }]
      lines.push(`    base_path = ${mod.basePathConst.name}`)
    } else lines.push(`    base_path = ${pyStr(mod.basePath)}`)

    const helperNames = new Map(mod.helpers.map((h) => [h.name, h.pyName]))
    const ctxName = contextOfModule.get(mod) ?? '?'
    if (!report.perContext.has(ctxName)) report.perContext.set(ctxName, { total: 0, clean: 0, overridden: 0 })
    const ctxStats = report.perContext.get(ctxName)
    for (const method of mod.methods) {
      report.total++
      ctxStats.total++
      const key = `${mod.className}.${method.pyName}`
      const ov = override?.methods.get(key)
      // `def name(self, *args, **kwargs):` in an override = body only (generated signature kept).
      const bodyOnly = ov && /^\s*def \w+\(self, \*args, \*\*kwargs\)/.test(ov.find((l) => /^\s*def /.test(l)))
      // A dry run (throwaway imports) tells whether the generator could translate it alone.
      const plain = genMethod(method, mod, mapper, newImports(), helperNames)
      let res
      if (bodyOnly) res = genMethod(method, mod, mapper, imports, helperNames, ov.slice(ov.findIndex((l) => /^\s*def /.test(l)) + 1))
      else if (ov) res = plain
      else res = genMethod(method, mod, mapper, imports, helperNames)
      const info = { method, module: mod, layout: res.layout, retPy: res.retPy, isVoid: res.isVoid, status: 'clean' }
      for (const p of res.layout.kwdicts) report.demoted.push(`${mod.tsFile}#${mod.className}.${method.name}: \`${p.name}\` kept as a dict (member names collide)`)
      lines.push('')
      if (ov) {
        usedOverrides.add(`${mod.pyModule}#${key}`)
        info.status = 'override'
        report.overridden.push({ where: `${mod.tsFile}#${mod.className}.${method.name}`, reason: plain.flagged ?? 'replaced by override', file: override.file })
        ctxStats.overridden++
        lines.push(...(bodyOnly ? res.lines : ov))
      } else if (res.flagged) {
        info.status = 'flagged'
        report.flagged.push({ where: `${mod.tsFile}#${mod.className}.${method.name}`, reason: res.flagged })
        lines.push(...res.defLines)
        lines.push(`        raise NotImplementedError(${pyStr(`${mod.className}.${method.name} needs an override: ${res.flagged}`)})`)
      } else {
        report.clean++
        ctxStats.clean++
        lines.push(...res.lines)
      }
      methodInfo.set(`${mod.pyModule}#${mod.className}.${method.name}`, info)
    }
    for (const helper of mod.helpers) {
      lines.push('')
      const key = `${mod.className}.${helper.pyName}`
      const ov = override?.methods.get(key)
      if (ov) {
        usedOverrides.add(`${mod.pyModule}#${key}`)
        lines.push(...ov)
        continue
      }
      try {
        lines.push(...genHelper(helper, helperNames, imports))
        report.helpers.clean++
      } catch (err) {
        report.helpers.flagged.push({ where: `${mod.tsFile}#${mod.className}.${helper.name}`, reason: err.message })
        lines.push(`    def ${helper.pyName}(self, *args: object) -> None:`, `        raise NotImplementedError(${pyStr(err.message)})`)
      }
    }
    if (!classesByModule.has(mod.pyModule)) classesByModule.set(mod.pyModule, [])
    classesByModule.get(mod.pyModule).push({ ir: mod, lines, imports })
  }

  // Resolve every model reachable from the returned types (fields register more).
  const scratch = newImports()
  for (let i = 0; i < mapper.pending.length; i++) {
    const entry = mapper.pending[i]
    const declared = sdk.checker.getDeclaredTypeOfSymbol(entry.symbol)
    if (entry.kind === 'model') {
      for (const prop of sdk.checker.getPropertiesOfType(declared)) {
        const decl = prop.valueDeclaration ?? prop.declarations?.[0]
        mapper.pyDefined(decl ? sdk.checker.getTypeOfSymbolAtLocation(prop, decl) : sdk.checker.getTypeOfSymbol(prop), 'model', scratch)
      }
    } else mapper.py(declared, 'model', scratch, entry.symbol)
  }

  // Constants exported by non-class files (`LEGACY_API_BASE_PATH`).
  const constsByModule = new Map()
  for (const sf of sdk.program.getSourceFiles()) {
    if (!sf.fileName.startsWith(sdk.privateDir + path.sep)) continue
    for (const st of sf.statements) {
      if (!ts.isVariableStatement(st)) continue
      for (const d of st.declarationList.declarations) {
        if (d.initializer && ts.isStringLiteral(d.initializer)) {
          const rel = path.relative(sdk.privateDir, sf.fileName).replace(/\.d\.ts$/, '')
          const mod = ['sesamehr', 'private', ...rel.split('/').map(pyModuleName)].join('.')
          if (!constsByModule.has(mod)) constsByModule.set(mod, [])
          const doc = ts.displayPartsToString(sdk.checker.getSymbolAtLocation(d.name).getDocumentationComment(sdk.checker)).trim()
          constsByModule.get(mod).push([`${d.name.getText()} = ${pyStr(d.initializer.text)}`, ...(doc ? renderDocstring(doc, 0) : [])])
        }
      }
    }
  }

  // Render one Python module per TS file that has something to emit.
  const files = new Map() // path relative to ROOT → content
  const declsByModule = new Map()
  for (const d of mapper.decls.values()) {
    if (!d.module || d.module === 'sesamehr.types') continue
    if (!declsByModule.has(d.module)) declsByModule.set(d.module, [])
    declsByModule.get(d.module).push(d)
  }
  const moduleSource = new Map()
  for (const mod of ir.modules) moduleSource.set(mod.pyModule, `dist/modules/private/${mod.tsFile}.js`)
  for (const d of mapper.decls.values()) {
    if (d.module && !moduleSource.has(d.module)) moduleSource.set(d.module, `dist/modules/private/${path.relative(sdk.privateDir, d.symbol.declarations[0].getSourceFile().fileName).replace(/\.d\.ts$/, '.d.ts')}`)
  }
  for (const mod of [...constsByModule.keys(), ...overrides.keys()]) {
    if (!moduleSource.has(mod)) moduleSource.set(mod, `dist/modules/private/${mod.split('.').slice(2).join('/')}.js`)
  }
  const exportsByModule = new Map()
  for (const [pyModule, source] of moduleSource) {
    const classes = classesByModule.get(pyModule) ?? []
    const decls = (declsByModule.get(pyModule) ?? []).sort((a, b) => a.symbol.declarations[0].pos - b.symbol.declarations[0].pos)
    const override = overrides.get(pyModule)
    let content = renderModule({ pyModule, source, version, classes, decls, mapper, override })
    const consts = constsByModule.get(pyModule)
    if (consts) content = content.trimEnd() + '\n\n' + consts.map((c) => c.join('\n')).join('\n\n') + '\n'
    const rel = path.join('src', ...pyModule.split('.')) + '.py'
    files.set(rel, content)
    exportsByModule.set(pyModule, [...classes.map((c) => c.ir.className), ...decls.map((d) => d.name)])
  }

  // Context aggregators.
  for (const ctx of ir.contexts) {
    const exp = new Map()
    const count = new Map()
    for (const rel of ctx.reexports) {
      const pyModule = ['sesamehr', 'private', ...rel.split('/').map(pyModuleName)].join('.')
      const names = exportsByModule.get(pyModule) ?? []
      exp.set(pyModule, names)
      for (const n of names) count.set(n, (count.get(n) ?? 0) + 1)
    }
    const ambiguous = new Set([...count].filter(([, c]) => c > 1).map(([n]) => n))
    files.set(path.join('src', 'sesamehr', 'private', ctx.pyPackage, '__init__.py'), renderContext({ ctx, version, exportsByModule: exp, ambiguous }))
  }
  files.set(path.join('src', 'sesamehr', 'private', '_accessors.py'), renderAccessors({ accessors: ir.accessors, version }))

  for (const [mod, ov] of overrides) {
    for (const key of ov.methods.keys()) {
      if (!usedOverrides.has(`${mod}#${key}`)) report.issues.push({ where: `${ov.file}: ${key}`, reason: 'override matches no generated method' })
    }
  }

  // Contract cases: run the TS SDK on sample calls and record what it sends.
  let caseStats = null
  if (!args.noCases) {
    const built = await buildCases({ sdk, ir, methodInfo, mapper, root: ROOT })
    caseStats = built.stats
    for (const [name, cases] of built.files) files.set(path.join('contract', 'cases', 'private', `${name}.json`), cases)
    report.caseIssues = built.issues
  }

  files.set(path.join('scripts', 'gen_private', 'REPORT.md'), renderReport(report, caseStats, ir))

  const changed = sync(files, args.check)
  if (args.check) {
    if (changed.length) {
      console.error(`gen_private --check: ${changed.length} file(s) differ from the generator output:`)
      for (const c of changed.slice(0, 50)) console.error(`  ${c}`)
      process.exit(1)
    }
    console.log('gen_private --check: generated code is up to date.')
  } else {
    console.log(`gen_private: ${report.clean}/${report.total} methods translated cleanly, ${report.overridden.length} overridden, ${report.flagged.length} flagged; ${changed.length} file(s) written.`)
  }
}

/** Write `files` (or, with check, only compare). Generated files no longer produced are removed. */
function sync(files, check) {
  const changed = []
  const expected = new Set([...files.keys()].map((f) => path.join(ROOT, f)))
  const stale = []
  const scan = (dir, pred) => {
    if (!fs.existsSync(dir)) return
    for (const name of fs.readdirSync(dir)) {
      const full = path.join(dir, name)
      if (fs.statSync(full).isDirectory()) scan(full, pred)
      else if (pred(full) && !expected.has(full)) stale.push(full)
    }
  }
  scan(PY_ROOT, (f) => f.endsWith('.py') && fs.readFileSync(f, 'utf8').startsWith(MARKER))
  scan(CASES_ROOT, (f) => f.endsWith('.json'))
  for (const [rel, content] of files) {
    const full = path.join(ROOT, rel)
    const current = fs.existsSync(full) ? fs.readFileSync(full, 'utf8') : null
    if (current === content) continue
    changed.push(rel)
    if (!check) {
      fs.mkdirSync(path.dirname(full), { recursive: true })
      fs.writeFileSync(full, content)
    }
  }
  for (const full of stale) {
    changed.push(`${path.relative(ROOT, full)} (stale)`)
    if (!check) fs.rmSync(full)
  }
  return changed
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
