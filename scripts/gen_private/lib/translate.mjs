// Translates the compiled JS body of a Private API method into Python.
//
// Only a closed subset of JS is understood: the shapes the TS modules actually use
// (`return this.<verb>(path, payload)`, template paths, object literals, `??`,
// ternaries, simple `const`/`if`). Anything else throws Untranslatable, so the
// method is flagged in REPORT.md and must come from an override instead of a guess.

import ts from 'typescript'
import { pyIdent, pyStr } from './naming.mjs'

export class Untranslatable extends Error {}

const VERBS = {
  get: '_get',
  getData: '_get_data',
  getArrayBuffer: '_get_array_buffer',
  post: '_post',
  postData: '_post_data',
  put: '_put',
  putData: '_put_data',
  patch: '_patch',
  patchData: '_patch_data',
  del: '_del',
}

/** Python string literal with the given quote char (single quotes inside f-strings, pre-3.12). */
function quoteStr(value, q) {
  if (q === '"') return pyStr(value)
  const body = JSON.stringify(value).slice(1, -1).replace(/\\"/g, '"').replace(/'/g, "\\'")
  return `'${body}'`
}

function fstringText(text) {
  return JSON.stringify(text).slice(1, -1).replace(/\{/g, '{{').replace(/\}/g, '}}')
}

/**
 * env: Map<jsName, binding>
 *   binding.kind: 'kwobj' (object param exploded into kwargs; `.local` holds the rebuilt dict),
 *                 'value' (a plain Python variable), 'formdata'
 *   binding.py: Python expression for the whole value
 *   binding.props: Map<key, pyName> for 'kwobj'
 */
export class Translator {
  constructor({ env, helpers, used }) {
    this.env = env
    this.helpers = helpers // Map<jsName, pyName>
    this.used = used // Set of binding names whose whole value is referenced
    this.runtime = new Set() // helper names imported from _base / _unset
  }

  fail(node, why) {
    throw new Untranslatable(`${why}: \`${node.getText().replace(/\s+/g, ' ').slice(0, 120)}\``)
  }

  // ---- statements -------------------------------------------------------

  block(statements, indent, ret) {
    const lines = []
    statements.forEach((st, i) => {
      const isLast = i === statements.length - 1
      lines.push(...this.stmt(st, indent, ret, isLast))
    })
    return lines
  }

  stmt(node, indent, ret, isLast) {
    const pad = '    '.repeat(indent)
    if (ts.isReturnStatement(node)) {
      if (!node.expression) return isLast && ret.atTop ? [] : [`${pad}return None`]
      const value = this.expr(node.expression)
      if (ret.isVoid) {
        const out = [`${pad}${value}`]
        if (!(isLast && ret.atTop)) out.push(`${pad}return None`)
        return out
      }
      return [`${pad}return ${ret.wrap(value)}`]
    }
    if (ts.isVariableStatement(node)) {
      const out = []
      for (const d of node.declarationList.declarations) {
        if (!ts.isIdentifier(d.name)) this.fail(d, 'destructuring declaration')
        if (!d.initializer) this.fail(d, 'declaration without initializer')
        const py = this.local(d.name.text)
        out.push(`${pad}${py} = ${this.expr(d.initializer)}`)
      }
      return out
    }
    if (ts.isIfStatement(node)) {
      const out = [`${pad}if ${this.expr(node.expression)}:`]
      const inner = { ...ret, atTop: false }
      out.push(...this.branch(node.thenStatement, indent + 1, inner))
      let alt = node.elseStatement
      while (alt) {
        if (ts.isIfStatement(alt)) {
          out.push(`${pad}elif ${this.expr(alt.expression)}:`)
          out.push(...this.branch(alt.thenStatement, indent + 1, inner))
          alt = alt.elseStatement
        } else {
          out.push(`${pad}else:`)
          out.push(...this.branch(alt, indent + 1, inner))
          alt = null
        }
      }
      return out
    }
    if (ts.isExpressionStatement(node)) {
      return [`${pad}${this.expr(node.expression)}`]
    }
    if (ts.isBlock(node)) return this.block(node.statements, indent, ret)
    this.fail(node, `statement ${ts.SyntaxKind[node.kind]}`)
  }

  branch(node, indent, ret) {
    const lines = ts.isBlock(node) ? this.block(node.statements, indent, ret) : this.stmt(node, indent, ret, false)
    return lines.length ? lines : [`${'    '.repeat(indent)}pass`]
  }

  local(jsName) {
    const py = pyIdent(jsName)
    this.env.set(jsName, { kind: 'value', py })
    return py
  }

  // ---- expressions ------------------------------------------------------

