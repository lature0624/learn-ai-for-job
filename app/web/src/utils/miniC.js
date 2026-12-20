// 用途：M17-12b AI 固件把關（C1-1，2026-12-14）的小型 C 解釋器，前端試運行用；和後端 pathpilot/mini_c.py 同一套規則，改一邊要同時改另一邊。
//       int、unsigned long 都是 32 位會迴繞，整數相除去掉小數，uint16_t／int16_t 存入時截斷。代碼只來自題目，不執行用戶輸入，也不用 eval。

export const TICK = 100
const WARM = 5
const INT = 0, UINT = 1, FLOAT = 2
const TYPES = { bool: INT, int: INT, int16_t: INT, uint16_t: INT, 'unsigned long': UINT, float: FLOAT }
const CONST = { HIGH: 1, LOW: 0, true: 1, false: 0 }
const DECL = /^(unsigned long|uint16_t|int16_t|int|bool|float) (\w+) = (.+);$/
const PREC = { '||': 1, '&&': 2, '==': 3, '!=': 3, '<': 4, '>': 4, '<=': 4, '>=': 4, '+': 5, '-': 5, '*': 6, '/': 6 }

const wrap = (k, v) => (k === FLOAT ? v : k === UINT ? v >>> 0 : v | 0)
function store(typ, v) {
  if (typ === 'bool') return v ? 1 : 0
  if (typ === 'float') return v
  const n = Math.trunc(v)
  if (typ === 'uint16_t') return n & 0xffff
  if (typ === 'int16_t') return (n << 16) >> 16
  return wrap(TYPES[typ], n)
}

/** 表達式 → [類型, 求值函數]；類型在編譯時就定下來，和 C 一樣。 */
function expr(src, types) {
  const t = []
  const re = /\s*(\d+\.\d+|\d+|[A-Za-z_]\w*|\|\||&&|[=!<>]=|[-+*/<>!?:(),])/y
  const s0 = src.trim()
  while (re.lastIndex < s0.length) {
    const p = re.lastIndex
    const m = re.exec(s0)
    if (!m) throw new Error(`看不懂：${s0.slice(p)}`)
    t.push(m[1])
  }
  let i = 0
  const take = (want) => { if (want && t[i] !== want) throw new Error(`少了 ${want}`); return t[i++] }
  function full() {
    const c = binary(1)
    if (t[i] !== '?') return c
    take()
    const a = full()
    take(':')
    const b = full()
    return [Math.max(a[0], b[0]), (s) => (c[1](s) ? a[1](s) : b[1](s))]
  }
  function binary(lv) {
    let a = unary()
    while ((PREC[t[i]] || 0) >= lv) { const op = take(); a = join(op, a, binary(PREC[op] + 1)) }
    return a
  }
  function unary() {
    const x = take()
    if (x === '!') { const f = unary()[1]; return [INT, (s) => (f(s) ? 0 : 1)] }
    if (x === '-') { const [k, f] = unary(); return [k, (s) => wrap(k, -f(s))] }
    if (x === '(') { const e = full(); take(')'); return e }
    if (/^\d/.test(x)) { const v = Number(x); return [x.includes('.') ? FLOAT : INT, () => v] }
    if (t[i] === '(') {
      take()
      const pin = t[i] === ')' ? '' : take()
      take(')')
      if (x === 'millis') return [UINT, (s) => s.$now]
      if (x === 'readTemp') return [INT, (s) => s.$in.TEMP & 0xffff]
      if (x === 'analogRead' || x === 'digitalRead') return [INT, (s) => s.$in[pin]]
      throw new Error(`沒有這個函數：${x}`)
    }
    if (x in CONST) return [INT, () => CONST[x]]
    return [TYPES[types[x]], (s) => s[x]]
  }
  return full()
}
function join(op, a, b) {
  const k = Math.max(a[0], b[0]), f = a[1], g = b[1], w = (v) => wrap(k, v)
  const bool = (fn) => [INT, (s) => (fn(s) ? 1 : 0)]
  switch (op) {
    case '||': return bool((s) => f(s) || g(s))
    case '&&': return bool((s) => f(s) && g(s))
    case '+': return [k, (s) => w(f(s) + g(s))]
    case '-': return [k, (s) => w(f(s) - g(s))]
    case '*': return [k, k === FLOAT ? (s) => f(s) * g(s) : (s) => w(Math.imul(f(s), g(s)))]
    case '/': return [k, k === FLOAT ? (s) => f(s) / g(s) : (s) => Math.trunc(w(f(s)) / w(g(s)))]
    case '==': return bool((s) => w(f(s)) === w(g(s)))
    case '!=': return bool((s) => w(f(s)) !== w(g(s)))
    case '<': return bool((s) => w(f(s)) < w(g(s)))
    case '>': return bool((s) => w(f(s)) > w(g(s)))
    case '<=': return bool((s) => w(f(s)) <= w(g(s)))
    default: return bool((s) => w(f(s)) >= w(g(s)))
  }
}

