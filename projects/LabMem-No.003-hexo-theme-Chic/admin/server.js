'use strict'

/**
 * 本地博客管理后台
 * 只监听 127.0.0.1，不对外网暴露；直接操作 source/ 下的源文件。
 * 启动：node admin/server.js   或   npm run admin
 */

const express = require('express')
const fs = require('fs')
const path = require('path')
const crypto = require('crypto')
const yaml = require('js-yaml')
const markedModule = require('marked')
const marked = markedModule.marked || markedModule
const TurndownService = require('turndown')
const { gfm } = require('turndown-plugin-gfm')
const { execFile } = require('child_process')

const ROOT = path.resolve(__dirname, '..')
const articleCrypto = require(path.join(ROOT, 'lib', 'article-crypto'))
const SOURCE_DIR = path.join(ROOT, 'source')
const POSTS_DIR = path.join(SOURCE_DIR, '_posts')
const DRAFTS_DIR = path.join(SOURCE_DIR, '_drafts')
const IMAGES_DIR = path.join(SOURCE_DIR, 'images')
const TRASH_DIR = path.join(ROOT, '.trash')
const SITE_CONFIG = path.join(ROOT, '_config.yml')
const THEME_CONFIG = path.join(ROOT, 'themes', 'Chic', '_config.yml')
const HEXO_BIN = path.join(ROOT, 'node_modules', 'hexo-cli', 'bin', 'hexo')
const PORT = Number(process.env.ADMIN_PORT || 5001)

let lastBuild = null
let building = false

const app = express()
app.use(express.json({ limit: '30mb' }))
// 复用主题自带的兰亭字体，让后台和博客保持同一套字型
app.use('/assets/fonts', express.static(path.join(ROOT, 'themes', 'Chic', 'source', 'fonts')))
// 直接托管 source/images，图片管理页的缩略图和预览需要能访问原图
app.use('/images', express.static(IMAGES_DIR))
app.use(express.static(path.join(__dirname, 'public')))

/* ------------------------------ 工具函数 ------------------------------ */

function ensureDir(dir) {
  fs.mkdirSync(dir, { recursive: true })
}

function kindDir(kind) {
  return kind === 'draft' ? DRAFTS_DIR : POSTS_DIR
}

function normalizeKind(value) {
  return value === 'draft' ? 'draft' : 'post'
}

