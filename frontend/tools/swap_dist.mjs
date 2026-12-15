// The last step of `npm run build`: the new build, made in dist.next, takes the place of the folder being served
// (dist) in one move, so visitors never get a half-built site. Until 2026-12-16 the build emptied dist first, and for
// the minute or so it took every address answered 404 or a blank page (site sweep). A build that fails before this
// step leaves the served folder as it was.
//
// Carried over from the folder being replaced:
//   cases/   the pages the backend writes (backend/services/case_pages.py). It notices the new index.html within
//            30 s and writes them again for the new build; until then the old ones keep working.
//   assets/  script and style files of builds from the last KEEP_DAYS days that the new build no longer has, so a
//            tab opened before the deploy can still load its lazy pages (and the old case pages their scripts).
//            Their dates are kept, so a file leaves KEEP_DAYS after the build that made it.
//
//   node tools/swap_dist.mjs          (run from frontend/ by `npm run build`)
import { cpSync, existsSync, readdirSync, renameSync, rmSync, statSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const KEEP_DAYS = 7

export function swapDist(root, { now = Date.now(), keepDays = KEEP_DAYS } = {}) {
  const next = join(root, 'dist.next')
  const live = join(root, 'dist')
  if (!existsSync(join(next, 'index.html'))) throw new Error('dist.next has no index.html: the served folder is left as it is')

  let kept = 0
  if (existsSync(live)) {
    const cases = join(live, 'cases')
    if (existsSync(cases) && !existsSync(join(next, 'cases'))) {
      cpSync(cases, join(next, 'cases'), { recursive: true, preserveTimestamps: true })
    }
    const oldAssets = join(live, 'assets')
    const newAssets = join(next, 'assets')
    if (existsSync(oldAssets) && existsSync(newAssets)) {
      const cutoff = now - keepDays * 86400e3
      const have = new Set(readdirSync(newAssets))
      for (const name of readdirSync(oldAssets)) {
        if (have.has(name)) continue
        const from = join(oldAssets, name)
        const st = statSync(from)
        if (!st.isFile() || st.mtimeMs < cutoff) continue
        cpSync(from, join(newAssets, name), { preserveTimestamps: true })
        kept += 1
      }
    }
  }

  // A folder left by a swap that was cut short
  for (const name of readdirSync(root)) if (name.startsWith('dist.old-')) rmSync(join(root, name), { recursive: true, force: true })
  // Two renames: the moment between them is a few microseconds, against a minute of missing files before
  const old = `${live}.old-${process.pid}`
  if (existsSync(live)) renameSync(live, old)
  renameSync(next, live)
  if (existsSync(old)) rmSync(old, { recursive: true, force: true })
  return kept
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  try {
    const kept = swapDist(join(dirname(fileURLToPath(import.meta.url)), '..'))
    console.log(`dist: new build in place (${kept} files of earlier builds kept for open tabs)`)
  } catch (e) {
    console.error(`dist: ${e.message}`)
    process.exit(1)
  }
}
