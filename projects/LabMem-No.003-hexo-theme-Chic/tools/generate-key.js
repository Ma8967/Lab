#!/usr/bin/env node
'use strict'

/**
 * 独立 AES-256 密钥生成器
 *
 * 只使用 Node.js 内置模块（crypto / fs / path），不读取文章、配置、主题、后台数据或加解密模块。
 * 生成结果为一个 32 字节随机密钥的 Base64 字符串（44 字符），可被以下组件通过
 * 项目根目录 `.blog-key` 或环境变量 `BLOG_KEY` 读取：
 *   - lib/article-crypto.js
 *   - admin/server.js（本地管理后台）
 *   - scripts/decrypt-posts.js（Hexo 构建解密）
 *   - admin-online/index.html（在线管理后台，手动粘贴同一密钥）
 *
 * 用法：
 *   node tools/generate-key.js                 生成项目根目录 .blog-key（已存在时拒绝覆盖）
 *   node tools/generate-key.js --force         先备份旧密钥到 .blog-key.<时间戳>.bak 再生成
 *   node tools/generate-key.js --out <path>    写入指定文件（例如离线备份路径）
 *   node tools/generate-key.js --print         写完后在终端显示密钥（谨慎使用）
 *   node tools/generate-key.js --help
 */

const fs = require('fs')
const path = require('path')
const crypto = require('crypto')

function usage() {
  console.log([
    '用法：node tools/generate-key.js [选项]',
    '',
    '选项：',
    '  --out <path>   写入指定文件（默认：项目根目录 .blog-key）',
    '  --force        密钥文件已存在时，先备份旧密钥再生成新密钥',
    '  --print        生成后在终端输出密钥内容（注意不要保存到日志）',
    '  --help, -h     显示本帮助',
    '',
    '说明：',
    '  - 密钥由 Node.js 密码学安全随机数生成器产生：32 字节随机数 → Base64（44 字符）',
    '  - 用于 AES-256-GCM 文章正文加密，与站点内容、主题、后台代码完全解耦',
    '  - 请离线备份密钥文件；丢失后已加密文章无法恢复',
    '  - 不要把密钥文件或密钥内容提交到 Git、截图或日志中'
  ].join('\n'))
}

function parseArgs(argv) {
  const defaultOut = path.join(__dirname, '..', '.blog-key')
  const opts = { out: defaultOut, force: false, print: false }
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i]
    if (arg === '--force') {
      opts.force = true
    } else if (arg === '--print') {
      opts.print = true
    } else if (arg === '--out') {
      if (!argv[i + 1]) throw new Error('--out 需要一个文件路径')
      opts.out = path.resolve(process.cwd(), argv[++i])
    } else if (arg === '--help' || arg === '-h') {
      usage()
      process.exit(0)
    } else {
      throw new Error('未知参数：' + arg + '（使用 --help 查看用法）')
    }
  }
  return opts
}

function stamp() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
}

function main() {
  const opts = parseArgs(process.argv.slice(2))

  if (fs.existsSync(opts.out)) {
    if (!opts.force) {
      console.error('密钥文件已存在：' + opts.out)
      console.error('为避免旧文章无法解密，默认不覆盖。确需重新生成请追加 --force（会先备份旧密钥）。')
      process.exitCode = 1
      return
    }
    const backup = opts.out + '.' + stamp() + '.bak'
    fs.renameSync(opts.out, backup)
    console.log('已备份旧密钥：' + backup)
    console.warn('警告：重新生成密钥后，旧密钥加密的文章将无法解密；请确认旧密钥已妥善保存。')
  }

  const key = crypto.randomBytes(32).toString('base64')
  if (Buffer.from(key, 'base64').length !== 32) {
    throw new Error('生成失败：密钥长度校验异常')
  }

  fs.mkdirSync(path.dirname(opts.out), { recursive: true })
  fs.writeFileSync(opts.out, key + '\n', { encoding: 'utf8', mode: 0o600 })
  try { fs.chmodSync(opts.out, 0o600) } catch (e) { /* Windows 下可能不支持，可忽略 */ }

  console.log('已生成 AES-256 密钥：' + opts.out)
  console.log('格式：32 字节随机数（Base64，44 字符）')
  if (opts.print) {
    console.log('')
    console.log('BLOG_KEY=' + key)
  }
  console.log('')
  console.log('后续步骤：')
  console.log('1. 离线备份该文件（密钥丢失后，已加密文章无法恢复）')
  console.log('2. GitHub Actions：把文件内容配置为 Secret：BLOG_KEY')
  console.log('   Settings → Secrets and variables → Actions → New repository secret')
  console.log('3. 本地后台与 Hexo 构建会自动读取项目根目录 .blog-key 或环境变量 BLOG_KEY')
  console.log('4. 在线后台：在顶部「文章密钥」粘贴同一份 Base64 内容')
  console.log('5. 不要提交、上传、截图或发送该文件；.gitignore 已忽略 .blog-key')
}

try {
  main()
} catch (e) {
  console.error('错误：' + e.message)
  process.exitCode = 1
}