function sanitizeName(name, ext) {
  const base = path.basename(String(name || '')).trim()
  if (!base || base === '.' || base === '..' || /[\\/:*?"<>|]/.test(base)) {
    throw new Error('文件名不合法')
  }
  return ext && !base.toLowerCase().endsWith(ext) ? base + ext : base
}

function itemFile(name, kind) {
  return path.join(kindDir(kind), sanitizeName(name, '.md'))
}

function uniqueFile(dir, filename) {
  const ext = path.extname(filename)
  const stem = path.basename(filename, ext)
  let candidate = path.join(dir, filename)
  let i = 1
  while (fs.existsSync(candidate)) {
    candidate = path.join(dir, `${stem}-${i}${ext}`)
    i++
  }
  return candidate
}

function parseFrontMatter(raw) {
  const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/.exec(raw)
  if (!m) return { data: {}, body: raw }
  let data = {}
  try {
    // JSON_SCHEMA 让 2026-10-24 10:00:00 这样的日期保持字符串，避免时区偏移
    data = yaml.load(m[1], { schema: yaml.JSON_SCHEMA }) || {}
  } catch (e) {
    data = {}
  }
  return { data, body: m[2] }
}

function composeMarkdown(data, body) {
  const fm = yaml
    .dump(data, { lineWidth: -1, noRefs: true, quotingType: '"', forceQuotes: false })
    .trimEnd()
  const cleanBody = String(body || '').replace(/^\n+/, '')
  return `---\n${fm}\n---\n\n${cleanBody}`
}

/* ---------------------- 文章正文明文 ↔ 密文 ---------------------- */

/** 读取文章时：密文正文解密为明文；旧明文文章原样返回 */
function decryptStoredBody(rawBody, data) {
  const flagged = data && (data.encrypted === true || data.encrypted === 'true')
  const body = String(rawBody || '')
  if (!flagged && !articleCrypto.isEncryptedBody(body)) return body
  if (!articleCrypto.isEncryptedBody(body)) {
    throw new Error('front-matter 标记了 encrypted: true，但正文不是有效密文')
  }
  try {
    return articleCrypto.decryptBody(body)
  } catch (e) {
    throw new Error(e.message + '（请检查 .blog-key 或环境变量 BLOG_KEY）')
  }
}

/** 保存文章 / 草稿时：正文明文加密（front-matter 的 encrypted 由调用方设置） */
function encryptStoredBody(plainBody) {
  try {
    return articleCrypto.encryptBody(plainBody)
  } catch (e) {
    throw new Error(e.message + '（请检查 .blog-key 或环境变量 BLOG_KEY）')
  }
}

/* ---------------------- 富文本 ↔ Markdown ---------------------- */

const turndown = new TurndownService({
  headingStyle: 'atx',
  hr: '---',
  bulletListMarker: '-',
  codeBlockStyle: 'fenced',
  emDelimiter: '*',
  strongDelimiter: '**',
  linkStyle: 'inlined'
})
turndown.use(gfm)
// 插件默认输出单波浪线，GFM 需要双波浪线
turndown.addRule('strikethrough', {
  filter: ['del', 's', 'strike'],
  replacement: (content) => '~~' + content + '~~'
})
// 保留字号、颜色、下划线、着重号等 Markdown 表达不了的行内 HTML
turndown.keep(['span', 'u', 'mark'])

function markdownToHtml(body) {
  return marked.parse(String(body || ''), { gfm: true, breaks: false })
}

function htmlToMarkdown(html) {
  const md = turndown.turndown(String(html || ''))
  return md.replace(/ /g, ' ').replace(/\n{3,}/g, '\n\n').trim()
}

/* ---------------------- 内嵌 base64 图片落盘 ---------------------- */

const POSTS_IMG_DIR = path.join(IMAGES_DIR, 'posts')
const DATA_IMAGE_RE = /data:image\/([a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=]+)/g
const MIME_EXT = { png: 'png', jpeg: 'jpg', jpg: 'jpg', gif: 'gif', webp: 'webp', svg: 'svg', 'svg+xml': 'svg', bmp: 'bmp', avif: 'avif' }

/**
 * 把文本里的 data:image base64 转成 source/images/posts/ 下的独立文件，
 * 返回替换成 /images/posts/xxx 后的文本。防止编辑器粘贴图片再次写入 base64。
 */
function externalizeDataImages(text) {
  const input = String(text || '')
  if (!input.includes('data:image/')) return input
  return input.replace(DATA_IMAGE_RE, (full, subtype, b64) => {
    try {
      const buffer = Buffer.from(b64, 'base64')
      if (!buffer.length) return full
      const ext = MIME_EXT[subtype.toLowerCase()] || 'png'
      const hash = crypto.createHash('sha1').update(buffer).digest('hex').slice(0, 12)
      const filename = `img-${hash}.${ext}`
      ensureDir(POSTS_IMG_DIR)
      const target = path.join(POSTS_IMG_DIR, filename)
      if (!fs.existsSync(target)) fs.writeFileSync(target, buffer)
      return `/images/posts/${filename}`
    } catch (e) {
      return full
    }
  })
}

function nowStamp() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  return {
    display: `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`,
    file: `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
  }
}

/** 日期是否在未来（用于「定时上传」标记） */
function isScheduled(dateValue) {
  if (!dateValue) return false
  const t = new Date(String(dateValue).replace(' ', 'T')).getTime()
  return Number.isFinite(t) && t > Date.now()
}

function toArray(value) {
  if (value === undefined || value === null || value === '') return []
  return Array.isArray(value) ? value.map(String) : [String(value)]
}

function listItems(kind) {
  const dir = kindDir(kind)
  ensureDir(dir)
  return fs
    .readdirSync(dir)
    .filter((f) => f.toLowerCase().endsWith('.md') && !f.startsWith('.'))
    .map((f) => {
      const full = path.join(dir, f)
      const stat = fs.statSync(full)
      const raw = fs.readFileSync(full, 'utf8')
      const { data } = parseFrontMatter(raw)
      return {
        name: f,
        kind,
        title: data.title ? String(data.title) : f.replace(/\.md$/i, ''),
        date: data.date ? String(data.date) : '',
        categories: toArray(data.categories),
        tags: toArray(data.tags),
        scheduled: kind === 'post' && isScheduled(data.date),
        mtime: stat.mtimeMs,
        size: stat.size
      }
    })
    .sort((a, b) => String(b.date).localeCompare(String(a.date)) || b.mtime - a.mtime)
}

function moveToTrash(file) {
  ensureDir(TRASH_DIR)
  const target = path.join(TRASH_DIR, `${path.basename(file)}.${nowStamp().file}.bak`)
  fs.renameSync(file, target)
  return path.basename(target)
}

/* -------------------------------- 文章 / 草稿 -------------------------------- */

app.get('/api/posts', (req, res) => {
  try {
    const kind = normalizeKind(req.query.kind)
    res.json({ kind, posts: listItems(kind) })
  } catch (e) {
    res.status(500).json({ error: e.message })
  }
})

app.get('/api/posts/:name', (req, res) => {
  try {
    const kind = normalizeKind(req.query.kind)
    const file = itemFile(req.params.name, kind)
    if (!fs.existsSync(file)) return res.status(404).json({ error: '文件不存在' })
    const raw = fs.readFileSync(file, 'utf8')
    const { data, body: rawBody } = parseFrontMatter(raw)
    const body = decryptStoredBody(rawBody, data)
    const encrypted = !!(data.encrypted === true || data.encrypted === 'true' || articleCrypto.isEncryptedBody(rawBody))
    res.json({ name: path.basename(file), kind, raw, data, body, html: markdownToHtml(body), encrypted })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

app.post('/api/posts', (req, res) => {
  try {
    const kind = normalizeKind(req.body.kind)
    const dir = kindDir(kind)
    ensureDir(dir)

    const title = String(req.body.title || '').trim() || (kind === 'draft' ? '未命名草稿' : '未命名文章')
    let base = sanitizeName(req.body.filename || title.replace(/[\\/:*?"<>|]/g, '-'), '')
    if (!base.toLowerCase().endsWith('.md')) base += '.md'

    const file = uniqueFile(dir, base)
    const data = { title }
    // 草稿不写日期，发布时再定；文章写当前时间
    if (kind === 'post') {
      data.date = nowStamp().display
      data.categories = []
      data.tags = []
    }
    data.encrypted = true
    fs.writeFileSync(file, composeMarkdown(data, encryptStoredBody('')), 'utf8')
    res.json({ ok: true, kind, name: path.basename(file) })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

app.put('/api/posts/:name', (req, res) => {
  try {
    const kind = normalizeKind(req.query.kind)
    const file = itemFile(req.params.name, kind)
    if (!fs.existsSync(file)) return res.status(404).json({ error: '文件不存在' })
    const data = req.body.data || {}
    if (!data.title) data.title = path.basename(file, '.md')
    const body = req.body.html !== undefined
      ? htmlToMarkdown(externalizeDataImages(req.body.html))
      : externalizeDataImages(String(req.body.body || ''))
    data.encrypted = true
    fs.writeFileSync(file, composeMarkdown(data, encryptStoredBody(body)), 'utf8')
    res.json({
      ok: true,
      kind,
      name: path.basename(file),
      markdown: body,
      encrypted: true,
      scheduled: kind === 'post' && isScheduled(data.date)
    })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

app.delete('/api/posts/:name', (req, res) => {
  try {
    const kind = normalizeKind(req.query.kind)
    const file = itemFile(req.params.name, kind)
    if (!fs.existsSync(file)) return res.status(404).json({ error: '文件不存在' })
    const trashed = moveToTrash(file)
    res.json({ ok: true, kind, trashed })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/** 把草稿发布成文章：日期为空时填当前时间；日期在未来则保持定时 */
app.post('/api/publish', (req, res) => {
  try {
    const name = sanitizeName(req.body.name, '.md')
    const draftFile = path.join(DRAFTS_DIR, name)
    if (!fs.existsSync(draftFile)) return res.status(404).json({ error: '草稿不存在' })

    ensureDir(POSTS_DIR)
    const raw = fs.readFileSync(draftFile, 'utf8')
    const { data, body: rawBody } = parseFrontMatter(raw)
    const body = decryptStoredBody(rawBody, data)
    if (!data.date) data.date = nowStamp().display
    if (!Array.isArray(data.categories)) delete data.categories
    if (!Array.isArray(data.tags)) delete data.tags
    data.encrypted = true

    const target = uniqueFile(POSTS_DIR, name)
    fs.writeFileSync(target, composeMarkdown(data, encryptStoredBody(body)), 'utf8')
    moveToTrash(draftFile)

    res.json({
      ok: true,
      name: path.basename(target),
      scheduled: isScheduled(data.date),
      date: String(data.date)
    })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/** 导入本地 Markdown 文件（内容由前端读取后传入） */
app.post('/api/import', (req, res) => {
  try {
    const kind = normalizeKind(req.body.kind)
    const dir = kindDir(kind)
    ensureDir(dir)

    const name = sanitizeName(req.body.name || 'imported.md', '.md')
    const content = externalizeDataImages(String(req.body.content || ''))
    const parsed = parseFrontMatter(content)

    const data = Object.assign({}, parsed.data)
    if (!data.title) data.title = path.basename(name, '.md')
    if (!data.date && kind === 'post') data.date = nowStamp().display
    data.encrypted = true

    const target = uniqueFile(dir, name)
    const importPlainBody = articleCrypto.isEncryptedBody(parsed.body)
      ? articleCrypto.decryptBody(parsed.body)
      : parsed.body
    fs.writeFileSync(target, composeMarkdown(data, encryptStoredBody(importPlainBody)), 'utf8')
    res.json({ ok: true, kind, name: path.basename(target) })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/* -------------------------------- 独立页面 -------------------------------- */

const RESERVED_DIRS = new Set(['_posts', '_drafts', 'images'])

function pageDir(name) {
  const base = String(name || '').trim()
  if (!base || /[\\/:*?"<>|]/.test(base) || base.startsWith('_') || base.startsWith('.')) {
    throw new Error('页面名不合法')
  }
  const dir = path.join(SOURCE_DIR, base)
  if (!fs.existsSync(path.join(dir, 'index.md'))) throw new Error('页面不存在')
  return dir
}

app.get('/api/pages', (req, res) => {
  const pages = []
  if (fs.existsSync(SOURCE_DIR)) {
    fs.readdirSync(SOURCE_DIR, { withFileTypes: true }).forEach((entry) => {
      if (!entry.isDirectory() || RESERVED_DIRS.has(entry.name)) return
      const file = path.join(SOURCE_DIR, entry.name, 'index.md')
      if (!fs.existsSync(file)) return
      const { data } = parseFrontMatter(fs.readFileSync(file, 'utf8'))
      pages.push({
        name: entry.name,
        title: data.title ? String(data.title) : entry.name,
        layout: data.layout ? String(data.layout) : 'page'
      })
    })
  }
  res.json({ pages })
})

app.get('/api/pages/:name', (req, res) => {
  try {
    const dir = pageDir(req.params.name)
    const file = path.join(dir, 'index.md')
    const raw = fs.readFileSync(file, 'utf8')
    const { data, body } = parseFrontMatter(raw)
    res.json({ name: req.params.name, raw, data, body, html: markdownToHtml(body) })
  } catch (e) {
    res.status(404).json({ error: e.message })
  }
})

app.put('/api/pages/:name', (req, res) => {
  try {
    const dir = pageDir(req.params.name)
    const data = req.body.data || {}
    if (!data.title) data.title = req.params.name
    const body = req.body.html !== undefined
      ? htmlToMarkdown(externalizeDataImages(req.body.html))
      : externalizeDataImages(String(req.body.body || ''))
    fs.writeFileSync(path.join(dir, 'index.md'), composeMarkdown(data, body), 'utf8')
    res.json({ ok: true, name: req.params.name })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/* -------------------------------- 图片 -------------------------------- */

const IMAGE_EXT = /\.(png|jpe?g|gif|webp|svg|bmp|ico|avif)$/i
const EXT_MIME = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  webp: 'image/webp',
  svg: 'image/svg+xml',
  bmp: 'image/bmp',
  ico: 'image/x-icon',
  avif: 'image/avif'
}

function toPosix(p) {
  return String(p).split(path.sep).join('/')
}

function imageUrl(rel) {
  return '/images/' + rel.split('/').map(encodeURIComponent).join('/')
}

/** 校验并解析 source/images 下的相对路径，拒绝目录穿越 */
function resolveImagePath(relPath) {
  const raw = String(relPath || '').replace(/\\/g, '/').replace(/^\/+/, '')
  if (!raw || raw.split('/').some((seg) => !seg || seg === '.' || seg === '..')) {
    throw new Error('图片路径不合法')
  }
  const root = path.resolve(IMAGES_DIR)
  const full = path.resolve(IMAGES_DIR, raw)
  if (!full.startsWith(root + path.sep)) throw new Error('图片路径不合法')
  if (!IMAGE_EXT.test(full)) throw new Error('只支持图片格式')
  return { rel: toPosix(path.relative(IMAGES_DIR, full)), full }
}

/** 读取 source 下全部 Markdown 文档（文章、草稿、独立页面），加密正文会先解密为明文 */
function listMarkdownDocs() {
  const docs = []
  const walk = (dir) => {
    if (!fs.existsSync(dir)) return
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (entry.name === 'images' || entry.name.startsWith('.')) continue
      const full = path.join(dir, entry.name)
      if (entry.isDirectory()) {
        walk(full)
      } else if (entry.isFile() && /\.md$/i.test(entry.name)) {
        const raw = fs.readFileSync(full, 'utf8')
        const { data, body: rawBody } = parseFrontMatter(raw)
        const fmMatch = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(raw)
        const file = toPosix(path.relative(SOURCE_DIR, full))
        const kind = file.startsWith('_posts/') ? 'post' : file.startsWith('_drafts/') ? 'draft' : 'page'
        const body = decryptStoredBody(rawBody, data)
        const encrypted = !!(data.encrypted === true || data.encrypted === 'true' || articleCrypto.isEncryptedBody(rawBody))
        docs.push({
          file,
          kind,
          title: data.title ? String(data.title) : path.basename(file, '.md'),
          raw,
          fm: fmMatch ? fmMatch[1] : '',
          body,
          encrypted
        })
      }
    }
  }
  walk(SOURCE_DIR)
  return docs
}

const IMAGE_REF_RE = /\/images\/([^\s"'<>()[\]{}]+)/g

function decodeImageRef(tail) {
  const clean = tail.replace(/[?#].*$/, '').replace(/[.,;:!]+$/, '')
  try {
    return decodeURIComponent(clean)
  } catch (e) {
    return clean
  }
}

function replaceImageRefsInText(text, oldRel, newRel) {
  let touched = 0
  const next = String(text || '').replace(IMAGE_REF_RE, (token, tail) => {
    if (decodeImageRef(tail) !== oldRel) return token
    touched++
    const clean = tail.replace(/[?#].*$/, '').replace(/[.,;:!]+$/, '')
    const suffix = tail.slice(clean.length)
    const encoded = /%[0-9a-f]{2}/i.test(clean)
    const target = encoded ? newRel.split('/').map(encodeURIComponent).join('/') : newRel
    return '/images/' + target + suffix
  })
  return { text: next, touched }
}

/** 建立「图片相对路径 → 引用它的文档列表」映射（基于解密后的正文） */
function collectImageRefs() {
  const refs = new Map()
  for (const doc of listMarkdownDocs()) {
    const seen = new Set()
    const re = /\/images\/([^\s"'<>()[\]{}]+)/g
    let m
    while ((m = re.exec(doc.body))) {
      const rel = decodeImageRef(m[1])
      if (seen.has(rel)) continue
      seen.add(rel)
      if (!refs.has(rel)) refs.set(rel, [])
      refs.get(rel).push({ file: doc.file, title: doc.title, kind: doc.kind })
    }
  }
  return refs
}

/** 重命名图片后同步更新文章/草稿/页面里的引用路径；加密文档更新后重新加密 */
function replaceImageReferences(oldRel, newRel) {
  const changed = []
  for (const doc of listMarkdownDocs()) {
    const res = replaceImageRefsInText(doc.body, oldRel, newRel)
    if (!res.touched) continue
    let next
    if (doc.encrypted) {
      const plainBody = res.text.replace(/^\n+/, '')
      next = `---\n${doc.fm}\n---\n\n${encryptStoredBody(plainBody)}`
    } else {
      next = doc.raw
      const rawRes = replaceImageRefsInText(next, oldRel, newRel)
      if (rawRes.touched) next = rawRes.text
    }
    fs.writeFileSync(path.join(SOURCE_DIR, doc.file), next, 'utf8')
    changed.push(doc.file)
  }
  return changed
}

/** 递归列出 source/images 下的全部图片（含 posts 子目录），并附带引用信息 */
app.get('/api/images', (req, res) => {
  try {
    ensureDir(IMAGES_DIR)
    const refs = collectImageRefs()
    const images = []
    const walk = (dir, prefix) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        if (entry.name.startsWith('.')) continue
        const full = path.join(dir, entry.name)
        if (entry.isDirectory()) {
          walk(full, prefix ? prefix + '/' + entry.name : entry.name)
        } else if (entry.isFile() && IMAGE_EXT.test(entry.name)) {
          const stat = fs.statSync(full)
          const rel = prefix ? prefix + '/' + entry.name : entry.name
          const imageRefs = refs.get(rel) || []
          images.push({
            path: rel,
            name: entry.name,
            folder: prefix,
            url: imageUrl(rel),
            size: stat.size,
            mtime: stat.mtimeMs,
            refs: imageRefs,
            refCount: imageRefs.length
          })
        }
      }
    }
    walk(IMAGES_DIR, '')
    images.sort((a, b) => b.mtime - a.mtime || a.path.localeCompare(b.path))
    res.json({
      images,
      total: images.length,
      used: images.filter((i) => i.refCount > 0).length,
      unreferenced: images.filter((i) => i.refCount === 0).length
    })
  } catch (e) {
    res.status(500).json({ error: e.message })
  }
})

app.post('/api/upload', (req, res) => {
  try {
    ensureDir(IMAGES_DIR)
    const { name, data } = req.body
    if (!data) throw new Error('缺少文件内容')
    const base = sanitizeName(name || `image-${nowStamp().file}.png`, '')
    if (!IMAGE_EXT.test(base)) throw new Error('只支持图片格式')
    const target = uniqueFile(IMAGES_DIR, base)
    const buffer = Buffer.from(String(data).replace(/^data:[^;]+;base64,/, ''), 'base64')
    fs.writeFileSync(target, buffer)
    const filename = path.basename(target)
    res.json({ ok: true, name: filename, url: `/images/${encodeURIComponent(filename)}` })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/** 重命名图片；updateReferences !== false 时同步改写文章中的引用 */
app.post('/api/images/rename', (req, res) => {
  try {
    const { rel, full } = resolveImagePath(req.body.path)
    if (!fs.existsSync(full)) return res.status(404).json({ error: '图片不存在' })
    const newName = sanitizeName(req.body.newName)
    if (!newName || newName.startsWith('.') || !IMAGE_EXT.test(newName)) {
      throw new Error('新文件名不合法，且必须是图片格式')
    }
    const dirRel = rel.includes('/') ? rel.slice(0, rel.lastIndexOf('/')) : ''
    const newRel = dirRel ? `${dirRel}/${newName}` : newName
    if (newRel === rel) {
      return res.json({ ok: true, path: rel, name: newName, url: imageUrl(rel), updatedFiles: [] })
    }
    const target = path.join(IMAGES_DIR, newRel)
    if (fs.existsSync(target)) return res.status(409).json({ error: '同名图片已存在' })
    fs.renameSync(full, target)
    const updatedFiles = req.body.updateReferences === false ? [] : replaceImageReferences(rel, newRel)
    res.json({ ok: true, path: newRel, name: newName, url: imageUrl(newRel), updatedFiles })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/** 覆盖写入图片内容（旋转、翻转、缩放或替换文件后保存） */
app.put('/api/images/content', (req, res) => {
  try {
    const { rel, full } = resolveImagePath(req.body.path)
    if (!fs.existsSync(full)) return res.status(404).json({ error: '图片不存在' })
    const data = String(req.body.data || '')
    const m = /^data:([^;,]+);base64,([\s\S]+)$/.exec(data)
    if (!m) throw new Error('缺少图片数据')
    const ext = path.extname(rel).slice(1).toLowerCase()
    const expected = EXT_MIME[ext.replace('jpeg', 'jpg')] || EXT_MIME[ext]
    if (expected && m[1].toLowerCase() !== expected) {
      throw new Error(`替换文件格式需与原图一致（需要 ${expected}）`)
    }
    const buffer = Buffer.from(m[2], 'base64')
    if (!buffer.length) throw new Error('图片数据为空')
    fs.writeFileSync(full, buffer)
    res.json({ ok: true, path: rel, url: imageUrl(rel) })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/** 删除图片：默认拒绝删除仍被引用的图片，force 为真时才强制删除 */
app.post('/api/images/delete', (req, res) => {
  try {
    const { rel, full } = resolveImagePath(req.body.path)
    if (!fs.existsSync(full)) return res.status(404).json({ error: '图片不存在' })
    const refs = collectImageRefs().get(rel) || []
    if (refs.length && !req.body.force) {
      return res.status(409).json({ error: '图片仍被文章引用', refs })
    }
    const trashed = moveToTrash(full)
    res.json({ ok: true, trashed, refs })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

app.delete('/api/images/:name', (req, res) => {
  try {
    const file = path.join(IMAGES_DIR, sanitizeName(req.params.name))
    if (!fs.existsSync(file)) return res.status(404).json({ error: '图片不存在' })
    moveToTrash(file)
    res.json({ ok: true })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/* -------------------------------- 配置 -------------------------------- */

app.get('/api/settings', (req, res) => {
  res.json({
    site: fs.existsSync(SITE_CONFIG) ? fs.readFileSync(SITE_CONFIG, 'utf8') : '',
    theme: fs.existsSync(THEME_CONFIG) ? fs.readFileSync(THEME_CONFIG, 'utf8') : ''
  })
})

app.put('/api/settings', (req, res) => {
  try {
    const target = req.body.target === 'theme' ? 'theme' : 'site'
    const content = String(req.body.content || '')
    const parsed = yaml.load(content)
    if (!parsed || typeof parsed !== 'object') throw new Error('配置内容不是合法的 YAML 对象')
    fs.writeFileSync(target === 'theme' ? THEME_CONFIG : SITE_CONFIG, content, 'utf8')
    res.json({ ok: true })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/* -------------------------------- 预览 / 构建 -------------------------------- */

app.post('/api/preview', (req, res) => {
  res.json({ html: markdownToHtml(req.body.body) })
})

/** Markdown → 富文本 HTML */
app.post('/api/render', (req, res) => {
  try {
    res.json({ html: markdownToHtml(req.body.markdown) })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

/** 富文本 HTML → Markdown */
app.post('/api/markdown', (req, res) => {
  try {
    res.json({ markdown: htmlToMarkdown(req.body.html) })
  } catch (e) {
    res.status(400).json({ error: e.message })
  }
})

app.post('/api/build', (req, res) => {
  if (building) return res.status(409).json({ error: '正在构建中，请稍候' })
  building = true
  const started = Date.now()
  execFile(
    process.execPath,
    [HEXO_BIN, 'generate'],
    { cwd: ROOT, timeout: 180000, maxBuffer: 20 * 1024 * 1024 },
    (error, stdout, stderr) => {
      building = false
      const ms = Date.now() - started
      lastBuild = { at: new Date().toISOString(), ok: !error, ms }
      if (error) {
        return res.status(500).json({ ok: false, ms, output: String(stdout || '') + String(stderr || '') + '\n' + error.message })
      }
      res.json({ ok: true, ms, output: String(stdout || '') + String(stderr || '') })
    }
  )
})

app.get('/api/status', (req, res) => {
  let hexoVersion = 'unknown'
  try {
    hexoVersion = require(path.join(ROOT, 'node_modules', 'hexo', 'package.json')).version
  } catch (e) {
    /* ignore */
  }
  const count = (dir) =>
    fs.existsSync(dir) ? fs.readdirSync(dir).filter((f) => f.endsWith('.md')).length : 0
  res.json({
    root: ROOT,
    hexo: hexoVersion,
    posts: count(POSTS_DIR),
    drafts: count(DRAFTS_DIR),
    pages: fs.existsSync(SOURCE_DIR)
      ? fs.readdirSync(SOURCE_DIR).filter((d) => {
          try { return !!pageDir(d) } catch (e) { return false }
        }).length
      : 0,
    lastBuild,
    building
  })
})

app.use((err, req, res, next) => {
  res.status(500).json({ error: err.message })
})

app.listen(PORT, '127.0.0.1', () => {
  console.log('')
  console.log('  博客后台已启动: http://localhost:' + PORT)
  console.log('  工作目录: ' + ROOT)
  console.log('  按 Ctrl+C 停止')
  console.log('')
})
