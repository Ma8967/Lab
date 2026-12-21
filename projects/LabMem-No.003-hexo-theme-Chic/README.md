<div align="center">

# My Blog

基于 Hexo + Chic 主题的个人博客模板，包含本地管理后台、在线管理后台、图片管理与文章正文加密功能。

模板站点地址占位：`https://yourname.github.io/`

</div>

## 功能概览

- **静态博客**：Hexo 8 + Chic 主题，支持归档、分类、标签、独立页面、文章目录、MathJax、代码高亮、图片懒加载
- **本地管理后台**（`admin/`）：Express 服务，端口 5001，支持文章/草稿、富文本编辑、独立页面、图片管理与未引用清理、配置修改、一键构建
- **在线管理后台**（`admin-online/`）：纯静态页面，通过 GitHub API 直接读写仓库，支持同样的文章/草稿/页面/图片管理与正文加解密
- **文章正文加密**：AES-256-GCM，只加密正文，front-matter 保持明文；本地后台保存时自动加密，Hexo 构建时自动解密
- **自动部署**：GitHub Actions 在推送、定时任务或手动触发时构建并发布 GitHub Pages

## 目录结构

```text
.
├─ .github/workflows/deploy.yml   自动构建部署 GitHub Pages
├─ admin/                         本地管理后台（Node + Express，端口 5001）
├─ admin-online/                  在线管理后台（GitHub API，纯静态）
├─ lib/article-crypto.js          文章正文加解密模块
├─ scripts/                       Hexo 构建脚本（.nojekyll、空首页兜底、正文解密）
├─ tools/generate-key.js          独立 AES-256 密钥生成器（仅用 Node 内置模块）
├─ tools/encrypt-articles.js      文章批量加解密 / 状态查看 / 密钥管理脚本
├─ scaffolds/                     Hexo 新建内容模板
├─ source/                        站点内容源（文章、草稿、页面、图片）
├─ themes/Chic/                   Chic 主题
├─ _config.yml                    站点配置
├─ package.json / package-lock.json
├─ DOCS.md                        完整使用文档
├─ AGENT_SETUP.md                 交给 AI 自动配置的任务指南（含隐私与解耦规范）
├─ LICENSE.md                     许可协议（主题 CC BY-NC-SA 4.0 + 原创部分 MIT）
└─ *.bat                          Windows 快捷启动脚本
```

## 快速开始

```powershell
# 安装依赖（需要 Node.js 20.19+）
npm ci

# 启动本地预览（http://localhost:4000）
npx hexo server

# 启动本地管理后台（http://localhost:5001）
npm run admin

# 生成静态网站到 public/
npx hexo generate
```

## 使用前请修改

1. `_config.yml`：`title`、`author`、`url`、`root` 等站点信息
2. `themes/Chic/_config.yml`：`navname`、`nickname`、`description`、`avatar`、社交链接占位
3. `source/about/index.md`：关于页面示例内容
4. 在线后台与本地后台的 GitHub 用户名、仓库名、Token 等均不包含在本资源中，请自行填写

## 文章正文加密说明

- 示例文章为明文；后台保存文章 / 草稿时会自动加密正文
- **密钥生成方式**：`tools/generate-key.js` 使用 Node.js 内置 `crypto.randomBytes(32)` 生成 32 字节密码学随机数，转为 Base64（44 字符）写入项目根目录 `.blog-key`
- 生成器与文章内容、配置、主题、加解密模块完全解耦（只依赖 Node 内置模块）：
  ```powershell
  node tools/generate-key.js
  # 或
  npm run keygen
  ```
- 本地密钥文件 `.blog-key` 已加入 `.gitignore`，不会提交；支持用环境变量 `BLOG_KEY` 覆盖
- GitHub Actions 构建时需配置同名 Secret `BLOG_KEY`，值为 `.blog-key` 的内容
- 图片不加密，仍是 `source/images/` 下的公开静态资源
- 密钥丢失后已加密文章无法恢复，请务必离线备份；不要随便重新生成密钥

更多说明见 [DOCS.md](DOCS.md)。

## 交给 AI 自动配置

本资源附带了 `AGENT_SETUP.md`，可直接交给 AI 编码助手执行自动配置（替换占位信息、自动生成密钥、配置 GitHub Actions Secret、验证本地/在线后台与构建）。文档中也明确了隐私资源与信息的处理规则和模块解耦原则。

## 许可协议

本项目采用**分范围许可**，完整协议见 [LICENSE.md](LICENSE.md)：

- **原主题 `themes/Chic/` 及二次修改/演绎部分**：基于 [Siricee/hexo-theme-Chic](https://github.com/Siricee/hexo-theme-Chic)，采用 **CC BY-NC-SA 4.0**（署名-非商业性使用-相同方式共享 4.0 国际）；原主题的修改部分继续按相同许可分发。
- **风穴翔的原创部分**（`admin/`、`admin-online/` 非 vendor 代码、`lib/`、`tools/`、`scripts/`、文档与原创配置/示例等）：采用 **MIT License**，版权人：**风穴翔**（<https://github.com/Ma8967>）。
- **第三方组件**（marked、turndown、Hexo、字体、iconfont 等）：遵循各自上游许可。

> 注意：虽然原创部分是 MIT，但由于仓库包含 CC BY-NC-SA 4.0 的 Chic 主题，若将包含主题的整体项目用于商业用途或分发，仍须遵守原主题的非商业性使用、署名和相同方式共享要求。若只单独使用风穴翔的原创代码（不含主题及其演绎内容），可按 MIT 使用。

## 脱敏与隐私解耦说明

本目录为脱敏后的公开资源版本：

- 除 `LICENSE.md` 与许可声明中按作者要求保留的署名（风穴翔 / <https://github.com/Ma8967>）外，已移除原站点的个人文章、草稿、图片、头像和个人链接
- 已移除 `.git` 历史、`node_modules/`、`public/`、`db.json`、`.trash/`、`.blog-key` 及所有备份文件
- 站点标题、作者、URL、社交链接等已替换为占位内容
- 不含任何 Token、密钥、邮箱等敏感凭据
- **信息分层**：公开代码/主题/文档与个人配置、私人内容、秘密凭据分离；密钥只来自 `.blog-key` 或 `BLOG_KEY`，不写入代码与内容
- **模块解耦**：密钥生成器（`tools/generate-key.js`）独立于加解密模块与文章内容；站点配置、主题、后台、部署 Secret 各自独立
- 再次发布本模板时，请保持上述脱敏与解耦规则，不要把新写入的个人文章、图片、密钥或 Token 带入公开资源；同时保留 `LICENSE.md`、`themes/Chic/LICENSE.md` 中的署名与许可声明

使用前请按自己的信息替换占位内容。
