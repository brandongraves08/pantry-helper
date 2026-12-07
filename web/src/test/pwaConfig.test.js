import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { beforeAll, describe, expect, it } from 'vitest'

const webRoot = process.cwd()
const nginxConfig = readFileSync(resolve(webRoot, 'pantry.conf'), 'utf8')
const viteConfig = readFileSync(resolve(webRoot, 'vite.config.js'), 'utf8')
const indexHtml = readFileSync(resolve(webRoot, 'index.html'), 'utf8')
const readme = readFileSync(resolve(webRoot, '..', 'README.md'), 'utf8')
const distRoot = resolve(webRoot, 'dist')
let builtManifest
let builtWorker
let builtHtml

beforeAll(() => {
  execFileSync('npm', ['run', 'build'], { cwd: webRoot, stdio: 'pipe' })
  builtManifest = JSON.parse(readFileSync(resolve(distRoot, 'manifest.webmanifest'), 'utf8'))
  builtWorker = readFileSync(resolve(distRoot, 'sw.js'), 'utf8')
  builtHtml = readFileSync(resolve(distRoot, 'index.html'), 'utf8')
}, 120_000)

describe('Pantry Helper PWA shell', () => {
  it('serves the webmanifest with the installable manifest media type', () => {
    expect(nginxConfig).toMatch(/location = \/manifest\.webmanifest\s*\{\s*default_type application\/manifest\+json;\s*try_files \$uri =404;/)
  })

  it('does not runtime-cache API or health responses that can contain private data', () => {
    expect(viteConfig).not.toMatch(/runtimeCaching\s*:/)
    expect(viteConfig).not.toMatch(/urlPattern\s*:/)
  })

  it('validates generated manifest values and every emitted icon URL', () => {
    expect(builtManifest).toMatchObject({
      name: 'Pantry Helper',
      short_name: 'Pantry',
      start_url: '/',
      scope: '/',
      display: 'standalone',
      theme_color: '#2563eb',
      background_color: '#ffffff',
    })
    const sizes = new Set(builtManifest.icons.map((icon) => icon.sizes))
    expect(sizes.has('192x192')).toBe(true)
    expect(sizes.has('512x512')).toBe(true)
    for (const icon of builtManifest.icons) {
      const outputPath = resolve(distRoot, `.${icon.src}`)
      expect(existsSync(outputPath), `${icon.src} resolves in dist`).toBe(true)
      const bytes = readFileSync(outputPath)
      expect(bytes.subarray(0, 8)).toEqual(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))
      const declared = icon.sizes.split('x').map(Number)
      expect(bytes.readUInt32BE(16)).toBe(declared[0])
      expect(bytes.readUInt32BE(20)).toBe(declared[1])
    }
  })

  it('asserts emitted service-worker precache/fetch behavior without runtime API caching', () => {
    expect(builtWorker).toMatch(/precacheAndRoute/)
    expect(builtWorker).toMatch(/NavigationRoute/)
    expect(builtWorker).toMatch(/registerRoute/)
    expect(builtWorker).not.toMatch(/CacheFirst|NetworkFirst|StaleWhileRevalidate/)
    expect(builtWorker).not.toMatch(/\/v1\/|\/health/)
    expect(builtHtml).toMatch(/id="vite-plugin-pwa:register-sw"/)
    expect(existsSync(resolve(distRoot, 'sw.js'))).toBe(true)
  })

  it('documents the iOS Safari Add to Home Screen flow', () => {
    expect(readme).toMatch(/Safari.*Share.*Add to Home Screen/is)
    expect(readme).toMatch(/Pantry Helper on iPhone/)
  })

  it('links an iOS 180px touch icon and viewport-fit metadata', () => {
    expect(indexHtml).toMatch(/rel="apple-touch-icon"[^>]*sizes="180x180"/)
    expect(indexHtml).toMatch(/name="viewport"[^>]*viewport-fit=cover/)
    expect(indexHtml).toMatch(/name="theme-color"/)
    expect(indexHtml).toMatch(/name="apple-mobile-web-app-capable"[^>]*content="yes"/)
  })
})
