# 博客完整使用文档

> Hexo 8.1.2 + Chic 主题 + 两套管理后台，部署目标：GitHub Pages（`用户名.github.io`）。
> 本文档覆盖：文件构成、依赖清单、日常写作、两套后台、部署上线、配置修改、故障排查。

---

## 目录

1. [项目概览](#1-项目概览)
2. [环境要求](#2-环境要求)
3. [文件构成](#3-文件构成)
4. [依赖清单](#4-依赖清单)
5. [快速开始](#5-快速开始)
6. [写文章](#6-写文章)
7. [本地管理后台](#7-本地管理后台)
8. [在线管理后台](#8-在线管理后台)
9. [部署到 GitHub Pages](#9-部署到-github-pages)
10. [配置说明](#10-配置说明)
11. [备份与迁移](#11-备份与迁移)
12. [常见问题](#12-常见问题)
13. [命令速查](#13-命令速查)
14. [AI 自动配置与隐私解耦](#14-ai-自动配置与隐私解耦)
15. [许可协议与署名](#15-许可协议与署名)

---

## 1. 项目概览

| 项目 | 说明 |
| --- | --- |
| 站点根目录 | `C:\path\to\my-blog` |
| 生成框架 | Hexo 8.1.2 |
| 主题 | Chic 1.0.5（EJS 模板 + Stylus 样式） |
| 文章格式 | Markdown + YAML front-matter |
| 前台预览 | http://localhost:4000 |
| 本地后台 | http://localhost:5001 |
| 构建产物 | `public/` |
| 部署目标 | GitHub Pages 用户主页 `https://用户名.github.io` |

**设计原则：后台与前台解耦。** 两套后台都放在 `source/` 之外，Hexo 构建时不会把它们打进 `public/`，前台始终是纯静态页面。

---

## 2. 环境要求

| 项目 | 要求 | 当前机器 |
| --- | --- | --- |
| 操作系统 | Windows 10 / 11 | Windows 10 Pro 19045 |
| Node.js | >= 20.19（Hexo 8 的要求） | v24.21.0 |
| npm | 随 Node 安装 | 已安装 |
| 浏览器 | Chrome / Edge / Firefox 现代版本 | — |
| 磁盘 | 约 100 MB（含依赖） | — |
| 端口 | 4000（前台）、5001（后台） | — |

依赖已经安装在本目录的 `node_modules/`（约 47 MB），日常使用不需要再联网安装。

---

## 3. 文件构成

### 3.1 完整目录树

```
C:\path\to\my-blog
│
├─ _config.yml                  站点总配置（标题、作者、URL、主题名）
├─ package.json                 依赖清单 + 命令脚本
├─ package-lock.json            依赖锁定文件（保证换机器后版本一致）
├─ .gitignore                   Git 忽略规则
├─ DOCS.md                      本文档（完整版）
├─ README.md                    仓库首页欢迎页（博客链接）
├─ start-admin.bat              双击启动本地后台
├─ start-preview.bat            双击启动前台预览
├─ build-site.bat               双击生成静态网站
│
├─ .github/workflows/deploy.yml 推送到 main 时自动构建并发布 Pages
│
├─ source/                      站点内容源（前台数据的唯一来源）
│  ├─ _posts/                   文章目录（Markdown）
│  ├─ _drafts/                  草稿目录
│  ├─ images/                   图片素材（正文引用 /images/xxx.png）
│  │  └─ posts/                 从文章内嵌 base64 抽取/保存的独立图片
│  ├─ about/index.md            关于页
│  ├─ tag/index.md              标签总览页（layout: tag）
│  └─ category/index.md         分类总览页（layout: category）
│
├─ themes/
│  └─ Chic/                     主题本体
│     ├─ _config.yml            主题配置（个人信息、导航、社交图标）
│     ├─ layout/                EJS 模板
│     │  ├─ layout.ejs          总布局
│     │  ├─ index.ejs           首页
│     │  ├─ post.ejs            文章页
│     │  ├─ page.ejs            独立页面
│     │  ├─ archive.ejs         归档页
│     │  ├─ tag.ejs             标签页
│     │  ├─ category.ejs        分类页
│     │  ├─ _partial/           头部、底部、分页、目录等片段
│     │  ├─ _page/              各类页面的内部模板
│     │  └─ _plugins/           MathJax 引入片段
│     ├─ source/
│     │  ├─ css/                Stylus 样式源码
│     │  │  ├─ style.styl       总入口
│     │  │  ├─ variable.styl    颜色、字体等变量
│     │  │  ├─ custom.styl      自定义样式（推荐写这里）
│     │  │  ├─ _highlight/      代码高亮配色方案
│     │  │  ├─ _lib/ _page/ _partial/   分模块样式
│     │  ├─ js/                 script.js、tocbot、mathjax
│     │  ├─ fonts/              图标字体、Lanting 字体
│     │  └─ image/avatar.jpeg   头像
│     ├─ languages/             多语言文案（保留 default.yml、zh-CN.yml）
│     └─ scripts/               主题自带的 Hexo 脚本
│
├─ admin/                       本地管理后台（Node 服务，不进入 public）
│  ├─ server.js                 Express 服务，提供 API
│  └─ public/
│     ├─ index.html             后台界面
│     ├─ app.js                 前端逻辑
│     └─ style.css              后台样式
│
├─ admin-online/
│  ├─ index.html                在线管理后台（富文本，通过 GitHub API 工作）
│  └─ vendor/                   marked + turndown，浏览器端 Markdown 转换
│
├─ scripts/
│  ├─ nojekyll.js               构建后自动写入 .nojekyll
│  ├─ empty-index.js            没有文章时生成空首页
│  └─ decrypt-posts.js          构建时解密文章 / 草稿正文
├─ lib/
│  └─ article-crypto.js         文章正文 AES-256-GCM 加解密工具
├─ tools/
│  ├─ generate-key.js           独立 AES-256 密钥生成器（仅用 Node 内置模块）
│  └─ encrypt-articles.js       批量加密 / 解密 / 查看文章加密状态
├─ .blog-key                    本地文章加密密钥（已忽略，不提交）
├─ AGENT_SETUP.md               交给 AI 自动配置的任务指南（含隐私与解耦规范）
│
├─ scaffolds/                   新建内容时的模板
│  ├─ post.md  page.md  draft.md
│
├─ node_modules/                已安装的依赖（不要上传 GitHub）
├─ public/                      构建产物（不要上传 GitHub，由 Actions 生成）
├─ db.json                      Hexo 缓存（可删除，会自动重建）
└─ .trash/                      后台删除文章的回收站
```

### 3.2 各类文件是否要上传 GitHub

| 路径 | 作用 | 上传 GitHub？ |
| --- | --- | --- |
| `public/` 内容 | 最终静态网站 | ✅ 手动部署时必须上传 |
| `source/` | 文章和页面源文件 | ⭕ 只在上线后台 / 用 Actions 时需要 |
| `themes/Chic/` | 主题 | ⭕ 同上 |
| `_config.yml` | 站点配置 | ⭕ 同上 |
| `package.json` / `package-lock.json` | 依赖声明 | ⭕ 用 Actions 时需要 |
| `admin/`、`admin-online/` | 两套后台 | ❌ 不需要（本地使用） |
| `node_modules/` | 依赖本体 | ❌ 绝对不要上传 |
| `public/` 文件夹本身 | 构建产物 | ❌ 只传内容，不传文件夹 |
| `db.json`、`.trash/` | 缓存和回收站 | ❌ 不需要 |

> 主题已完整放置在 `themes\Chic` 目录中，原始下载目录可按需删除或留作备份。

### 3.3 哪些文件可以放心改

| 想改什么 | 改哪里 |
| --- | --- |
| 站点标题、作者、域名 | `_config.yml` |
| 侧栏昵称、简介、头像 | `themes/Chic/_config.yml` |
| 导航菜单、社交图标 | `themes/Chic/_config.yml` 的 `nav` / `links` |
| 文章 | `source/_posts/*.md` 或后台 |
| 图片 | `source/images/` |
| 自定义 CSS | `themes/Chic/source/css/custom.styl` |
| 主题配色变量 | `themes/Chic/source/css/variable.styl` |
| 代码高亮配色 | `themes/Chic/source/css/style.styl` |
| 独立页面 | `source/<页面名>/index.md` |

---

## 4. 依赖清单

### 4.1 已安装的核心依赖

| 包 | 版本 | 用途 |
| --- | --- | --- |
| `hexo` | 8.1.2 | 静态站点生成框架 |
| `hexo-renderer-ejs` | 2.0.0 | 渲染主题的 EJS 模板 |
| `hexo-renderer-stylus` | 3.0.1 | 编译 Stylus 样式 |
| `hexo-renderer-marked` | 7.0.1 | 把 Markdown 渲染成 HTML |
| `hexo-generator-index` | 4.0.0 | 生成首页 |
| `hexo-generator-archive` | 2.0.0 | 生成归档页 `/archives/` |
| `hexo-generator-category` | 2.0.0 | 生成分类页 `/categories/xxx/` |
| `hexo-generator-tag` | 2.0.0 | 生成标签页 `/tags/xxx/` |
| `hexo-server` | 3.0.0 | 本地预览服务器 |
| `express` | 5.3.0 | 本地管理后台的 Web 服务 |
| `js-yaml` | 4.3.2 | 解析 / 生成 front-matter 和配置 |
| `marked` | 18.1.1 | 本地后台的 Markdown 实时预览 |

### 4.2 依赖的安装与恢复

```powershell
cd C:\path\to\my-blog

# 已安装过，正常不需要执行
npm install

# 换机器 / 删了 node_modules 后，按锁定版本精确恢复
npm ci
```

`npm ci` 会严格按 `package-lock.json` 安装，最适合迁移。

### 4.3 安装新依赖

```powershell
cd C:\path\to\my-blog
npm install 包名
```

新增的包会自动写进 `package.json` 和 `package-lock.json`，下次 `npm ci` 能还原。

### 4.4 依赖与主题的对应关系

- **必须保留**：`hexo-renderer-ejs`（没有它主题模板报错）、`hexo-renderer-stylus`（没有它 `style.css` 不会生成，页面全裸）
- **必须保留**：四个 generator（没有它们首页 / 归档 / 分类 / 标签页不会生成）
- **只影响后台**：`express`、`js-yaml`、`marked`，删掉后前台仍正常，但 `npm run admin` 会失败

---

## 5. 快速开始

### 5.1 双击运行（推荐）

| 文件 | 作用 | 地址 |
| --- | --- | --- |
| `start-admin.bat` | 启动本地管理后台 | http://localhost:5001 |
| `start-preview.bat` | 启动前台预览 | http://localhost:4000 |
| `build-site.bat` | 清理并生成静态网站 | 输出到 `public/` |

两个服务可以同时开，端口不冲突。关闭黑窗口即停止服务。

### 5.2 命令行运行

```powershell
cd C:\path\to\my-blog

npm run admin       # 本地后台 → 5001
npx hexo server     # 前台预览 → 4000
npx hexo generate   # 生成 public/
npx hexo clean      # 清理缓存
```

### 5.3 第一次使用建议顺序

1. 改 `_config.yml` 的 `title`、`author`、`url`
2. 改 `themes/Chic/_config.yml` 的 `navname`、`nickname`、`description`
3. 换头像 `themes/Chic/source/image/avatar.jpeg`
4. 打开后台写第一篇文章
5. 生成并上传

---

## 6. 写文章

### 6.1 通过后台写（推荐）

打开 http://localhost:5001 → 「文章」→「新建」→ 填标题和正文 → 「保存」。

### 6.2 通过命令行写

```powershell
cd C:\path\to\my-blog
npx hexo new post "文章标题"
```

生成 `source/_posts/文章标题.md`，用任意编辑器打开填写。

### 6.3 front-matter 字段

```yaml
---
title: 文章标题              # 必填
date: 2026-10-24 10:00:00    # 建议填，不填会用当前时间
categories:                  # 分类，可多个
  - 随笔
tags:                        # 标签，可多个
  - Hexo
  - 教程
mathjax: true                # 可选：本文需要数学公式时加上
---
```

- 日期写成 `YYYY-MM-DD HH:mm:ss`，**不要带时区**，否则显示会偏移
- 分类和标签可以写成行内数组：`categories: [随笔, 教程]`
- 同一篇文章可以属于多个分类，但一般建议只用一个主分类

### 6.4 数学公式

主题默认按需加载 MathJax：

1. 在文章 front-matter 加 `mathjax: true`
2. 行内公式用 `$...$`，块公式用 `$$...$$`

### 6.5 插入图片

图片一律以**独立文件**保存，不要以 base64 写进 Markdown。

1. 把图片放进 `source/images/`（或由后台上传）
2. 正文引用：

```markdown
![图片说明](/images/photo.png)
```

后台的三种上传方式都会自动处理：

- 点「插入图片」选择文件
- 在编辑区直接**粘贴**截图/图片
- 把图片**拖拽**进编辑区

以上都会上传为文件并插入 `/images/...` 路径。服务端保存时还有兜底：如果发现 `data:image/...;base64,...`，会自动解码成 `source/images/posts/` 下的独立文件并替换引用，Markdown 里不会残留 base64。

**路径必须以 `/` 开头**，不要用 `images/photo.png` 这种相对路径，否则子目录部署会 404。

为什么不能用 base64：

- base64 会让 Markdown 和生成的 HTML 膨胀约 33%，一篇文章可能从几十 KB 变成几十 MB
- 页面要等整个 HTML 下载完才显示，手机上容易打不开
- GitHub Contents API 单文件约 1 MB，在线后台无法打开/保存过大的文章
- 工作流或推送时大文件也容易触达 GitHub 的 25 MB / 100 MB 限制

### 6.6 图片标题（可选）

Chic 主题支持 Hexo 的图片标签，会在图片下方显示标题：

```markdown
{% img /images/photo.png 400 300 '"加载失败提示" "图片下方标题"' %}
```

### 6.7 图片懒加载

`_config.yml` 中已开启：

```yaml
marked:
  lazyload: true
```

生成的 `<img>` 会带 `loading="lazy"`，图片滚动到可视区域才加载，长文章更省流量。

在线后台粘贴/上传图片时会先在浏览器里压缩（最大边长 1600px，WebP 质量 0.82）再上传；本地后台上传保留原图。

### 6.8 文章正文加密

文章和草稿的**正文**以 AES-256-GCM 密文保存在仓库中，标题、日期、分类、标签等 front-matter 仍为明文（Hexo 生成列表和归档需要）。文件格式示例：

```markdown
---
title: "文章标题"
date: "2026-12-21 16:00:00"
encrypted: true
---

ENC1:<base64(12 字节 IV + 16 字节 Tag + 密文)>
```

- 密钥：32 字节随机密钥的 Base64 字符串。
  - 本地：保存在项目根目录 `.blog-key`（已加入 `.gitignore`，绝不提交），也可用环境变量 `BLOG_KEY` 覆盖。
  - GitHub Actions：在仓库 **Settings → Secrets and variables → Actions** 新建 Secret，名称为 `BLOG_KEY`，值为 `.blog-key` 的内容。
- 构建：`scripts/decrypt-posts.js` 在 Hexo 渲染前自动解密正文；密钥错误或缺失时构建会报错终止，不会输出密文页面。
- 本地后台：打开文章时自动解密、保存时自动加密，无需额外操作。
- 在线后台：顶部「文章密钥」填入同一个 Base64 密钥（保存在浏览器 localStorage，可点「清除」移除），打开 / 保存文章时自动解密 / 加密。
- 已有明文文章：运行 `node tools/encrypt-articles.js encrypt` 批量加密；`status` 查看状态；`decrypt` 可还原为明文（谨慎使用）。
- 图片文件不加密，仍是 `source/images/` 下的公开静态资源。
- 注意：Git 历史里的旧明文提交不会因加密而消失；需要彻底清除需重写历史。密钥遗失后加密文章无法恢复，请务必离线备份 `.blog-key`。

#### 6.8.1 AES 密钥是如何生成的（独立生成器）

当前版本使用独立脚本 `tools/generate-key.js` 生成密钥：

- 只依赖 Node.js 内置模块 `crypto` / `fs` / `path`，**不读取文章、配置、主题、后台数据或 `lib/article-crypto.js`**（与业务内容完全解耦）
- 生成方式：`crypto.randomBytes(32)` 产生 32 字节密码学随机数 → Base64 编码（44 字符）→ 写入项目根目录 `.blog-key`（一行文本，权限尽量设为 600）
- 这 32 字节即 AES-256-GCM 的 256 位密钥；`lib/article-crypto.js`、本地后台、`scripts/decrypt-posts.js` 只负责从 `.blog-key` 或环境变量 `BLOG_KEY` 读取，不在代码中生成或保存密钥
- 默认已存在 `.blog-key` 时拒绝覆盖，避免旧文章无法解密；`--force` 会先把旧密钥备份为 `.blog-key.<时间戳>.bak`，但仍需确认旧文章已可迁移
- 可选参数：
  - `--out <path>`：写入自定义路径（例如离线备份位置）
  - `--print`：生成后在终端显示一次密钥（谨慎使用，不要保存日志/截图）
  - `--help`：查看帮助
- 兼容旧入口：`node tools/encrypt-articles.js keygen` 与 `npm run keygen` 都会委托给独立生成器，参数一致
- 密钥保管：
  1. 本地：项目根 `.blog-key`（已在 `.gitignore` 中忽略）
  2. GitHub Actions：仓库 Secret `BLOG_KEY`，内容与 `.blog-key` 相同
  3. 在线后台：顶部「文章密钥」手动粘贴同一内容，仅保存在浏览器 localStorage
- 轮换密钥：先备份旧 `.blog-key`；用旧密钥执行 `node tools/encrypt-articles.js decrypt` 还原文章并确认安全 → 生成新密钥 → 执行 `encrypt` 重新加密 → 更新 GitHub Secret；不要在日常操作中随意重新生成密钥

---

## 7. 本地管理后台

### 7.1 启动

双击 `start-admin.bat`，或：

```powershell
cd C:\path\to\my-blog
npm run admin
```

打开 http://localhost:5001

### 7.2 功能说明

**文章**

- 左侧列表按日期倒序，支持搜索标题 / 文件名 / 分类
- 编辑标题、日期、分类、标签、MathJax 开关、正文
- **富文本编辑器**（像 Word 一样直接排版）：段落样式、字号、颜色、粗体、斜体、下划线、中划线、着重号、项目符号、编号列表、引用、代码块、链接、插图、清除格式、撤销重做
- 右上角可切换「富文本 / Markdown」，保存时自动在 HTML 与 Markdown 之间转换
- 「保存」写回 `source/_posts/文章标题.md`
- 「删除」把文件移到 `.trash/`，不会真正删除
- `Ctrl + S` 快捷保存
- 保留你在 front-matter 里手写的其他字段（如 `comments: false`）

> 字号、颜色、着重号、下划线这些 Markdown 表达不了的格式，会以行内 HTML（`<span>`、`<u>`）写进 Markdown，主题已内置对应样式，渲染正常。

**草稿**

- 左侧顶部「文章 / 草稿」切换
- 草稿保存在 `source/_drafts/`，不会出现在网站上
- 「发布为文章」把草稿移入 `source/_posts/`，日期为空时自动填当前时间

**定时上传**

- 把「日期」设为未来时间，工具栏会出现「定时发布」标记
- 到点后由 GitHub Actions 的定时构建（每 30 分钟）自动上线，可能有几分钟到半小时延迟
- 本地生成不会包含未来日期的文章（`_config.yml` 里 `future: false`）

**导入**

- 点「导入」选择本地 `.md` 文件，直接复制进当前的文章或草稿目录

**页面**

- 「页面」标签页可编辑 `source/about/index.md` 等独立页面
- 页面只改标题和正文，`layout`、日期等字段原样保留

**图片**

- 图片管理页同时列出 `source/images/` 根目录和 `source/images/posts/` 子目录下的全部图片，顶部显示总数、占用空间、已引用 / 未引用数量
- 卡片标注「引用 N」或「未引用」；可按 全部 / 已引用 / 未引用 筛选，也可按文件名或路径搜索
- 点击缩略图或「编辑」打开预览弹窗：查看原图、路径、大小、修改时间、尺寸，以及引用它的文章 / 草稿 / 页面（可一键打开对应文档）
- 重命名：修改文件名并自动同步更新文章、草稿、页面里对应的 `/images/...` 引用路径
- 编辑图片：支持左 / 右旋转 90°、水平 / 垂直翻转、等比缩放输出宽度，确认后写回原文件（PNG / JPG / WebP）
- 替换为新图片：上传新图覆盖原文件（自动转换为与原图一致的格式；GIF / SVG 等直接覆盖）
- 删除：文件移到 `.trash/` 回收站；若仍被文档引用会列出引用位置并二次确认，后端接口默认拒绝删除被引用的图片
- 「未引用」筛选下有「清理未引用」按钮，可一次性把没有被任何文档引用的图片移到回收站（例如上传后从文章中删掉的残留图片）
- 上传到 `source/images/`（选择文件、粘贴、拖拽都会自动上传成文件）
- 保存时自动把漏网的 base64 图片转成 `source/images/posts/` 下的独立文件
- 弹窗内可复制 `![名称](/images/xxx.png)` 或 `/images/...` 路径
- 支持多选上传

**设置**

- 直接编辑 `_config.yml`（站点）和 `themes/Chic/_config.yml`（主题）
- 保存前校验 YAML，写错会拒绝保存，不会把站点弄坏
- 保留注释，不会把配置重排成机器格式

**构建**

- 一键执行 `hexo generate`
- 显示完整日志和耗时

### 7.3 安全说明

- 服务只监听 `127.0.0.1`，同一局域网的其它设备也访问不到
- 不需要密码，因为它只操作本机文件
- 不要把 `admin/` 部署到公网服务器

### 7.4 后台用到的接口

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/api/posts` | 文章列表 |
| GET | `/api/posts/:name` | 读取单篇 |
| POST | `/api/posts` | 新建 |
| PUT | `/api/posts/:name` | 保存 |
| DELETE | `/api/posts/:name` | 删除（进回收站） |
| GET | `/api/images` | 图片列表（递归，含引用信息与未引用统计） |
| POST | `/api/upload` | 上传图片 |
| POST | `/api/images/rename` | 重命名并同步更新文章引用 |
| PUT | `/api/images/content` | 覆盖写入图片内容（旋转 / 翻转 / 缩放 / 替换） |
| POST | `/api/images/delete` | 删除图片（被引用时需 `force: true`） |
| DELETE | `/api/images/:name` | 删除图片（旧接口，仅根目录） |
| GET / PUT | `/api/settings` | 读取 / 保存配置 |
| POST | `/api/preview` | Markdown 预览 |
| POST | `/api/build` | 构建站点 |
| GET | `/api/status` | 运行状态 |

### 7.5 修改后台端口

```powershell
$env:ADMIN_PORT = "5002"
npm run admin
```

---

## 8. 在线管理后台

### 8.1 原理

`admin-online/index.html` 是纯静态页面，不依赖服务器。它在浏览器里用 GitHub API 直接读写仓库中的 Markdown 文件，改动以 commit 形式提交。

编辑器与本地后台一致：支持富文本排版（字号、颜色、粗体、斜体、下划线、中划线、着重号、列表等）和 Markdown 源码切换，保存时由 `vendor/` 里的 marked 和 turndown 在浏览器本地完成 HTML ↔ Markdown 转换。

适合：手机、平板、别人的电脑上临时改文章。
不适合：日常写作（本地后台更快、更安全）。

### 8.2 创建 GitHub Token

1. 登录 GitHub → 右上角头像 → **Settings**
2. 左侧最下方 → **Developer settings**
3. **Personal access tokens** → **Fine-grained tokens** → **Generate new token**
4. 填写：
   - Token name：`blog-admin`
   - Expiration：按需选择（建议 90 天）
   - Repository access：**Only select repositories** → 选中你的博客仓库
   - Permissions → Repository permissions → **Contents** → 选 **Read and write**
5. 生成后复制 Token（只显示一次）

### 8.3 使用

1. 双击 `admin-online/index.html`（`vendor/` 目录必须和它放在一起）
2. 填写：
   - GitHub 用户名
   - 仓库名（默认 `用户名.github.io`）
   - 分支（默认 `main`）
   - Token
   - 文章密钥（Base64；与本地 `.blog-key` 或 GitHub Secret `BLOG_KEY` 相同，打开 / 保存加密文章时使用）
3. 点「连接」
4. 左侧选文章或点「新建」，右侧编辑，点「保存到仓库」
5. 「插入图片」会上传到仓库的 `source/images/posts/`；直接粘贴/拖拽图片也可以，会先在浏览器里压缩（最大 1600px，WebP 质量 0.82）再上传
6. 保存时如果发现漏网的 `data:image` base64 图片，会自动上传成文件并替换成 URL
7. 左侧切换到「图片」模式可管理仓库 `source/images/` 下的全部图片（递归包含 `posts/` 子目录）：顶部按 全部 / 已引用 / 未引用 筛选并统计，卡片和左侧列表都会标注引用数
8. 点击图片打开预览弹窗：查看原图、引用路径、仓库路径、大小、尺寸，以及引用它的文章 / 草稿 / 页面（可一键打开对应文档）
9. 支持重命名（新建新文件并删除旧文件，同时自动更新文章、草稿、页面里的引用路径）、旋转 / 翻转 / 等比缩放（PNG / JPG / WebP）、替换为新图片、复制 Markdown / 路径、删除（被引用时会列出引用位置并二次确认）
10. 「未引用」筛选下可一键「清理未引用」，批量删除没有被任何文档引用的残留图片；删除通过 GitHub API 提交，GitHub 提交历史里仍可找回
11. 图片缩略图读取 `raw.githubusercontent.com`，适用于公开仓库；私有仓库建议使用本地后台的图片管理

Token 保存在浏览器 localStorage，公用电脑使用后点「清除」。

### 8.4 两个必须知道的限制

**限制一：仓库里必须有 `source/_posts` 目录**

在线后台编辑的是 Markdown 源文件。如果你只上传了 `public/` 里的 HTML，仓库里没有源文件，后台会提示目录不存在。这种情况请用本地后台。

**限制二：提交后需要等自动构建**

仓库已启用 GitHub Actions，提交后会自动构建并发布，通常 1～2 分钟上线。不要再去手动上传 `public/`。

在线后台现在支持：文章、草稿（含「发布为文章」）、定时发布（未来日期）、页面编辑（About 等）、图片上传。

### 8.5 托管在线后台（可选）

整个 `admin-online/` 目录（含 `vendor/`）可以放在任何静态位置：

- 直接双击本地打开（最简单）
- 放到独立的 GitHub 仓库并开启 Pages（`https://用户名.github.io/blog-admin/`）
- 上传到 Netlify / Vercel / Cloudflare Pages

**不要**放进博客仓库的 `public/`，那会把后台暴露在公开站点上（虽然没 Token 也操作不了，但没有必要）。

---

## 9. 部署到 GitHub Pages

### 9.1 部署前必改

打开 `C:\path\to\my-blog\_config.yml`：

```yaml
url: https://你的用户名.github.io
root: /
```

- `用户名.github.io` 这种**根仓库**：`root: /`
- `用户名.github.io/仓库名/` 这种**项目仓库**：`root: /仓库名/`

`root` 填错会导致 CSS、头像、图片全部 404。

### 9.2 生成静态文件

双击 `build-site.bat`，或：

```powershell
cd C:\path\to\my-blog
npx hexo clean
npx hexo generate
```

成功的标志是最后一行类似：

```
INFO  39 files generated in 120 ms
```

产物在 `public/`，根目录应包含：

```
index.html   archives/   categories/   tags/   about/
css/   js/   fonts/   image/   favicon.ico   .nojekyll
```

### 9.3 创建仓库

1. GitHub 右上角 **+** → **New repository**
2. Repository name 填 `你的用户名.github.io`
   - 例如用户名是 `zhangsan`，仓库名就必须是 `zhangsan.github.io`
3. 选择 **Public**
4. 不要勾选初始化 README / .gitignore
5. 创建

### 9.4 上传静态文件（网页方式）

1. 打开仓库首页 → **Add file** → **Upload files**
2. 打开 `C:\path\to\my-blog\public` 文件夹，`Ctrl+A` 全选**里面的内容**（不是 public 文件夹本身）
3. 拖进上传框
4. Commit changes

**注意**：

- 如果拖入后显示的是一个 `public` 子文件夹，说明你拖错层级了，删掉重来
- 仓库根目录应该是 `index.html`，而不是 `public/index.html`
- `.nojekyll` 是隐藏文件，Windows 资源管理器默认不显示。如果漏了，在仓库根目录 **Add file → Create new file**，文件名填 `.nojekyll`，内容留空即可

### 9.5 开启 Pages

1. 仓库 **Settings** → 左侧 **Pages**
2. **Source** 选 `Deploy from a branch`
3. Branch 选 `main`，目录选 `/ (root)`
4. **Save**
5. 等 1～2 分钟，页面顶部会显示站点地址

访问 `https://你的用户名.github.io`。

### 9.6 更新文章（当前使用自动构建）

本地写作后推送即可上线：

```powershell
cd C:\path\to\my-blog
npm run admin          # 写文章、草稿、页面
git add .
git commit -m "update"
git push
```

或者在在线后台（`admin-online/index.html`）保存，同样会自动触发构建。

推送后打开仓库 **Actions** 看 `Deploy Hexo`，1～2 分钟后网站更新。

> 不要再手动上传 `public/`，会和自动构建互相覆盖。

### 9.7 当前仓库的自动构建配置

| 项目 | 值 |
| --- | --- |
| 工作流文件 | `.github/workflows/deploy.yml` |
| 触发条件 | push 到 `main`、每 30 分钟定时、手动触发 |
| Pages Source | Settings → Pages → **GitHub Actions** |
| 构建环境 | Ubuntu + Node 22 + `npm ci` |
| 定时构建用途 | 让「定时上传」的文章到点自动上线 |
| 文章加密密钥 | Actions Secret `BLOG_KEY`（值为本地 `.blog-key` 内容，未配置时构建会因解密失败而中止） |

> GitHub 的定时任务可能延迟几分钟到半小时；仓库连续 60 天没有提交，定时任务会被自动暂停，届时手动点一次 **Run workflow** 即可恢复。

```powershell
cd C:\path\to\my-blog
git init
git add .
git commit -m "init blog"
git branch -M main
git remote add origin https://github.com/你的用户名/你的用户名.github.io.git
git push -u origin main
```

**不要混用两种方式**：

- 启用 Actions 后不要再手动上传 `public/`，两边会互相覆盖
- 如果仓库里之前用网页上传过 `public` 的 HTML，先把仓库清空再推源码，否则 HTML 和源码混在根目录
- 仓库里应当只有源码：`source/`、`themes/`、`_config.yml`、`package.json` 等，不应该有 `index.html`

### 9.8 三种部署方式对比

| 方式 | 仓库内容 | 在线后台 | 更新方式 | 适合 |
| --- | --- | --- | --- | --- |
| A. 网页上传 `public` | 纯静态页面 | ❌ 无源文件 | 重新上传 | 最简单，偶尔更新 |
| B. Git 推送 `public` | 纯静态页面 | ❌ | 命令行 push | 熟悉 Git，频繁更新 |
| C. GitHub Actions | 源码 | ✅ | 提交即上线 | 想用在线后台 |

> 方式 B：在 `public/` 目录里单独 `git init` 并强制推送。注意这会覆盖仓库原有内容。

### 9.9 绑定自定义域名（可选）

1. 域名 DNS 添加 CNAME 记录指向 `你的用户名.github.io`
2. 仓库 Settings → Pages → Custom domain 填写域名
3. 修改 `_config.yml`：

```yaml
url: https://你的域名.com
root: /
```

4. 重新生成并上传；或把域名写进 `source/CNAME`（内容只有一行域名），Hexo 会把它生成到 `public/CNAME`

---

## 10. 配置说明

### 10.1 站点配置 `_config.yml`

```yaml
title: 我的博客             # 浏览器标签页 / 页面标题
subtitle: ''
description: ''             # SEO 描述
author: 你的名字            # 页脚版权显示
language: zh-CN             # 语言
timezone: 'Asia/Shanghai'   # 时区，影响日期显示

url: https://用户名.github.io   # 部署地址
root: /                     # 根目录，项目仓库要改成 /仓库名/
permalink: :year/:month/:day/:title/   # 文章 URL 结构
theme: Chic                 # 主题名，不要改

deploy:
  type: ''                  # 手动上传时保持为空
```

### 10.2 主题配置 `themes/Chic/_config.yml`

```yaml
navname: 我的博客           # 左上角站点名

nav:                        # 顶部导航
  Posts: /archives
  Categories: /category
  Tags: /tag
  About: /about

nickname: 你的名字          # 侧栏名字

description: "这里是 **我的个人博客**。"   # 侧栏简介，支持 Markdown

avatar: /image/avatar.jpeg  # 侧栏头像

links:                      # 侧栏社交图标（键名是图标名，不要自造）
  Blog: /archives
  # Github: https://github.com/yourname
  # Weibo: https://weibo.com/yourname
  # ZhiHu: https://www.zhihu.com/people/yourname

post_toc_enable: true       # 文章目录
post_copyright_enable: true # 文章版权声明
mathjax:
  enable: true
  import: demand            # demand=按需加载，推荐
```

可用的 `links` 键名（不完整列表）：`Blog`、`Category`、`Tags`、`Link`、`Resume`、`Publish`、`Trophy`、`Gallery`、`RSS`、`AliPay`、`ZhiHu`、`LinkedIn`、`FaceBook`、`Twitter`、`Skype`、`CodeSandBox`、`CodePen`、`Sketch`、`Gitlab`、`Dribbble`、`Instagram`、`Reddit`、`YouTube`、`QQ`、`Weibo`、`WeChat`、`Github`。

### 10.3 换头像

把图片放到 `themes/Chic/source/image/`，例如 `me.jpg`，然后改：

```yaml
avatar: /image/me.jpg
```

建议正方形，200×200 以上。

### 10.4 改主题色 / 字体

`themes/Chic/source/css/variable.styl` 里集中定义了颜色和字体变量，改完重新生成即可。

### 10.5 添加自定义页面

```powershell
npx hexo new page "links"
```

在 `source/links/index.md` 的 front-matter 写：

```yaml
---
title: 友情链接
date: 2026-10-24 10:00:00
---
```

再在主题配置的 `nav` 里加一行 `Links: /links`。

### 10.6 修改主题后清缓存

改 `_config.yml`、主题配置或样式后：

```powershell
npx hexo clean
npx hexo generate
```

---

## 11. 备份与迁移

### 11.1 备份什么

必须备份：

```
_config.yml
package.json
package-lock.json
source/
themes/
admin/
admin-online/
scripts/
lib/
tools/
scaffolds/
.blog-key          # 文章加密密钥，务必离线备份，绝不提交
```

可以不备份（能重新生成）：

```
node_modules/     npm ci 可恢复
public/           hexo generate 可恢复
db.json           缓存
.trash/           回收站
```

### 11.2 迁移到另一台电脑

1. 复制整个 `my-blog` 文件夹（可以排除 `node_modules`、`public`、`db.json`）
2. 安装 Node.js 20.19+
3. 进入目录执行：

```powershell
npm ci
npx hexo generate
```

4. 双击 `start-admin.bat` 继续写文章

### 11.3 完整打包（含依赖）

如果目标机器不能联网，把 `node_modules` 一起复制即可，Node 版本保持一致。

---

## 12. 常见问题

**Q1：页面能打开，但样式全丢、头像 404**

`_config.yml` 的 `root` 不对。

- `用户名.github.io` → `root: /`
- `用户名.github.io/仓库名/` → `root: /仓库名/`

改完执行 `npx hexo clean && npx hexo generate`，重新上传。

**Q2：上传后首页 404**

仓库根目录里应该直接是 `index.html`。如果你看到的是一个 `public` 文件夹，说明整层拖进去了，需要把里面的内容移到根目录。

**Q3：改了配置不生效**

```powershell
npx hexo clean
npx hexo generate
```

**Q4：文章日期显示差 8 小时**

front-matter 里的日期不要带 `Z` 或时区：

```yaml
date: 2026-10-24 10:00:00     # ✅
date: 2026-10-24T10:00:00Z   # ❌ 会按 UTC 处理
```

**Q5：`npx hexo` 只显示 help、init、version 三个命令**

说明 Hexo 没认出这是站点目录。检查 `package.json` 里是否有：

```json
"hexo": { "version": "8.1.2" }
```

**Q6：`hexo generate` 报 Cannot find module**

依赖缺失，执行：

```powershell
npm ci
```

**Q7：4000 或 5001 端口被占用**

```powershell
npx hexo server -p 4001        # 前台换端口
$env:ADMIN_PORT="5002"; npm run admin   # 后台换端口
```

**Q8：误删了文章**

去 `C:\path\to\my-blog\.trash\` 找对应 `.bak` 文件，重命名回 `.md` 放回 `source/_posts/`。

**Q9：在线后台提示 `source/_posts` 不存在**

仓库里只有 `public` 的静态文件。在线后台需要 Markdown 源文件，请改用本地后台；或按 9.7 把源码推到仓库。

**Q10：上传后中文标签页 404**

GitHub Pages 支持中文路径，但需要 URL 编码。确认上传时目录名没有被改动，且 `root` 配置正确。浏览器地址栏里中文会显示为 `%E4%B8%AD%E6%96%87` 属于正常现象。

**Q11：想升级 Hexo**

先备份 `themes/Chic` 和你的配置，再执行：

```powershell
npm install hexo@latest
npx hexo clean
npx hexo generate
```

主题较老（2019 年），大版本升级后请检查所有页面是否正常。

**Q12：后台保存配置报错**

YAML 语法错误，比如用了 Tab 缩进、冒号后缺空格。YAML 只能用空格缩进，冒号后必须有一个空格。

**Q13：文章页面几十 MB、手机打不开**

多半是图片以 base64 写进了 Markdown（`data:image/...;base64,...`）。

- 本地后台保存时会自动把它拆成 `source/images/posts/` 下的独立文件并替换引用
- 在线后台粘贴/上传图片会先压缩（最大 1600px，WebP）再上传，保存前也会做一次兜底
- 用编辑器搜索 `data:image` 可以快速确认；正常文章应该是几 KB 的 Markdown + 单独的图片文件
- 单篇文章 Markdown 超过 1 MB 时，在线后台（GitHub Contents API 限制）可能打不开，需要本地处理

**Q14：图片太大 / 上传失败**

- 在线后台：自动压缩为 WebP；仍失败时检查网络和 Token 权限
- 本地后台：上传保留原图，建议先用图片工具压到 1 MB 以内
- GitHub 限制：网页上传单文件 25 MB，git push 单文件 100 MB，Pages 站点建议小于 1 GB
- 图片很多时可以考虑独立图床或对象存储（如 Cloudflare R2、jsDelivr + 独立仓库）

**Q15：构建报 `正文解密失败` 或 `未找到文章加密密钥`**

说明构建环境没有正确拿到 `BLOG_KEY`：

- 本地：确认项目根目录存在 `.blog-key`（内容为 44 字符 Base64），或临时设置环境变量 `BLOG_KEY`
- GitHub Actions：在仓库 Settings → Secrets and variables → Actions 添加名为 `BLOG_KEY` 的 Secret，内容与 `.blog-key` 一致
- 密钥不匹配或遗失时无法解密已加密文章；请从离线备份恢复密钥，不要随意重新生成

---

## 13. 命令速查

```powershell
cd C:\path\to\my-blog

# 启动
npm run admin                 # 后台 http://localhost:5001
npx hexo server               # 前台 http://localhost:4000

# 写作
npx hexo new post "标题"       # 新文章
npx hexo new page "页面名"     # 新页面

# 构建
npx hexo clean                # 清缓存
npx hexo generate             # 生成 public/

# 依赖
npm ci                        # 按 lock 恢复依赖
npm install                   # 安装 package.json 里的依赖
npm ls --depth=0              # 查看已安装依赖

# 文章加密
node tools/generate-key.js               # 独立生成 AES-256 密钥（.blog-key，不显示密钥内容）
npm run keygen                           # 同上的 npm 脚本入口
node tools/encrypt-articles.js status    # 查看文章 / 草稿加密状态
node tools/encrypt-articles.js encrypt   # 加密所有尚未加密的文章和草稿
node tools/encrypt-articles.js decrypt   # 解密为明文（谨慎使用）
node tools/encrypt-articles.js keygen    # 兼容旧入口，委托独立生成器
node tools/encrypt-articles.js show-key  # 查看当前生效的密钥（谨慎使用）
```

| 地址 | 用途 |
| --- | --- |
| http://localhost:4000 | 前台预览 |
| http://localhost:5001 | 本地管理后台 |
| https://用户名.github.io | 线上站点 |

---

*文档基于 2026-10-24 的项目状态编写，2026-12-21 补充图片管理页、文章正文加密、独立密钥生成器、AI 自动配置与许可协议说明。*

---

## 15. 许可协议与署名

完整协议见项目根目录 `LICENSE.md`，采用分范围许可：

- **原主题及衍生修改**：`themes/Chic/` 基于 Siricee 的 [hexo-theme-Chic](https://github.com/Siricee/hexo-theme-Chic)，采用 **CC BY-NC-SA 4.0**；二次制作中的主题修改属于演绎作品，继续按 CC BY-NC-SA 4.0 分发，须保留署名、许可链接、修改声明，并遵守非商业性使用与相同方式共享要求。
- **原创部分**：风穴翔（<https://github.com/Ma8967>）原创的 `admin/`、`admin-online/` 非 vendor 代码、`lib/`、`tools/`、`scripts/`、文档与原创配置/示例采用 **MIT License**；版权声明为 `Copyright (c) 2026 风穴翔 (https://github.com/Ma8967)`。
- **第三方组件**：marked、turndown、Hexo、字体、iconfont、代码高亮主题等遵循各自上游许可。
- **整体使用注意**：虽然原创部分是 MIT，但由于项目包含 CC BY-NC-SA 4.0 的 Chic 主题，包含主题的整体项目不得用于商业目的，且对主题的演绎部分须以相同方式共享；只单独使用不含主题的原创代码时可按 MIT 使用。
- **脱敏资源重新发布时**：保留 `LICENSE.md`、`themes/Chic/LICENSE.md` 与所需署名，不得删除原作者信息或许可链接。

推荐署名文本：

> 本项目基于 Siricee 的 hexo-theme-Chic（https://github.com/Siricee/hexo-theme-Chic）修改制作，原主题采用 CC BY-NC-SA 4.0 许可。主题修改及原创部分：风穴翔（https://github.com/Ma8967）；原创部分采用 MIT 许可，详见 LICENSE.md。

---

## 14. AI 自动配置与隐私解耦

### 14.1 交给 AI 自动配置

项目根目录提供了 `AGENT_SETUP.md`，这是一篇可直接交给 AI 编码助手的任务指南。使用时，把 `AGENT_SETUP.md` 和下面的参数一起交给 AI：

```text
GITHUB_USERNAME: <你的 GitHub 用户名>
REPO_NAME: <仓库名，默认 用户名.github.io>
BRANCH: main
SITE_TITLE: <站点标题>
AUTHOR_NAME: <作者名>
SITE_URL: <https://用户名.github.io>
SITE_DESCRIPTION: <可选>
CONTACT_LINKS: <可选>
```

AI 会按指南执行：

1. 检查 Node.js 环境并安装依赖（`npm ci`）
2. 替换 `_config.yml`、`themes/Chic/_config.yml`、`source/about/index.md` 等占位信息
3. 运行 `node tools/generate-key.js` 自动生成 `.blog-key`，校验格式与被 `.gitignore` 忽略，但不输出密钥内容
4. 在用户明确授权后配置 GitHub 仓库、Secret `BLOG_KEY`、Pages 与 Actions
5. 验证本地后台、在线后台、文章加密与 `npx hexo generate` 构建
6. 输出交付报告，列出修改文件、仍保留的占位符和需用户手动完成的步骤

没有用户明确同意时，AI **不会执行 commit / push / 上传**。

### 14.2 隐私资源与信息处理规则

| 类别 | 示例 | 处理要求 |
|---|---|---|
| 公开信息 | 代码、主题、文档、模板配置 | 可提交；保留第三方许可证署名 |
| 个人展示信息 | 标题、作者、头像、社交链接、About | 仅在用户提供后写入；再次发布模板时替换回占位符 |
| 私人内容 | 文章、草稿、上传图片、个人素材 | 只放在 `source/`；正文加密不保护 front-matter 与图片，敏感图片不要放仓库 |
| 秘密凭据 | `.blog-key`、GitHub Secret `BLOG_KEY`、PAT/Token、在线后台 localStorage | 绝不提交、不打印、不截图、不写日志；只通过生成器写入 `.blog-key` 或用户手动输入 / CI Secret |
| 派生敏感信息 | Git 历史旧明文、`public/` 生成 HTML、`db.json`、`.trash/`、备份、终端日志 | 不提交；发布脱敏模板时排除；旧 Git 历史中的明文不会因加密消失 |

### 14.3 模块解耦清单

- **密钥生成器解耦**：`tools/generate-key.js` 只依赖 Node 内置模块，不读取文章、配置、主题、后台或加密模块
- **密钥与代码/内容解耦**：密钥仅来自 `.blog-key` 或环境变量 `BLOG_KEY`；不写入源码、文章、主题或前端页面
- **配置与代码解耦**：站点信息集中在 `_config.yml` 与 `themes/Chic/_config.yml`
- **前台与后台解耦**：`admin/`、`admin-online/` 不进入 Hexo 构建；在线后台 Token/密钥只保存在浏览器 localStorage
- **构建与部署解耦**：GitHub Actions 通过 Secret 注入密钥；仓库内只保留密文正文
- **媒体与正文解耦**：图片不加密，仍为公开静态资源；敏感媒体需要单独处理或不入库
- **再次发布脱敏资源时**：删除个人文章、草稿、图片、头像、链接、`.git` 历史、`public/`、`db.json`、`.trash/`、备份与 `.blog-key`；使用新的干净仓库，不依赖加密隐藏历史明文
