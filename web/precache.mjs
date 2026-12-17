import { createHash } from 'node:crypto'
import { readFileSync, readdirSync, writeFileSync } from 'node:fs'

// Cache only the static build. Never include API responses.
const paths = readdirSync('dist', { recursive: true, withFileTypes: true })
  .filter(file => file.isFile() && file.name !== 'sw.js')
  .map(file => file.parentPath.slice(4) + '/' + file.name)
const hash = createHash('sha256')
for (const path of paths) hash.update(path).update(readFileSync('dist' + path))
const worker = readFileSync('worker.js', 'utf8')
const version = hash.update(worker).digest('hex').slice(0, 16)
writeFileSync('dist/sw.js',
  'const files = ' + JSON.stringify(paths) + '\nconst cacheName = "clinic-flow-' + version + '"\n' + worker)
