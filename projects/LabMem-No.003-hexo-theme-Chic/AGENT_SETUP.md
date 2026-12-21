# 博客模板 AI 自动配置指南（Agent Setup）

> 这是一篇可以直接交给 AI 编码代理执行的任务文档。  
> 把本文件交给 AI 时，在末尾补充你的个性化参数即可让它自动完成配置。  
> 本文件本身不包含任何密钥、Token 或个人信息。

---

## 0. 给 AI 的角色与任务目标

你是一名负责配置并验证本 Hexo 博客模板的 AI 工程助手。你的任务是：

1. 读取本目录结构，理解各模块职责，不破坏模板原有功能
2. 根据用户提供的参数替换站点占位信息
3. 使用独立密钥生成器自动生成文章加密密钥，并正确接入本地 / CI / 在线后台
4. 在用户明确授权后配置 GitHub 仓库、GitHub Actions Secret 与 Pages 部署
5. 完成本地后台、在线后台、文章加密与静态构建的验证
6. 始终遵守隐私信息处理与模块解耦规范，不泄露任何秘密或个人数据

**默认边界：未得到用户明确同意，不要执行 git commit、git push、上传、发布或修改仓库设置。**

### 需要用户提供的参数

| 参数 | 说明 | 默认值 |
|---|---|---|
| `GITHUB_USERNAME` | GitHub 用户名 | **必填（询问用户）** |
| `REPO_NAME` | 仓库名 | `用户名.github.io` |
| `BRANCH` | 部署分支 | `main` |
| `SITE_TITLE` | 站点标题 | `My Blog` |
| `AUTHOR_NAME` | 作者名 | `Your Name` |
| `SITE_URL` | 站点地址 | `https://用户名.github.io` |
| `SITE_DESCRIPTION` | 站点简介（可选） | 留空或用户提供 |
| `CONTACT_LINKS` | 社交链接（可选） | 使用占位或移除 |

如果用户没有提供上述信息：

- 不要编造或猜测用户的真实身份、联系方式
- 可以先保留占位符并告知用户；涉及推送 / 发布时，必须确认占位符是否需要替换

---

## 1. 目录职责与模块解耦

配置前先理解各目录，不要把所有功能揉进同一个文件：

| 路径 | 职责 | 隐私级别 | 是否可修改 |
|---|---|---|---|
| `source/` | 站点内容：文章、草稿、页面、图片 | 写入后属于用户内容 | ✅ 按用户需求 |
| `themes/Chic/` | 主题模板、样式、字体、图标 | 公开（含第三方署名） | ⚠️ 仅样式/配置需要时 |
| `_config.yml` | Hexo 站点配置（标题、作者、URL） | 个人配置 | ✅ 替换占位符 |
| `themes/Chic/_config.yml` | 主题配置（昵称、头像、社交链接） | 个人配置 | ✅ 替换占位符 |
| `lib/article-crypto.js` | 文章正文 AES-256-GCM 加解密模块 | 公开代码，不含密钥 | ⚠️ 通常无需改 |
| `scripts/decrypt-posts.js` | Hexo 构建前解密正文 | 公开代码 | ⚠️ 通常无需改 |
| `tools/generate-key.js` | **独立密钥生成器**，只用 Node 内置模块 | 公开工具，不读取内容 | ⚠️ 通常无需改 |
| `tools/encrypt-articles.js` | 文章批量加解密 / 状态查看 / show-key | 公开工具 | ⚠️ 通常无需改 |
| `admin/` | 本地管理后台（Express，端口 5001） | 公开代码，无凭据 | ✅ 一般无需改 |
| `admin-online/` | 在线管理后台（纯静态，GitHub API） | 公开代码，无凭据 | ✅ 一般无需改 |
| `.github/workflows/deploy.yml` | Actions 自动构建和 Pages 部署 | 公开配置 | ✅ 部署时检查 |
| `.gitignore` | 忽略依赖、构建产物、密钥、回收站 | 公开配置 | ❌ 不要删关键条目 |
| `.blog-key` | **本地文章加密密钥（秘密）** | **秘密，绝不能提交** | 仅由生成器创建 |
| `AGENT_SETUP.md` / `DOCS.md` / `README.md` | 文档 | 公开 | 可按需补充 |

