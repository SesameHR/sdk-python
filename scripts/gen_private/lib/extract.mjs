// Builds the intermediate representation of the Private API surface:
// top-level accessors → contexts → module classes → methods → parameters.

import path from 'node:path'
import ts from 'typescript'
import { pyIdent, pyModuleName } from './naming.mjs'

const F = ts.TypeFlags

function jsdocOf(checker, symbol) {
  if (!symbol) return ''
  return ts.displayPartsToString(symbol.getDocumentationComment(checker)).trim()
}

function tagsOf(checker, symbol) {
  if (!symbol) return []
  return symbol.getJsDocTags(checker).map((t) => ({ name: t.name, text: ts.displayPartsToString(t.text ?? []).trim() }))
}

/** `{ localName: './x.js' }` from the `import { A } from './x.js'` statements of a JS file. */
function importsOf(sf) {
  const out = new Map()
  for (const st of sf.statements) {
    if (!ts.isImportDeclaration(st) || !st.importClause?.namedBindings) continue
    const from = st.moduleSpecifier.text
    const nb = st.importClause.namedBindings
    if (ts.isNamedImports(nb)) for (const el of nb.elements) out.set(el.name.text, { from, name: (el.propertyName ?? el.name).text })
  }
  return out
}

/** `this.<field> = new <Class>(…)` assignments of a class constructor, in order. */
function constructorWiring(cls) {
  const ctor = cls.members.find((m) => ts.isConstructorDeclaration(m))
  const out = []
  for (const st of ctor?.body?.statements ?? []) {
    if (!ts.isExpressionStatement(st) || !ts.isBinaryExpression(st.expression)) continue
    const { left, right } = st.expression
    if (!ts.isPropertyAccessExpression(left) || left.expression.kind !== ts.SyntaxKind.ThisKeyword) continue
    if (!ts.isNewExpression(right) || !ts.isIdentifier(right.expression)) continue
    out.push({ field: left.name.text, className: right.expression.text })
  }
  return out
}

function findClass(sf, name) {
  return sf.statements.find((s) => ts.isClassDeclaration(s) && s.name?.text === name)
}

