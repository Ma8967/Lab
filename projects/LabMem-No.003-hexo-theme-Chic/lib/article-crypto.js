'use strict'

/**
 * 文章正文加解密（AES-256-GCM）
 *
 * 密文格式：ENC1:<base64( 12 字节 IV | 16 字节 AuthTag | 密文 )>
 * 密钥：32 字节随机密钥，Base64 编码
 *   - 优先读取环境变量 BLOG_KEY（GitHub Actions / 本地临时覆盖）
 *   - 否则读取项目根目录的 .blog-key（已在 .gitignore 中忽略）
 */

const fs = require('fs')
const path = require('path')
const crypto = require('crypto')

const ROOT = path.resolve(__dirname, '..')
const KEY_FILE = path.join(ROOT, '.blog-key')
const MARKER = 'ENC1:'
const IV_LEN = 12
const TAG_LEN = 16

function normalizeKeyText(value) {
  let text = String(value || '').trim()
  if (/^BLOG_KEY\s*=/i.test(text)) text = text.replace(/^BLOG_KEY\s*=/i, '').trim()
  return text
}

function decodeKey(value) {
  const text = normalizeKeyText(value)
  if (!text) throw new Error('未配置文章加密密钥')
  const compact = text.replace(/\s+/g, '')
  const buffer = Buffer.from(compact, 'base64')
  if (buffer.length !== 32 || buffer.toString('base64') !== compact) {
    throw new Error('文章加密密钥格式不正确（需要 32 字节 Base64）')
  }
  return buffer
}

function loadKey(optional) {
  const env = process.env.BLOG_KEY
  if (env && env.trim()) return decodeKey(env)
  if (fs.existsSync(KEY_FILE)) {
    return decodeKey(fs.readFileSync(KEY_FILE, 'utf8'))
  }
  if (optional) return null
  throw new Error('未找到文章加密密钥：请设置环境变量 BLOG_KEY 或在项目根目录创建 .blog-key')
}

function generateKey() {
  return crypto.randomBytes(32).toString('base64')
}

function isEncryptedBody(body) {
  return typeof body === 'string' && body.trim().startsWith(MARKER)
}

function encryptBody(text, key) {
  const keyBuf = Buffer.isBuffer(key) ? key : key ? decodeKey(key) : loadKey()
  const iv = crypto.randomBytes(IV_LEN)
  const cipher = crypto.createCipheriv('aes-256-gcm', keyBuf, iv, { authTagLength: TAG_LEN })
  const ciphertext = Buffer.concat([
    cipher.update(String(text == null ? '' : text), 'utf8'),
    cipher.final()
  ])
  const tag = cipher.getAuthTag()
  return MARKER + Buffer.concat([iv, tag, ciphertext]).toString('base64')
}

function decryptBody(body, key) {
  const raw = String(body || '').trim()
  if (!raw.startsWith(MARKER)) throw new Error('不是有效的加密正文')
  const payload = raw.slice(MARKER.length).replace(/\s+/g, '')
  const data = Buffer.from(payload, 'base64')
  if (data.length < IV_LEN + TAG_LEN) throw new Error('密文格式不正确')
  const keyBuf = Buffer.isBuffer(key) ? key : key ? decodeKey(key) : loadKey()
  const iv = data.subarray(0, IV_LEN)
  const tag = data.subarray(IV_LEN, IV_LEN + TAG_LEN)
  const ciphertext = data.subarray(IV_LEN + TAG_LEN)
  try {
    const decipher = crypto.createDecipheriv('aes-256-gcm', keyBuf, iv, { authTagLength: TAG_LEN })
    decipher.setAuthTag(tag)
    return Buffer.concat([decipher.update(ciphertext), decipher.final()]).toString('utf8')
  } catch (e) {
    throw new Error('正文解密失败：密钥不匹配或密文已损坏')
  }
}

function splitMarkdownRaw(raw) {
  const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/.exec(String(raw || ''))
  if (!m) throw new Error('文件缺少 front-matter，无法处理')
  return { fm: m[1], body: m[2] }
}

/** 把明文 Markdown 文件内容加密（保留 front-matter 并写入 encrypted: true）；已加密则原样返回 */
function encryptMarkdownFileContent(raw, key) {
  const { fm, body } = splitMarkdownRaw(raw)
  if (isEncryptedBody(body)) return raw
  let newFm = fm
  if (/^encrypted\s*:/m.test(newFm)) {
    newFm = newFm.replace(/^encrypted\s*:.*$/m, 'encrypted: true')
  } else {
    newFm = newFm.replace(/\s+$/, '') + '\nencrypted: true'
  }
  const encrypted = encryptBody(body, key)
  return `---\n${newFm}\n---\n\n${encrypted}`
}

/** 把加密 Markdown 文件内容还原为明文（用于恢复 / 调试），并去掉 encrypted 标记 */
function decryptMarkdownFileContent(raw, key) {
  const { fm, body } = splitMarkdownRaw(raw)
  if (!isEncryptedBody(body)) return raw
  const plain = decryptBody(body, key)
  const newFm = fm.replace(/\r?\n?^encrypted\s*:.*$/m, '').replace(/^\s*\n/, '')
  return `---\n${newFm}\n---\n\n${plain}`
}

module.exports = {
  ROOT,
  KEY_FILE,
  MARKER,
  normalizeKeyText,
  decodeKey,
  loadKey,
  generateKey,
  isEncryptedBody,
  encryptBody,
  decryptBody,
  splitMarkdownRaw,
  encryptMarkdownFileContent,
  decryptMarkdownFileContent
}