### 解耦原则

- **密钥与内容解耦**：密钥只保存在项目根目录 `.blog-key` 或环境变量 `BLOG_KEY` 中；不写进文章、配置文件、前端 JS、后台源码或主题。
- **生成器与业务解耦**：`tools/generate-key.js` 不依赖 `lib/article-crypto.js`、不读取文章/配置/主题/后台数据，只用 `crypto.randomBytes(32)` 生成 32 字节随机数的 Base64 字符串（44 字符）。
- **站点配置与代码解耦**：站点信息集中在 `_config.yml` 与 `themes/Chic/_config.yml`，不要硬编码到模板或脚本里。
- **后台与内容解耦**：`admin/` 与 `admin-online/` 通过文件系统或 GitHub API 操作内容，Token 和密钥只由用户在界面输入并保存在浏览器 `localStorage`。
- **部署秘密与仓库解耦**：GitHub Actions 通过 Secret `BLOG_KEY` 注入密钥，仓库里只有加密后的正文。
- **内容与媒体解耦**：正文可以加密，但 `source/images/` 图片是公开静态资源，不加密；敏感图片不要放进仓库。
- **密钥轮换**：更换密钥会使旧密钥加密的文章无法解密；需要先备份旧密钥、解密或重新加密文章后再切换。

---

## 2. 隐私资源、信息的处理与解耦（非常重要）

AI 在执行任何步骤前必须遵守以下规则。

### 2.1 信息分类

| 类别 | 示例 | 处理方式 |
|---|---|---|
| 公开信息 | 代码、主题、文档、模板配置 | 可以提交到公开仓库 |
| 个人展示信息 | 站点标题、作者名、头像、个人链接、About 页面 | 仅在用户提供后写入；重新发布模板时替换为占位符 |
| 私人内容 | 文章、草稿、上传图片、个人记录 | 仅保存在 `source/`；正文加密仅保护仓库中的正文，front-matter 与图片仍公开 |
| 秘密凭据 | `.blog-key`、`BLOG_KEY`、GitHub PAT/Token、在线后台 localStorage | 绝不提交、打印、截图、写入日志或发送给第三方 |
| 派生敏感数据 | Git 历史中的旧明文、`public/` 生成的 HTML、`db.json`、`.trash/`、备份文件、终端日志 | 不要提交；发布脱敏资源时必须排除；旧历史中的明文不会因加密自动消失 |

### 2.2 必须遵守的规则

1. **不要读取或修改项目目录之外的无关文件**；不要遍历用户主目录或上传本机文件。
2. **不要输出秘密**：`tools/generate-key.js` 默认不显示密钥；除非用户明确要求，不要执行 `--print`；报告中不要出现密钥、Token 原文。
3. **不要提交密钥**：确认 `.gitignore` 包含 `/.blog-key`、`/.blog-key.*`、`/node_modules/`、`/public/`、`/db.json`、`/.trash/`；用 `git check-ignore -v .blog-key` 验证。
4. **不要在代码、文档、文章、配置中硬编码用户个人信息或凭据**；所有身份信息通过配置占位符管理。
5. **不要在未经用户明确同意时 commit / push / 上传 / 修改远程仓库或 GitHub 设置**。
6. **备份先于破坏性操作**：覆盖配置、重新生成密钥、加密/解密批量文章、删除文件前先备份或确认。
7. **重新发布脱敏模板时**：移除个人文章、草稿、图片、头像、链接、邮箱、历史 `.git`、`public/`、`db.json`、`.trash/`、备份和 `.blog-key`；使用新仓库或清理历史，不要假设加密可以保护旧提交。
8. **第三方开源内容与许可署名**：保留 `LICENSE.md`、`themes/Chic/LICENSE.md` 以及主题、字体、vendor 脚本中的版权、许可证和署名信息（包括原作者 Siricee、CC BY-NC-SA 4.0 许可链接、风穴翔的 MIT 署名）；不要为了“脱敏”或“清理”删除法律要求的署名与许可声明。具体授权范围见 `LICENSE.md`。
9. **Token 最小权限**：在线后台使用 Fine-grained Token，仅勾选目标仓库的 **Contents: Read and write**；公共电脑使用后提醒用户点「清除」。
10. **提醒用户**：GitHub Pages 的公开页面是解密后的明文 HTML；文章加密只解决“仓库文件不是明文”。

