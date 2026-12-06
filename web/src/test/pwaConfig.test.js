import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const webRoot = process.cwd()
const nginxConfig = readFileSync(resolve(webRoot, 'pantry.conf'), 'utf8')
const viteConfig = readFileSync(resolve(webRoot, 'vite.config.js'), 'utf8')
const indexHtml = readFileSync(resolve(webRoot, 'index.html'), 'utf8')
const readme = readFileSync(resolve(webRoot, '..', 'README.md'), 'utf8')

describe('Pantry Helper PWA shell', () => {
  it('serves the webmanifest with the installable manifest media type', () => {
    expect(nginxConfig).toMatch(/location = \/manifest\.webmanifest\s*\{\s*default_type application\/manifest\+json;\s*try_files \$uri =404;/)
  })

  it('does not runtime-cache API or health responses that can contain private data', () => {
    expect(viteConfig).not.toMatch(/runtimeCaching\s*:/)
    expect(viteConfig).not.toMatch(/urlPattern\s*:/)
  })

  it('documents the iOS Safari Add to Home Screen flow', () => {
    expect(readme).toMatch(/Safari.*Share.*Add to Home Screen/is)
    expect(readme).toMatch(/Pantry Helper on iPhone/)
  })

  it('links an iOS 180px touch icon and viewport-fit metadata', () => {
    expect(indexHtml).toMatch(/rel="apple-touch-icon"[^>]*sizes="180x180"/)
    expect(indexHtml).toMatch(/name="viewport"[^>]*viewport-fit=cover/)
    expect(indexHtml).toMatch(/name="theme-color"/)
  })
})
