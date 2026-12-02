// TS types (from the checker) → Python type expressions, plus the registry of
// pydantic models and Literal aliases those expressions refer to.

import path from 'node:path'
import ts from 'typescript'

const F = ts.TypeFlags

/** Python module (dotted, under `sesamehr`) holding the declarations of a TS file. */
export function pyModuleOfTsFile(sdk, tsFile, moduleNameOf) {
  const rel = path.relative(sdk.dist, tsFile).replace(/\\/g, '/').replace(/\.d\.ts$|\.js$/, '')
  if (rel === 'types') return 'sesamehr.types'
  if (!rel.startsWith('modules/private/')) return null
  const parts = rel.slice('modules/private/'.length).split('/')
  return ['sesamehr', 'private', ...parts.map(moduleNameOf)].join('.')
}

export class TypeMapper {
  constructor(sdk, moduleNameOf) {
    this.sdk = sdk
    this.checker = sdk.checker
    this.moduleNameOf = moduleNameOf
    /** symbol → { kind: 'model'|'alias', name, module, symbol, typeParams } */
    this.decls = new Map()
    this.pending = []
  }

  isPrivateDecl(symbol) {
    const decl = symbol?.declarations?.[0]
    if (!decl) return false
    const file = decl.getSourceFile().fileName
    return file.startsWith(this.sdk.privateDir + path.sep)
  }

  isRootTypesDecl(symbol) {
    const decl = symbol?.declarations?.[0]
    return !!decl && decl.getSourceFile().fileName === path.join(this.sdk.dist, 'types.d.ts')
  }

  moduleOf(symbol) {
    return pyModuleOfTsFile(this.sdk, symbol.declarations[0].getSourceFile().fileName, this.moduleNameOf)
  }

  /** Register a declaration to emit, returning its entry. */
  declare(symbol, kind) {
    let entry = this.decls.get(symbol)
    if (!entry) {
      const decl = symbol.declarations[0]
      const typeParams = (decl.typeParameters ?? []).map((p) => p.name.text)
      entry = { kind, name: symbol.name, module: this.moduleOf(symbol), symbol, typeParams }
      this.decls.set(symbol, entry)
      this.pending.push(entry)
    }
    return entry
  }

  /** Does `type` (transitively) contain object types? Pure aliases (literals/primitives) don't. */
  isPure(type, seen = new Set()) {
    if (seen.has(type)) return true
    seen.add(type)
    if (type.flags & (F.Union | F.Intersection)) return type.types.every((t) => this.isPure(t, seen))
    if (type.flags & F.Object) {
      if (this.checker.isArrayType(type)) return this.isPure(this.checker.getTypeArguments(type)[0], seen)
      return false
    }
    return true
  }

  /** Is this an object type that maps to a pydantic model / dict (not an array, function, builtin)? */
  isObjectLike(type) {
    if (type.flags & F.Intersection) return type.types.every((t) => this.isObjectLike(t))
    if (!(type.flags & F.Object)) return false
    if (this.checker.isArrayType(type) || this.checker.isTupleType(type)) return false
    if (this.checker.getSignaturesOfType(type, ts.SignatureKind.Call).length) return false
    return true
  }

  builtinName(type) {
    const name = (type.aliasSymbol ?? type.getSymbol())?.name
    const decl = (type.aliasSymbol ?? type.getSymbol())?.declarations?.[0]
    const file = decl?.getSourceFile().fileName ?? ''
    if (!file.includes('/typescript/lib/')) return null
    return name
  }