---

## 3. 自动配置步骤（AI 按顺序执行）

### 第 0 步：检查环境与保护现场

```powershell
# 工作目录
Get-Location
# Node.js 版本需要 >= 20.19
node -v
npm -v
# 列出项目结构
Get-ChildItem -Force
```

- 若已有 `.blog-key` 或用户已有内容，**不要覆盖**，先提示并备份
- 确认当前目录是资源根目录（含 `package.json`、`source/`、`themes/Chic/`、`admin/`、`admin-online/`）

### 第 1 步：安装依赖

```powershell
npm ci
```

如果 `npm ci` 失败，再执行 `npm install` 并报告差异。

### 第 2 步：替换站点和个人展示占位信息

按用户提供的参数修改：

1. `_config.yml`
   - `title`、`author`、`description`（可选）
   - `url`：`https://用户名.github.io` 或自定义域名
   - `root`：根仓库保持 `/`；项目仓库改为 `/仓库名/`
   - 保留 `theme: Chic`、`future: false`、`marked.lazyload: true` 等模板配置
2. `themes/Chic/_config.yml`
   - `navname`、`nickname`、`description`、`avatar`
   - `links`：把 `https://github.com/yourname` 替换为用户提供的链接；不提供时保留占位或移除
   - 不要写入任何 Token 或私密信息
3. `source/about/index.md`
   - 用中性或用户提供的自我介绍替换示例文字
4. 头像 / 示例图片（可选）
   - 头像路径见 `themes/Chic/_config.yml` 的 `avatar`
   - 用户提供头像时放到 `themes/Chic/source/image/` 并同步路径
   - 没有提供时保留中性占位图 `avatar.svg`、`demo.svg`

### 第 3 步：自动生成 AES 密钥（核心步骤）

本项目当前版本的密钥生成方式：

- 使用 Node.js 内置 `crypto.randomBytes(32)` 生成 **32 字节密码学随机数**
- 转为 **Base64（44 字符）**，写入项目根目录 `.blog-key`（一行文本）
- 加密算法为 **AES-256-GCM**；加解密模块只读取 `.blog-key` 或环境变量 `BLOG_KEY`，密钥与代码、站点内容完全分离

执行独立生成器（**默认不覆盖已有密钥，不打印密钥**）：

```powershell
node tools/generate-key.js
# 或者（等价，工程脚本入口）
npm run keygen
```

生成器说明：

- 默认输出：项目根目录 `.blog-key`
- `--out <路径>`：写入指定路径（例如临时备份位置）
- `--force`：仅在用户明确确认后使用；脚本会先把旧密钥重命名为 `.blog-key.<时间戳>.bak`，但新密钥无法解密旧文章
- `--print`：仅在用户明确要求查看密钥时使用，**不要写入报告、日志或聊天记录**

生成后验证（只检查格式与忽略状态，**不要打印密钥内容**）：

```powershell
# 应为 44（去除换行后）
(Get-Content .blog-key -Raw).Trim().Length
# 应输出 .gitignore 的忽略规则
git check-ignore -v .blog-key
```

如果 `.gitignore` 尚未忽略 `.blog-key`，先补充：