/** 編譯整段程序：[初始化全局變量, 跑一次 loop]。 */
export function compileC(lines) {
  const types = {}
  const src = lines.map((x) => x.split('//')[0].trim()).filter(Boolean)
  const top = src.indexOf('void loop() {')
  const set = (name, typ, f) => (s) => { s[name] = store(typ, f(s)) }
  function one(x) {
    let m = DECL.exec(x)
    if (m) { const f = expr(m[3], types)[1]; types[m[2]] = m[1]; return set(m[2], m[1], f) }
    m = /^digitalWrite\((\w+), (.+)\);$/.exec(x)
    if (m) { const f = expr(m[2], types)[1], pin = m[1]; return (s) => { s.$out[pin] = f(s) ? 1 : 0 } }
    m = /^(\w+) = (.+);$/.exec(x)
    return set(m[1], types[m[1]], expr(m[2], types)[1])
  }
  function block(i) {
    const out = []
    while (!src[i].startsWith('}')) {
      if (!src[i].startsWith('if (')) { out.push(one(src[i])); i++; continue }
      const arms = []
      let head = src[i]
      for (;;) {
        const m = /^(?:\} else )?if \((.+)\) \{$/.exec(head)
        const cond = m ? expr(m[1], types)[1] : () => 1
        const r = block(i + 1)
        arms.push([cond, r[0]])
        i = r[1]
        head = src[i]
        if (head === '}') break
      }
      out.push((s) => { for (const [c, body] of arms) if (c(s)) { for (const f of body) f(s); return } })
      i++
    }
    return [out, i]
  }
  const init = src.slice(0, top).map(one)
  const body = block(top + 1)[0]
  return [(s) => init.forEach((f) => f(s)), (s) => { for (const f of body) f(s) }]
}

/** 輸入信號在某一刻的讀數：模擬量按折線，開關量保持到下一個點。 */
export function at(points, sec, step) {
  let last = points[0]
  for (const p of points) {
    if (p[0] > sec) return step ? last[1] : Math.floor(last[1] + (p[1] - last[1]) * (sec - last[0]) / (p[0] - last[0]) + 0.5)
    last = p
  }
  return last[1]
}

/** 把程序在一個用例上跑完：每個輸出引腳每次 loop 後的電平。 */
export function run(lines, c, chans, outs) {
  const [start, loop] = compileC(lines)
  const s = { $out: Object.fromEntries(outs.map((p) => [p, 0])), $now: 0, $in: {} }
  start(s)
  const n = Math.round(c.sec * 1000 / TICK), got = Object.fromEntries(outs.map((p) => [p, []]))
  for (let k = c.t0 ? -WARM : 0; k < n; k++) {
    const sec = Math.max(k, 0) * TICK / 1000
    s.$now = (k < 0 ? (k + WARM) * TICK : c.t0 + k * TICK) % 4294967296
    for (const ch of chans) s.$in[ch.pin] = at(c.in[ch.pin], sec, !!ch.sw)
    loop(s)
    if (k >= 0) for (const p of outs) got[p].push(s.$out[p])
  }
  return got
}
