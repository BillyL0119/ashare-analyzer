import test from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, utimesSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { swapDist } from './swap_dist.mjs'

const DAY = 86400e3
const put = (path, text, ageDays = 0, now = Date.now()) => {
  writeFileSync(path, text)
  const t = (now - ageDays * DAY) / 1000
  utimesSync(path, t, t)
}

function folders() {
  const root = mkdtempSync(join(tmpdir(), 'swap-dist-'))
  for (const d of ['dist/assets', 'dist/cases', 'dist.next/assets']) mkdirSync(join(root, d), { recursive: true })
  return root
}

test('the new build takes the old one\'s place, keeping the backend\'s pages and recent script files', () => {
  const now = Date.now()
  const root = folders()
  put(join(root, 'dist/index.html'), 'old page')
  put(join(root, 'dist/cases/12.html'), 'case 12')
  put(join(root, 'dist/assets/App-old.js'), 'old app', 2, now)        // two days old: kept for open tabs
  put(join(root, 'dist/assets/App-ancient.js'), 'older app', 9, now)  // older than a week: left behind
  put(join(root, 'dist/assets/shared-same.js'), 'from the old build', 1, now)
  put(join(root, 'dist.next/index.html'), 'new page')
  put(join(root, 'dist.next/assets/App-new.js'), 'new app')
  put(join(root, 'dist.next/assets/shared-same.js'), 'from the new build')
  mkdirSync(join(root, 'dist.old-123/assets'), { recursive: true })                // left by a swap cut short

  assert.equal(swapDist(root, { now }), 1)
  assert.equal(readFileSync(join(root, 'dist/index.html'), 'utf8'), 'new page')
  assert.equal(readFileSync(join(root, 'dist/cases/12.html'), 'utf8'), 'case 12')
  assert.deepEqual(readdirSync(join(root, 'dist/assets')).sort(), ['App-new.js', 'App-old.js', 'shared-same.js'])
  assert.equal(readFileSync(join(root, 'dist/assets/shared-same.js'), 'utf8'), 'from the new build')   // never overwritten
  assert.ok(!existsSync(join(root, 'dist.next')))
  assert.deepEqual(readdirSync(root).sort(), ['dist'])                                   // no old folder left behind
})

test('a first build has nothing to carry over; an unfinished one is refused and the served folder stays', () => {
  const root = mkdtempSync(join(tmpdir(), 'swap-dist-'))
  mkdirSync(join(root, 'dist.next/assets'), { recursive: true })
  assert.throws(() => swapDist(root), /no index\.html/)
  assert.ok(!existsSync(join(root, 'dist')))
  put(join(root, 'dist.next/index.html'), 'first')
  assert.equal(swapDist(root), 0)
  assert.equal(readFileSync(join(root, 'dist/index.html'), 'utf8'), 'first')

  const served = folders()
  put(join(served, 'dist/index.html'), 'still served')
  assert.throws(() => swapDist(served), /no index\.html/)                     // dist.next was left half-built
  assert.equal(readFileSync(join(served, 'dist/index.html'), 'utf8'), 'still served')
})