```gitignore
/.blog-key
/.blog-key.*
```

**备份与 GitHub Secret（需用户操作或经用户授权后执行）：**

1. 让用户把 `.blog-key` 复制到仓库之外的离线安全位置
2. 用户授权配置 GitHub Secret 时，可使用（GitHub CLI 需已登录）：
   ```powershell
   gh secret set BLOG_KEY < .blog-key
   ```
   或指导用户手动到仓库 **Settings → Secrets and variables → Actions → New repository secret**：
   - Name：`BLOG_KEY`
   - Secret：粘贴 `.blog-key` 的完整内容
3. 不要将 `.blog-key` 复制进 `source/`、`admin/`、`public/` 或任何会被提交的目录

### 第 4 步：GitHub 仓库、Actions 与 Pages（仅在用户明确授权上传后）

- 检查 `.gitignore` 是否忽略：`node_modules/`、`public/`、`db.json`、`.trash/`、`.blog-key`、`.blog-key.*`
- 确认 `.github/workflows/deploy.yml` 的 `npx hexo generate` 步骤包含：
  ```yaml
  env:
    BLOG_KEY: ${{ secrets.BLOG_KEY }}
  ```
- 创建或连接仓库后（不要覆盖已有仓库）：
  ```powershell
  git init
  git add .
  git commit -m "Initial blog setup"
  git branch -M main
  git remote add origin https://github.com/<用户名>/<仓库名>.git
  git push -u origin main
  ```
- 在仓库 Settings → Pages → Source 选择 **GitHub Actions**
- 在 Actions 页面确认工作流成功；如失败，优先检查 Secret `BLOG_KEY` 是否配置且与 `.blog-key` 一致

### 第 5 步：两套后台配置

**本地后台：**

```powershell
npm run admin
```

- 打开 `http://localhost:5001`
- 本地后台直接操作本机 `source/`，自动读取项目根目录 `.blog-key` 或环境变量 `BLOG_KEY`
- 只需监听 `127.0.0.1`，无需额外账号密码；不要暴露到公网

**在线后台：**

- 打开 `admin-online/index.html`（保持 `vendor/` 与它同级）
- 用户在界面填写：GitHub 用户名、仓库名、分支、Token、文章密钥
- Token 权限：Fine-grained PAT，目标仓库 **Contents: Read and write**
- 文章密钥：粘贴 `.blog-key` 的内容（与 GitHub Secret `BLOG_KEY` 相同）
- 不要替用户把 Token/密钥硬编码进 `index.html`；它们只保存在当前浏览器的 `localStorage`
- 公共电脑使用后提醒用户点击「清除」

### 第 6 步：验证

```powershell
# 1. 查看文章 / 草稿加密状态
node tools/encrypt-articles.js status

# 2. 构建静态站点
npx hexo clean
npx hexo generate

# 3. 本地预览（可选，人工检查）
npx hexo server
```

验证项：

- [ ] 构建命令 exit code 为 0，`public/index.html` 存在
- [ ] `public/` HTML 中不出现 `ENC1:` 密文标记
- [ ] 加密文章的 `source/_posts/*.md` 正文为 `ENC1:` 密文，front-matter 有 `encrypted: true`
- [ ] `.blog-key` 不出现在 `git status --short` 中
- [ ] 本地后台可打开文章、保存后文件为密文、再打开可正常显示明文
- [ ] 在线后台连接后能读取文章、图片引用统计正常
- [ ] GitHub Actions 运行成功（如已推送）
- [ ] 用错误密钥构建会失败并给出明确错误（可选测试）

> 示例文章在脱敏模板中是**明文**，方便首次直接构建。需要体验加密时，在后台打开并重新保存文章，或经用户确认后运行：
> ```powershell
> node tools/encrypt-articles.js encrypt
> ```
> 批量加密会修改 `source/_posts` 与 `source/_drafts`，执行前务必确认或备份。

### 第 7 步：交付报告

