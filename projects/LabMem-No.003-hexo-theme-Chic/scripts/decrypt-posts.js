'use strict'

/**
 * 在 Hexo 渲染前解密文章 / 草稿正文（front-matter 中 encrypted: true 且正文为 ENC1: 密文）
 * 密钥来自环境变量 BLOG_KEY 或项目根目录 .blog-key
 * 未加密的旧文章会原样放行
 */
const { isEncryptedBody, decryptBody } = require('../lib/article-crypto')

hexo.extend.filter.register('before_post_render', function (data) {
  if (!data) return data
  const flagged = data.encrypted === true || data.encrypted === 'true'
  const body = String(data.content || '')
  if (!flagged && !isEncryptedBody(body)) return data
  const source = data.source || data.full_source || data.slug || '(unknown)'
  try {
    if (!isEncryptedBody(body)) {
      throw new Error('front-matter 标记了 encrypted: true，但正文不是有效密文')
    }
    data.content = decryptBody(body)
  } catch (e) {
    hexo.log.error('[decrypt-posts] %s: %s', source, e.message)
    throw e
  }
  return data
})