  /**
   * Python type expression for `type`.
   * mode 'model': named object types become models (registered for emission).
   * mode 'param': named object types become `dict[str, Any]` (request payloads stay dicts).
   * `imports` collects { module, name } pairs and typing names.
   */
  py(type, mode, imports, expanding = null) {
    const c = this.checker
    const typing = (n) => imports.typing.add(n)

    // Named aliases declared in the private modules (`expanding`: the alias being defined).
    if (type.aliasSymbol && type.aliasSymbol !== expanding && this.isPrivateDecl(type.aliasSymbol)) {
      const sym = type.aliasSymbol
      const declared = c.getDeclaredTypeOfSymbol(sym)
      if (this.isObjectLike(declared)) {
        if (mode === 'param') return this.dictOf(type, mode, imports)
        return this.refModel(sym, type.aliasTypeArguments ?? [], mode, imports)
      }
      if (this.isPure(declared) && !(declared.flags & F.TypeParameter)) {
        const entry = this.declare(sym, 'alias')
        imports.refs.add(`${entry.module}:${entry.name}`)
        return entry.name
      }
      // Impure union alias (e.g. `A | B` of interfaces): expand in place.
    }

    if (type.aliasSymbol?.name === 'Record' && this.builtinName(type) === 'Record') {
      const [, value] = type.aliasTypeArguments ?? []
      typing('Any')
      return `dict[str, ${value ? this.py(value, mode, imports) : 'Any'}]`
    }

    if (type.flags & (F.Any | F.Unknown | F.Never)) {
      typing('Any')
      return 'Any'
    }
    if (type.flags & F.TypeParameter) {
      // Method-level generics (`employees<T = unknown>(): Promise<T>`) are caller casts: Any.
      const owner = type.getSymbol()?.declarations?.[0]?.parent
      if (!owner || !(ts.isInterfaceDeclaration(owner) || ts.isTypeAliasDeclaration(owner))) {
        typing('Any')
        return 'Any'
      }
      const name = type.getSymbol()?.name ?? 'T'
      imports.typeVars.add(name)
      return name
    }
    if (type.flags & F.NonPrimitive) {
      typing('Any')
      return 'dict[str, Any]'
    }
    if (type.flags & (F.String | F.TemplateLiteral | F.StringMapping)) return 'str'
    if (type.flags & F.Number) return 'float'
    if (type.flags & F.BigInt) return 'int'
    if (type.flags & F.Boolean) return 'bool'
    if (type.flags & (F.Null | F.Undefined | F.Void)) return 'None'
    if (type.flags & F.StringLiteral) {
      typing('Literal')
      return `Literal[${JSON.stringify(type.value)}]`
    }
    if (type.flags & F.NumberLiteral) {
      typing('Literal')
      return `Literal[${type.value}]`
    }
    if (type.flags & F.BooleanLiteral) {
      typing('Literal')
      return `Literal[${c.typeToString(type) === 'true' ? 'True' : 'False'}]`
    }
    if (type.flags & F.Union) return this.union(type.types, mode, imports)
    if (type.flags & F.Intersection) return this.dictOf(type, mode, imports)

    if (type.flags & F.Object) {
      if (c.isArrayType(type)) return `list[${this.py(c.getTypeArguments(type)[0], mode, imports)}]`
      if (c.isTupleType(type)) {
        typing('Any')
        return 'list[Any]'
      }
      const builtin = this.builtinName(type)
      if (builtin) {
        if (builtin === 'Blob' || builtin === 'File') {
          imports.base.add('FileContent')
          return 'FileContent'
        }
        if (['ArrayBuffer', 'Uint8Array', 'ArrayBufferLike'].includes(builtin)) return 'bytes'
        if (builtin === 'Date') return 'str'
        if (builtin === 'Promise') return this.py(c.getTypeArguments(type)[0], mode, imports)
        typing('Any')
        return 'Any'
      }
      if (c.getSignaturesOfType(type, ts.SignatureKind.Call).length) {
        typing('Any')
        return 'Any'
      }
      const sym = type.getSymbol()
      if (sym && sym.flags & ts.SymbolFlags.Interface) {
        if (mode === 'param') return this.dictOf(type, mode, imports)
        if (this.isPrivateDecl(sym)) {
          const args = type.flags & F.Object && type.objectFlags & ts.ObjectFlags.Reference ? c.getTypeArguments(type) : []
          return this.refModel(sym, args, mode, imports)
        }
        if (this.isRootTypesDecl(sym)) {
          const args = type.objectFlags & ts.ObjectFlags.Reference ? c.getTypeArguments(type) : []
          imports.refs.add(`sesamehr.types:${sym.name}`)
          return args.length ? `${sym.name}[${args.map((a) => this.py(a, mode, imports)).join(', ')}]` : sym.name
        }
      }
      return this.dictOf(type, mode, imports)
    }
    typing('Any')
    return 'Any'
  }

  refModel(sym, args, mode, imports) {
    const entry = this.declare(sym, 'model')
    imports.refs.add(`${entry.module}:${entry.name}`)
    if (!entry.typeParams.length) return entry.name
    const rendered = entry.typeParams.map((_, i) => (args[i] ? this.py(args[i], mode, imports) : 'Any'))
    if (rendered.includes('Any')) imports.typing.add('Any')
    return `${entry.name}[${rendered.join(', ')}]`
  }

  dictOf(type, mode, imports) {
    imports.typing.add('Any')
    const c = this.checker
    if (!c.getPropertiesOfType(type).length) {
      const info = c.getIndexInfosOfType(type)[0]
      if (info) return `dict[str, ${this.py(info.type, mode, imports)}]`
    }
    return 'dict[str, Any]'
  }

  union(members, mode, imports) {
    const c = this.checker
    const out = []
    const literals = []
    let hasTrue = false
    let hasFalse = false
    for (const m of members) {
      if (m.flags & F.BooleanLiteral) {
        if (c.typeToString(m) === 'true') hasTrue = true
        else hasFalse = true
        continue
      }
      if (m.flags & (F.StringLiteral | F.NumberLiteral) && !(m.aliasSymbol && this.isPrivateDecl(m.aliasSymbol))) {
        literals.push(m.flags & F.StringLiteral ? JSON.stringify(m.value) : String(m.value))
        continue
      }
      out.push(this.py(m, mode, imports))
    }
    const parts = []
    if (literals.length) {
      imports.typing.add('Literal')
      parts.push(`Literal[${literals.join(', ')}]`)
    }
    if (hasTrue && hasFalse) parts.push('bool')
    else if (hasTrue) {
      imports.typing.add('Literal')
      parts.push('Literal[True]')
    } else if (hasFalse) {
      imports.typing.add('Literal')
      parts.push('Literal[False]')
    }
    parts.push(...out)
    const unique = [...new Set(parts)]
    if (unique.includes('Any')) return 'Any'
    // `None` last reads better (`str | None`).
    const withoutNone = unique.filter((p) => p !== 'None')
    if (withoutNone.length !== unique.length) withoutNone.push('None')
    return withoutNone.join(' | ')
  }

  /** Python type of an optional member/argument: `undefined` is not part of it (UNSET covers it). */
  pyDefined(type, mode, imports) {
    if (!(type.flags & F.Union)) return this.py(type, mode, imports)
    const kept = type.types.filter((t) => !(t.flags & (F.Undefined | F.Void)))
    if (kept.length === type.types.length) return this.py(type, mode, imports)
    if (kept.length === 1) return this.py(kept[0], mode, imports)
    return this.union(kept, mode, imports)
  }
}

export function newImports() {
  return { typing: new Set(), refs: new Set(), base: new Set(), typeVars: new Set(), unset: new Set(), extra: new Set(), std: new Set() }
}
