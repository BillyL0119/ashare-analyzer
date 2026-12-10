/* global process */
import { createHash } from 'node:crypto'
import { relative, sep } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Content-Security-Policy for the production page (build only: the dev server injects inline
// scripts of its own). Inline scripts are allowed by hash, so an injected <script> cannot run.
// Styles keep 'unsafe-inline' because React style={...} props are inline style attributes.
const SUPABASE = 'https://yanbnkraietnntyqhtck.supabase.co'
function contentSecurityPolicy() {
  return {
    name: 'bfs-csp',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(html) {
        const hashes = []
        for (const m of html.matchAll(/<script(?![^>]*\bsrc=)([^>]*)>([\s\S]*?)<\/script>/g)) {
          if (/type="application\/(ld\+)?json"/.test(m[1])) continue   // data, never executed
          hashes.push(`'sha256-${createHash('sha256').update(m[2]).digest('base64')}'`)
        }
        const policy = [
          "default-src 'self'",
          `script-src 'self' ${hashes.join(' ')}`,
          "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
          "font-src 'self' data: https://fonts.gstatic.com",
          "img-src 'self' data: blob: https:",
          `connect-src 'self' ${SUPABASE} ${SUPABASE.replace('https:', 'wss:')}`,
          "worker-src 'self' blob:",
          "object-src 'none'",
          "base-uri 'self'",
          "form-action 'self'",
          'upgrade-insecure-requests',
        ].join('; ')
        return html.replace(/(<meta charset="[^"]*"\s*\/?>)/i, `$1\n    <meta http-equiv="Content-Security-Policy" content="${policy}" />`)
      },
    },
  }
}

// Which files each lazily loaded page needs, written into the page (build only).
//
// A page of the site is a file of its own plus the shared files it imports. When one of them fails to arrive
// (a phone on a poor connection), Safari remembers the failure for as long as the tab lives: asking for the same
// file again fails at once, without a request (measured in iOS 27.2 Safari on 2026-12-08). So src/utils/lazyRetry.js
// downloads a page's files with plain requests first, which can be repeated, and imports the page only when all of
// them are in the browser's cache. For that it has to know the file names, which exist only after the build:
//
//   1. every `lazyRetry(() => import('./x'))`, `lazyPage(...)`, `importRetry(...)` or `warm(...)` call gets the page's source path
//      as a second argument:  lazyRetry(() => import('./tabs/Paper'), 'mobile/tabs/Paper.jsx')
//   2. index.html gets <script type="application/json" id="bfs-chunks">{"mobile/tabs/Paper.jsx": ["/assets/..."]}</script>
//      with the files of each such page that the opening page has not already loaded;
//   3. the app's own start is handled the same way. Vite's <script type="module"> and <link rel="modulepreload">
//      tags are taken out of index.html and their files listed under "@start" (the script first): the inline
//      script in index.html downloads them, with retries, and then adds the script tag itself. A preloaded file
//      that fails is the worst case in Safari: it fails again, without a request, on a reload made right away.
//
// The build fails if a page named in step 1 has no entry in step 2, or if index.html does not look as step 3
// expects, so the pieces cannot drift apart unnoticed.
function chunkMap() {
  const MARK = '<!--bfs-chunks-->'          // where the table goes in index.html: before the script that reads it
  const CALL = /\b(lazyRetry|lazyPage|importRetry|warm)\(\s*\(\)\s*=>\s*import\(\s*(['"])([^'"]+)\2\s*\)\s*\)/g
  let root = ''
  const keyed = new Map()          // key -> absolute module id
  const keyOf = (id) => relative(`${root}${sep}src`, id.split('?')[0]).split(sep).join('/')
  return {
    name: 'bfs-chunk-map',
    apply: 'build',
    enforce: 'pre',
    configResolved(config) { root = config.root },
    async transform(code, id) {
      if (id.includes('node_modules') || !/\.(jsx?|tsx?)$/.test(id.split('?')[0]) || !CALL.test(code)) return null
      CALL.lastIndex = 0
      const found = [...code.matchAll(CALL)]
      const resolved = await Promise.all(found.map((m) => this.resolve(m[3], id)))
      let out = '', at = 0
      found.forEach((m, i) => {
        if (!resolved[i]?.id) this.error(`bfs-chunk-map: cannot resolve ${m[3]} from ${id}`)
        const key = keyOf(resolved[i].id)
        keyed.set(key, resolved[i].id.split('?')[0])
        out += code.slice(at, m.index) + m[0].slice(0, -1) + `, ${JSON.stringify(key)})`
        at = m.index + m[0].length
      })
      return { code: out + code.slice(at), map: null }
    },
    transformIndexHtml: {
      order: 'post',
      handler(html, ctx) {
        const chunks = Object.values(ctx.bundle || {}).filter((c) => c.type === 'chunk')
        const byFile = new Map(chunks.map((c) => [c.fileName, c]))
        const closure = (start) => {          // a chunk, everything it imports statically, and their stylesheets
          const files = new Set(), todo = [start]
          while (todo.length) {
            const c = todo.pop()
            if (!c || files.has(c.fileName)) continue
            files.add(c.fileName)
            for (const css of c.viteMetadata?.importedCss || []) files.add(css)
            for (const f of c.imports || []) todo.push(byFile.get(f))
          }
          return files
        }
        const entry = chunks.find((c) => c.isEntry)
        if (!entry) throw new Error('bfs-chunk-map: no entry chunk')
        const loaded = closure(entry)
        const table = {}
        for (const [key, id] of [...keyed].sort()) {
          const chunk = chunks.find((c) => c.facadeModuleId?.split('?')[0] === id) || chunks.find((c) => c.moduleIds?.some((m) => m.split('?')[0] === id))
          if (!chunk) throw new Error(`bfs-chunk-map: no built file for ${key}`)
          table[key] = [...closure(chunk)].filter((f) => !loaded.has(f)).map((f) => `/${f}`).sort()
        }
        // The start: the entry file first, then everything it imports statically (scripts only: the stylesheet
        // keeps its <link>, which the browser needs before it paints)
        const SCRIPT = /[ \t]*<script type="module" crossorigin src="\/([^"]+)"><\/script>\n?/g
        const PRELOAD = /[ \t]*<link rel="modulepreload" crossorigin href="\/([^"]+)">\n?/g
        const scripts = [...html.matchAll(SCRIPT)].map((m) => m[1])
        const preloads = [...html.matchAll(PRELOAD)].map((m) => m[1])
        const start = [entry.fileName, ...[...loaded].filter((f) => f.endsWith('.js') && f !== entry.fileName).sort()]
        if (scripts.length !== 1 || scripts[0] !== entry.fileName || preloads.some((f) => !start.includes(f)) || !html.includes(MARK)) {
          throw new Error(`bfs-chunk-map: index.html is not as expected (scripts ${scripts}, preloads ${preloads}, marker ${html.includes(MARK)})`)
        }
        table['@start'] = start.map((f) => `/${f}`)
        const json = JSON.stringify(table).replace(/</g, '\\u003c')
        return html.replace(SCRIPT, '').replace(PRELOAD, '').replace(MARK, `<script type="application/json" id="bfs-chunks">${json}</script>`)
      },
    },
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [chunkMap(), react(), contentSecurityPolicy()],
  server: {
    proxy: {
      '/api': {
        target: process.env.API_TARGET || 'http://localhost:8001',
        changeOrigin: true,
        secure: true,
      },
    },
  },
  preview: {
    proxy: {
      '/api': {
        target: process.env.API_TARGET || 'http://localhost:8001',
        changeOrigin: true,
        secure: true,
      },
    },
  },
  build: {
    rolldownOptions: {
      output: {
        // Charts only load with a page that draws one; the entry chunk must not reference that group.
        codeSplitting: {
          groups: [
            { name: 'vendor-react', test: /node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler)[\\/]/, priority: 20 },
            // tslib is shared by echarts and the Supabase client: left to the echarts group it made every
            // page that signs in (the whole phone site) download all of echarts for two tiny helpers
            { name: 'vendor-tslib', test: /node_modules[\\/]tslib[\\/]/, priority: 30 },
            { name: 'vendor-echarts', test: /node_modules[\\/](echarts|echarts-for-react|zrender|size-sensor)[\\/]/, priority: 10 },
            { name: 'vendor-recharts', test: /node_modules[\\/]recharts[\\/]/, priority: 10 },
          ],
        },
      },
    },
  },
})
