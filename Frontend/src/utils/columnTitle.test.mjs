// Test chon tieu de cot (B109). Chay: node --test src/utils/columnTitle.test.mjs (tu Frontend/)
// Nhan backend (planner_result.column_labels) LUON thang bang nhan FE; khoa khong co nhan -> duong lui FE.
// Doi so dong lenh qua bien moi truong B109_NHAN (JSON {lang: {khoa: nhan}}) — test python sinh tu columns.NHAN.
import test from 'node:test'
import assert from 'node:assert/strict'
import { chooseColumnTitle, keysForLabel } from './columnTitle.js'

const FE = (k) => 'FE:' + k // duong lui gia: neu thay chu nay thi FE da bo qua nhan backend

test('nhan backend thang duong lui FE (moi khoa co nhan)', () => {
  const labels = { grToWH: 'Nhập kho', closingQty: 'Tồn cuối kỳ', lineCode: 'Mã line' }
  for (const [k, v] of Object.entries(labels)) assert.equal(chooseColumnTitle(k, labels, FE), v)
})

test('khoa khong co nhan / nhan rong / labels hong -> duong lui FE', () => {
  const labels = { a: '', b: '   ', c: null, d: 5 }
  for (const k of ['a', 'b', 'c', 'd', 'khong_co']) assert.equal(chooseColumnTitle(k, labels, FE), 'FE:' + k)
  for (const bad of [null, undefined, [], 'x', 7]) assert.equal(chooseColumnTitle('grToWH', bad, FE), 'FE:grToWH')
})

test('khong lay nhan tu prototype (toString, constructor...)', () => {
  assert.equal(chooseColumnTitle('toString', {}, FE), 'FE:toString')
  assert.equal(chooseColumnTitle('constructor', { x: 'X' }, FE), 'FE:constructor')
})

test('khong co ham duong lui -> giu khoa', () => {
  assert.equal(chooseColumnTitle('abc', null), 'abc')
})

test('keysForLabel: nguoc cua nhan, chuan hoa khoang trang / hoa thuong / NFC', () => {
  const labels = { grToWH: 'Nhập kho', closingQty: 'Tồn cuối kỳ', giToLine: 'Xuất cho line' }
  assert.deepEqual(keysForLabel('nhập kho', labels), ['grToWH'])
  assert.deepEqual(keysForLabel('  Tồn   cuối kỳ ', labels), ['closingQty'])
  assert.deepEqual(keysForLabel('Tồn cuối kỳ', labels), ['closingQty']) // NFD
  assert.deepEqual(keysForLabel('kho', labels), [])
  assert.deepEqual(keysForLabel('', labels), [])
  assert.deepEqual(keysForLabel('Nhập kho', null), [])
  // hai khoa cung nhan -> ca hai (an / hien ca hai cot mang nhan do)
  assert.deepEqual(keysForLabel('Kế hoạch', { plan_qty: 'Kế hoạch', po_plan_qty: 'Kế hoạch' }).sort(), ['plan_qty', 'po_plan_qty'])
})

test('bang nhan that tu backend (B109_NHAN): moi khoa x moi ngon ngu -> dung nhan backend', () => {
  const raw = process.env.B109_NHAN
  if (!raw) return // chay rieng khong co bang -> chi cac ca tren
  const theoLang = JSON.parse(raw)
  let n = 0
  for (const [lang, labels] of Object.entries(theoLang)) {
    for (const [k, v] of Object.entries(labels)) {
      assert.equal(chooseColumnTitle(k, labels, FE), v, `${lang}/${k}`)
      assert.ok(keysForLabel(v, labels).includes(k), `nguoc ${lang}/${k}`)
      n += 1
    }
  }
  assert.ok(n > 100, 'bang nhan qua nho: ' + n)
})

// B109C: dimTitle + mergeColumnLabels
import { dimTitle, mergeColumnLabels } from './columnTitle.js'
import { DIM_KEYS } from './aggregateRows.js'

test('dimTitle: backend label of the dimension column wins (ko)', () => {
  const labels = { month: '월', lineCode: '라인', modelCode: '모델 코드' }
  assert.equal(dimTitle('month', labels, () => 'FALLBACK'), '월')
  assert.equal(dimTitle('line', labels, () => 'FALLBACK'), '라인')
  assert.equal(dimTitle('model', labels, () => 'FALLBACK'), '모델 코드')
  assert.equal(dimTitle('prodstatus', { productionStatusLabel: '상태' }, () => 'FALLBACK'), '상태')
  assert.equal(dimTitle('process', { processTypeCode: '공정 코드' }, () => 'FALLBACK'), '공정 코드')
})

test('dimTitle: no label -> fallback; DIM_KEYS matches aggregateRows dims', () => {
  assert.equal(dimTitle('month', {}, (d) => 'FB:' + d), 'FB:month')
  assert.equal(dimTitle('unknown_dim', {}, (d) => 'FB:' + d), 'FB:unknown_dim')
  assert.deepEqual(Object.keys(DIM_KEYS).sort(), ['date', 'line', 'model', 'month', 'processType', 'quarter', 'status', 'week', 'year'])
})

test('mergeColumnLabels: base wins, extra fills gaps, junk dropped', () => {
  const merged = mergeColumnLabels({ a: 'BASE', b: '' }, { a: 'EXTRA', c: 'C', d: null, e: '  ' })
  assert.deepEqual(merged, { a: 'BASE', c: 'C' })
  assert.deepEqual(mergeColumnLabels(null, null), {})
  assert.deepEqual(mergeColumnLabels({ x: 'X' }, 'not-an-object'), { x: 'X' })
})