向用户报告以下内容（**不要包含密钥、Token 等秘密原文**）：

1. 已修改的文件清单和修改原因
2. 已替换的占位信息 / 仍保留的占位符
3. 密钥生成状态：`.blog-key` 是否创建、格式校验结果、备份位置（只写路径，不写内容）
4. GitHub Secret 是否已配置、Actions 运行结果
5. 验证命令与结果
6. 是否执行了 git commit / push（以及是否经用户授权）
7. 下一步需要用户手动完成的事项

---

## 4. 一键交给 AI 的提示词模板

复制下面模板，填入你的信息后交给 AI：

```text
请阅读并严格执行当前目录中的 AGENT_SETUP.md，配置这个 Hexo 博客模板。

我的参数：
- GITHUB_USERNAME: <填写你的 GitHub 用户名>
- REPO_NAME: <如 yourname.github.io>
- BRANCH: main
- SITE_TITLE: <站点标题>
- AUTHOR_NAME: <作者名>
- SITE_URL: <https://yourname.github.io>
- SITE_DESCRIPTION: <可选>
- CONTACT_LINKS: <可选>

要求：
1. 先检查环境并安装依赖，不要修改项目目录外的文件
2. 用 tools/generate-key.js 自动生成 .blog-key，不要显示密钥内容
3. 按 AGENT_SETUP.md 第 2 节处理隐私信息：不要把密钥、Token、个人信息写入代码或提交
4. 没有我的明确确认前，不要执行 git commit、git push 或上传
5. 完成后按第 7 步汇报结果，列出仍保留的占位符
```

---

## 5. 常见问题与故障排查

| 问题 | 原因 | 处理 |
|---|---|---|
| `未找到文章加密密钥` / `正文解密失败` | 本地没有 `.blog-key` 或 CI 没有配置 `BLOG_KEY`，或密钥不匹配 | 本地运行 `node tools/generate-key.js` 或恢复备份；GitHub 配置 Secret `BLOG_KEY`；不要随意重新生成已有文章使用的密钥 |
| 想更换密钥 | 旧密钥明文/密文仍在使用 | 先备份旧 `.blog-key`；用旧密钥 `node tools/encrypt-articles.js decrypt` 还原文章（确认安全）→ 生成新密钥 → `encrypt` 重新加密 → 同步更新 GitHub Secret；或直接用 `--force` 前确认已了解影响 |
| 文章被加密后 Git 历史仍有明文 | 历史提交不会自动改写 | 如需彻底清除，使用新的空白仓库，或使用 `git filter-repo` 重写历史并强制推送（需用户明确同意） |
| 在线后台图片不显示 | 私有仓库无法访问 `raw.githubusercontent.com` 缩略图 | 使用本地后台管理图片；在线后台弹窗可通过 GitHub API 读取 |
| 在线后台提示需要文章密钥 | 加密文章/草稿的引用统计与内容读取需要解密 | 在顶部「文章密钥」输入与 `.blog-key` 相同的 Base64 |
| 本地后台端口冲突 | 5001 被占用 | `$env:ADMIN_PORT="5002"; npm run admin` |
| 缩略图 404 / 样式丢失 | `_config.yml` 的 `root` 与仓库类型不匹配 | 根仓库 `root: /`；项目仓库 `root: /仓库名/` |

---

## 6. 安全与合规提醒

- 本模板的文章正文加密用于**提高公开仓库中正文被随手读取的门槛**，不能替代真正的访问控制；公开博客页面仍然展示明文 HTML。
- 图片、front-matter（标题、日期、分类、标签）、文件名、提交记录和仓库元数据默认公开。
- 不要把密码、Token、密钥、私钥、身份证件、私人照片等敏感内容放进文章、图片、截图、提交信息或 Git 历史。
- 如果要把本项目作为公开资源再次分享：使用脱敏流程，保留第三方开源许可，不包含任何个人数据、密钥、旧 Git 历史或生成产物。