export function extract(sdk) {
  const { checker, program, js, dist, privateDir } = sdk
  const issues = []
  const modulesByKey = new Map() // `${tsFile}#${className}` → module IR

  const dtsFor = (jsFile) => program.getSourceFile(jsFile.replace(/\.js$/, '.d.ts'))
  const relOf = (file) => path.relative(privateDir, file).replace(/\\/g, '/').replace(/\.d\.ts$|\.js$/, '')
  const pyModuleOfRel = (rel) => ['sesamehr', 'private', ...rel.split('/').map(pyModuleName)].join('.')

  /** Resolve a constant initializer (`basePath = LEGACY_API_BASE_PATH`). */
  function constValue(expr, jsFile) {
    if (ts.isStringLiteral(expr) || ts.isNoSubstitutionTemplateLiteral(expr)) return expr.text
    if (ts.isIdentifier(expr)) {
      const imp = importsOf(js.get(jsFile)).get(expr.text)
      if (!imp) return null
      const target = path.resolve(path.dirname(jsFile), imp.from)
      const sf = js.get(target)
      for (const st of sf?.statements ?? []) {
        if (!ts.isVariableStatement(st)) continue
        for (const d of st.declarationList.declarations) {
          if (d.name.getText() === imp.name && d.initializer) return constValue(d.initializer, target)
        }
      }
    }
    return null
  }

  function moduleIR(jsFile, className) {
    const key = `${jsFile}#${className}`
    if (modulesByKey.has(key)) return modulesByKey.get(key)
    const jsSf = js.get(jsFile)
    const dtsSf = dtsFor(jsFile)
    const jsCls = findClass(jsSf, className)
    const dtsCls = findClass(dtsSf, className)
    if (!jsCls || !dtsCls) throw new Error(`class ${className} not found in ${jsFile}`)
    const clsSym = checker.getSymbolAtLocation(dtsCls.name)
    const rel = relOf(jsFile)
    const ir = {
      className,
      tsFile: rel,
      jsFile,
      pyModule: pyModuleOfRel(rel),
      doc: jsdocOf(checker, clsSym),
      basePath: null,
      methods: [],
      helpers: [],
    }
    const heritage = jsCls.heritageClauses?.[0]?.types[0]?.expression.getText()
    if (heritage !== 'PrivateApiModule') issues.push({ where: `${rel}#${className}`, reason: `extends ${heritage}` })

    for (const m of jsCls.members) {
      if (ts.isPropertyDeclaration(m) && m.name.getText() === 'basePath' && m.initializer) {
        ir.basePath = constValue(m.initializer, jsFile)
        if (ts.isIdentifier(m.initializer)) {
          const imp = importsOf(jsSf).get(m.initializer.text)
          if (imp) ir.basePathConst = { name: imp.name, pyModule: pyModuleOfRel(relOf(path.resolve(path.dirname(jsFile), imp.from))) }
        }
        if (ir.basePath === null) issues.push({ where: `${rel}#${className}`, reason: `unresolved basePath ${m.initializer.getText()}` })
      }
    }

    const dtsMembers = new Map()
    for (const m of dtsCls.members) {
      const name = m.name?.getText()
      if (!name) continue
      if (!dtsMembers.has(name)) dtsMembers.set(name, [])
      dtsMembers.get(name).push(m)
    }

    for (const m of jsCls.members) {
      if (!ts.isMethodDeclaration(m)) continue
      const name = m.name.getText()
      const decls = dtsMembers.get(name) ?? []
      const isPrivate = decls.some((d) => d.modifiers?.some((x) => x.kind === ts.SyntaxKind.PrivateKeyword || x.kind === ts.SyntaxKind.ProtectedKeyword))
      if (isPrivate || !decls.length) {
        ir.helpers.push({ name, pyName: `_${pyIdent(name)}`, js: m, params: m.parameters.map((p) => ({ name: p.name.getText(), pyName: pyIdent(p.name.getText()), kind: 'primitive', optional: !!p.questionToken || !!p.initializer })) })
        continue
      }
      const sigDecls = decls.filter((d) => ts.isMethodDeclaration(d))
      const sym = checker.getSymbolAtLocation(sigDecls[0].name)
      const method = {
        name,
        pyName: pyIdent(name),
        js: m,
        doc: jsdocOf(checker, sym),
        tags: tagsOf(checker, sym),
        overloads: sigDecls.length,
        params: [],
        returnType: null,
      }
      const sig = checker.getSignatureFromDeclaration(sigDecls[sigDecls.length - 1])
      method.returnType = unwrapPromise(checker, checker.getReturnTypeOfSignature(sig))
      method.signatures = sigDecls.map((d) => {
        const s = checker.getSignatureFromDeclaration(d)
        return s.getParameters().map((p) => p.name)
      })
      const declNode = sigDecls[sigDecls.length - 1]
      declNode.parameters.forEach((pNode, i) => {
        const pSym = sig.getParameters()[i]
        const type = checker.getTypeOfSymbolAtLocation(pSym, pNode)
        const ir = paramIR(checker, pNode.name.getText(), !!pNode.questionToken || !!pNode.initializer, type, pNode)
        // Defaults live in the JS (`params = {}`, `all = false`); the .d.ts only says `?`.
        const jsParam = m.parameters[i]
        if (jsParam?.initializer) {
          ir.jsInit = jsParam.initializer
          ir.optional = true
        }
        if (jsParam && !ts.isIdentifier(jsParam.name)) ir.jsPattern = true
        // Overloads (`list(id, params?)` / `list(id, month, params?)`): a parameter missing
        // from some overload is optional.
        if (method.signatures.some((names) => !names.includes(ir.name))) ir.optional = true
        method.params.push(ir)
      })
      ir.methods.push(method)
    }
    modulesByKey.set(key, ir)
    return ir
  }

  // Top-level accessors come from the SesameSDK constructor.
  const indexJs = path.join(dist, 'index.js')
  const indexSf = js.get(indexJs)
  const indexImports = importsOf(indexSf)
  const sdkCls = findClass(indexSf, 'SesameSDK')
  const indexDts = program.getSourceFile(path.join(dist, 'index.d.ts'))
  const sdkDts = findClass(indexDts, 'SesameSDK')
  const fieldDocs = new Map()
  for (const m of sdkDts.members) {
    if (ts.isPropertyDeclaration(m)) fieldDocs.set(m.name.getText(), jsdocOf(checker, checker.getSymbolAtLocation(m.name)))
  }

  const accessors = []
  const contexts = []
  for (const { field, className } of constructorWiring(sdkCls)) {
    const imp = indexImports.get(className)
    if (!imp || !imp.from.startsWith('./modules/private/')) continue
    const target = path.resolve(dist, imp.from)
    const sf = js.get(target)
    const cls = findClass(sf, imp.name)
    const extendsBase = cls.heritageClauses?.[0]?.types[0]?.expression.getText() === 'PrivateApiModule'
    const accessor = { tsName: field, pyName: pyIdent(field), doc: fieldDocs.get(field) ?? '' }
    if (extendsBase) {
      accessor.kind = 'module'
      accessor.module = moduleIR(target, imp.name)
    } else {
      accessor.kind = 'context'
      const ctxImports = importsOf(sf)
      const rel = relOf(target)
      const ctxDir = rel.split('/')[0]
      const ctx = {
        dir: ctxDir,
        pyPackage: pyModuleName(ctxDir),
        className: imp.name,
        doc: jsdocOf(checker, checker.getSymbolAtLocation(findClass(dtsFor(target), imp.name).name)),
        fields: [],
        reexports: [],
      }
      for (const w of constructorWiring(cls)) {
        const mi = ctxImports.get(w.className)
        const file = path.resolve(path.dirname(target), mi.from)
        ctx.fields.push({ tsName: w.field, pyName: pyIdent(w.field), module: moduleIR(file, mi.name) })
      }
      for (const st of sf.statements) {
        if (ts.isExportDeclaration(st) && !st.exportClause && st.moduleSpecifier) {
          ctx.reexports.push(relOf(path.resolve(path.dirname(target), st.moduleSpecifier.text)))
        }
      }
      accessor.context = ctx
      contexts.push(ctx)
    }
    accessors.push(accessor)
  }

  // Module classes no accessor reaches (reported, not generated).
  const unwired = []
  for (const [file, sf] of js) {
    if (!file.startsWith(privateDir + path.sep)) continue
    for (const st of sf.statements) {
      if (!ts.isClassDeclaration(st) || !st.name) continue
      if (st.heritageClauses?.[0]?.types[0]?.expression.getText() !== 'PrivateApiModule') continue
      if (!modulesByKey.has(`${file}#${st.name.text}`)) unwired.push(`${relOf(file)}#${st.name.text}`)
    }
  }

  return { accessors, contexts, modules: [...modulesByKey.values()], unwired, issues }
}