  expr(node, q = '"') {
    const k = ts.SyntaxKind
    switch (node.kind) {
      case k.StringLiteral:
      case k.NoSubstitutionTemplateLiteral:
        return quoteStr(node.text, q)
      case k.NumericLiteral:
        return node.text
      case k.TrueKeyword:
        return 'True'
      case k.FalseKeyword:
        return 'False'
      case k.NullKeyword:
        return 'None'
      case k.ParenthesizedExpression:
        return this.expr(node.expression, q)
      case k.AwaitExpression:
        return this.expr(node.expression, q)
      case k.NonNullExpression:
        return this.expr(node.expression, q)
      case k.AsExpression:
        return this.expr(node.expression, q)
      case k.Identifier:
        return this.ident(node)
      case k.TemplateExpression:
        return this.template(node, q)
      case k.PropertyAccessExpression:
        return this.property(node, q)
      case k.CallExpression:
        return this.call(node, q)
      case k.ConditionalExpression:
        return `(${this.expr(node.whenTrue, q)} if ${this.cond(node.condition, q)} else ${this.expr(node.whenFalse, q)})`
      case k.BinaryExpression:
        return this.binary(node, q)
      case k.PrefixUnaryExpression:
        if (node.operator === k.ExclamationToken) return `(not ${this.expr(node.operand, q)})`
        if (node.operator === k.MinusToken && ts.isNumericLiteral(node.operand)) return `-${node.operand.text}`
        break
      case k.ObjectLiteralExpression:
        return this.object(node, q)
      case k.ArrayLiteralExpression:
        if (node.elements.some((e) => ts.isSpreadElement(e))) this.fail(node, 'array spread')
        return `[${node.elements.map((e) => this.expr(e, q)).join(', ')}]`
    }
    this.fail(node, `expression ${ts.SyntaxKind[node.kind]}`)
  }

  cond(node, q) {
    return this.expr(node, q)
  }

  ident(node) {
    if (node.text === 'undefined') {
      this.runtime.add('UNSET')
      return 'UNSET'
    }
    const b = this.env.get(node.text)
    if (!b) this.fail(node, 'unknown identifier')
    if (b.kind === 'formdata') this.fail(node, 'FormData used as a value')
    this.used.add(node.text)
    return b.py
  }

  template(node, q) {
    if (q !== '"') this.fail(node, 'nested template literal')
    let out = fstringText(node.head.text)
    for (const span of node.templateSpans) {
      out += `{${this.expr(span.expression, "'")}}`
      out += fstringText(span.literal.text)
    }
    return `f"${out}"`
  }

  /** `obj.key` / `obj?.key`. */
  property(node, q) {
    const name = node.name.text
    const target = node.expression
    // this.config.<x>
    if (ts.isPropertyAccessExpression(target) && target.expression.kind === ts.SyntaxKind.ThisKeyword && target.name.text === 'config') {
      return `self._config.${pyIdent(name)}`
    }
    if (ts.isIdentifier(target)) {
      const b = this.env.get(target.text)
      if (b?.kind === 'kwobj') {
        const py = b.props.get(name)
        if (py) return py
        if (b.extra) {
          this.runtime.add('js_get')
          this.used.add(target.text)
          return `js_get(${b.py}, ${quoteStr(name, q)})`
        }
        this.fail(node, `unknown property ${name}`)
      }
    }
    if (name === 'length') this.fail(node, '.length')
    this.runtime.add('js_get')
    return `js_get(${this.expr(target, q)}, ${quoteStr(name, q)})`
  }

  call(node, q) {
    const callee = node.expression
    const args = node.arguments
    if (ts.isIdentifier(callee)) {
      if (callee.text === 'encodeURIComponent' && args.length === 1) {
        this.runtime.add('encode')
        return `encode(${this.expr(args[0], q)})`
      }
      if (callee.text === 'String' && args.length === 1) {
        this.runtime.add('js_string')
        return `js_string(${this.expr(args[0], q)})`
      }
      if (callee.text === 'joinListFilters' && args.length === 1) {
        this.runtime.add('join_list_filters')
        return `join_list_filters(${this.expr(args[0], q)})`
      }
      this.fail(node, `call to ${callee.text}`)
    }
    if (ts.isPropertyAccessExpression(callee)) {
      const target = callee.expression
      const name = callee.name.text
      if (ts.isIdentifier(target) && target.text === 'Array' && name === 'isArray' && args.length === 1) {
        return `isinstance(${this.expr(args[0], q)}, list)`
      }
      if (target.kind === ts.SyntaxKind.ThisKeyword) {
        if (VERBS[name]) return `self.${VERBS[name]}(${this.args(args, q)})`
        if (name === 'path') return `self._path(${this.args(args, q)})`
        if (this.helpers.has(name)) return `self.${this.helpers.get(name)}(${this.args(args, q)})`
        this.fail(node, `this.${name}()`)
      }
      // this.http.get(...) / this.http.upload(...)
      if (ts.isPropertyAccessExpression(target) && target.expression.kind === ts.SyntaxKind.ThisKeyword && target.name.text === 'http') {
        if (name === 'get' || name === 'getData') {
          const rendered = this.args(args, q)
          return `self._http.${name === 'get' ? 'get' : 'get_data'}(${rendered})`
        }
        if (name === 'upload' && args.length === 2 && ts.isIdentifier(args[1])) {
          const b = this.env.get(args[1].text)
          if (b?.kind === 'formdata') return `self._http.upload(${this.expr(args[0], q)}, data=data, files=files)`
        }
        this.fail(node, `this.http.${name}()`)
      }
    }
    this.fail(node, 'call')
  }