function unwrapPromise(checker, type) {
  const sym = type.getSymbol()
  if (sym?.name === 'Promise') return checker.getTypeArguments(type)[0]
  return type
}

const BUILTIN_FILE = '/typescript/lib/'

function builtinName(type) {
  const sym = type.aliasSymbol ?? type.getSymbol()
  const file = sym?.declarations?.[0]?.getSourceFile().fileName ?? ''
  return file.includes(BUILTIN_FILE) ? sym.name : null
}

/** Classify a parameter: how it maps onto the Python signature. */
export function paramIR(checker, name, optional, type, node) {
  const p = { name, pyName: pyIdent(name), optional, type, kind: 'any', props: [], hasIndex: false }
  let t = type
  if (t.flags & F.Union) {
    const kept = t.types.filter((x) => !(x.flags & (F.Undefined | F.Void)))
    if (kept.length !== t.types.length) {
      p.optional = true
      if (kept.length === 1) t = kept[0]
    }
  }
  p.definedType = t
  const isPrimitive = (x) =>
    !!(x.flags & (F.String | F.Number | F.Boolean | F.StringLiteral | F.NumberLiteral | F.BooleanLiteral | F.Null | F.TemplateLiteral | F.BigInt | F.Enum | F.EnumLiteral))
  const members = t.flags & F.Union ? t.types.filter((x) => !(x.flags & (F.Undefined | F.Void))) : [t]

  if (members.every(isPrimitive)) p.kind = 'primitive'
  else if (members.length === 1 && builtinName(t) === 'FormData') p.kind = 'formdata'
  else if (members.length === 1 && ['Blob', 'File'].includes(builtinName(t))) p.kind = 'blob'
  else if (members.every((x) => checker.isArrayType(x) || checker.isTupleType(x))) p.kind = 'array'
  else if (members.length === 1 && t.flags & (F.Any | F.Unknown)) p.kind = 'any'
  else if (members.length === 1 && (t.flags & F.Object || t.flags & F.Intersection) && !builtinName(t) && !checker.getSignaturesOfType(t, ts.SignatureKind.Call).length) {
    const props = checker.getPropertiesOfType(t)
    p.hasIndex = checker.getIndexInfosOfType(t).length > 0
    if (!props.length) p.kind = 'dict'
    else {
      p.kind = 'object'
      for (const prop of props) {
        const decl = prop.valueDeclaration ?? prop.declarations?.[0]
        const propType = decl ? checker.getTypeOfSymbolAtLocation(prop, decl) : checker.getTypeOfSymbol(prop)
        p.props.push({
          key: prop.name,
          optional: !!(prop.flags & ts.SymbolFlags.Optional),
          type: propType,
          doc: ts.displayPartsToString(prop.getDocumentationComment(checker)).trim(),
        })
      }
    }
  } else if (members.every((x) => x.flags & F.Object || x.flags & F.Intersection)) p.kind = 'dict'
  else p.kind = 'any'
  return p
}