  args(args, q) {
    // Trailing `undefined` arguments are the same as leaving them out.
    const list = [...args]
    while (list.length && ts.isIdentifier(list[list.length - 1]) && list[list.length - 1].text === 'undefined') list.pop()
    return list.map((a) => this.expr(a, q)).join(', ')
  }

  binary(node, q) {
    const k = ts.SyntaxKind
    const op = node.operatorToken.kind
    const isUndef = (n) => ts.isIdentifier(n) && n.text === 'undefined'
    const isNull = (n) => n.kind === k.NullKeyword
    const typeofCmp = () => {
      const [t, lit] = ts.isTypeOfExpression(node.left) ? [node.left, node.right] : [node.right, node.left]
      if (!ts.isTypeOfExpression(t) || !ts.isStringLiteral(lit)) return null
      const v = this.expr(t.expression, q)
      const checks = {
        string: `isinstance(${v}, str)`,
        boolean: `isinstance(${v}, bool)`,
        number: `(isinstance(${v}, (int, float)) and not isinstance(${v}, bool))`,
        undefined: `${v} is UNSET`,
      }
      const check = checks[lit.text]
      if (!check) this.fail(node, `typeof ... === '${lit.text}'`)
      if (lit.text === 'undefined') this.runtime.add('UNSET')
      const negate = op === k.ExclamationEqualsEqualsToken || op === k.ExclamationEqualsToken
      return negate ? `(not ${check})` : check
    }
    switch (op) {
      case k.EqualsEqualsEqualsToken:
      case k.ExclamationEqualsEqualsToken: {
        const t = typeofCmp()
        if (t) return t
        const neg = op === k.ExclamationEqualsEqualsToken
        const [a, b] = isUndef(node.left) || isNull(node.left) ? [node.right, node.left] : [node.left, node.right]
        if (isUndef(b)) {
          this.runtime.add('UNSET')
          return `${this.expr(a, q)} ${neg ? 'is not' : 'is'} UNSET`
        }
        if (isNull(b)) return `${this.expr(a, q)} ${neg ? 'is not' : 'is'} None`
        return `${this.expr(a, q)} ${neg ? '!=' : '=='} ${this.expr(b, q)}`
      }
      case k.EqualsEqualsToken:
      case k.ExclamationEqualsToken: {
        const t = typeofCmp()
        if (t) return t
        const neg = op === k.ExclamationEqualsToken
        const [a, b] = isUndef(node.left) || isNull(node.left) ? [node.right, node.left] : [node.left, node.right]
        if (isUndef(b) || isNull(b)) {
          this.runtime.add('is_nullish')
          return neg ? `(not is_nullish(${this.expr(a, q)}))` : `is_nullish(${this.expr(a, q)})`
        }
        this.fail(node, 'loose equality')
        break
      }
      case k.QuestionQuestionToken:
        this.runtime.add('coalesce')
        return `coalesce(${this.expr(node.left, q)}, ${this.expr(node.right, q)})`
      case k.BarBarToken:
        return `(${this.expr(node.left, q)} or ${this.expr(node.right, q)})`
      case k.AmpersandAmpersandToken:
        return `(${this.expr(node.left, q)} and ${this.expr(node.right, q)})`
    }
    this.fail(node, `operator ${ts.tokenToString(op)}`)
  }

  object(node, q) {
    if (!node.properties.length) return '{}'
    const parts = []
    for (const p of node.properties) {
      if (ts.isPropertyAssignment(p)) {
        const key = ts.isIdentifier(p.name) || ts.isStringLiteral(p.name) ? p.name.text : this.fail(p, 'computed key')
        parts.push(`${quoteStr(key, q)}: ${this.expr(p.initializer, q)}`)
      } else if (ts.isShorthandPropertyAssignment(p)) {
        parts.push(`${quoteStr(p.name.text, q)}: ${this.ident(p.name)}`)
      } else if (ts.isSpreadAssignment(p)) {
        parts.push(`**(${this.expr(p.expression, q)} or {})`)
      } else this.fail(p, 'object member')
    }
    // JSON.stringify and the query builder drop `undefined` members.
    this.runtime.add('omit_unset')
    return `omit_unset({${parts.join(', ')}})`
  }
}
