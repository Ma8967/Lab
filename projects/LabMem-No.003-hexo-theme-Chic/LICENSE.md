# 许可协议 / License

本项目是一个基于 [Siricee/hexo-theme-Chic](https://github.com/Siricee/hexo-theme-Chic) 的二次制作项目，包含不同来源的代码与资源，适用**分范围许可**：

- 原主题 **hexo-theme-Chic** 及其演绎/修改部分：**CC BY-NC-SA 4.0**（署名-非商业性使用-相同方式共享 4.0 国际）
- **风穴翔** 的原创部分：**MIT License**
- 第三方组件、字体、图标与依赖：遵循各自原始许可

使用、复制、修改或分发本项目前，请阅读以下全部内容。若对本协议有疑问，请以 CC BY-NC-SA 4.0 与 MIT 的正式法律文本为准；本文件不是法律意见。

---

## 1. 原主题与二次创作说明 / Attribution and Changes

### 原作品

- 项目名称：**hexo-theme-Chic**
- 原作者：**Siricee**
- 原仓库：<https://github.com/Siricee/hexo-theme-Chic>
- 原许可：**Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**
- 许可链接：<https://creativecommons.org/licenses/by-nc-sa/4.0/>
- 法律文本：<https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode>
- 原许可文件保留在 `themes/Chic/LICENSE.md`

原许可核心要求：

- **署名（Attribution）**：必须给出适当署名、提供指向许可协议的链接，并标明是否对原作品作了修改；不得暗示原作者为你或你的使用背书。
- **非商业性使用（NonCommercial）**：不得将作品用于商业目的。
- **相同方式共享（ShareAlike）**：如果基于原作品进行修改、转换或再创作，必须以与原许可相同的 **CC BY-NC-SA 4.0** 分发贡献的作品。
- **没有附加限制（No additional restrictions）**：不得施加法律条款或技术措施限制他人行使许可允许的权利。

### 二次制作与修改声明

- 二次制作者 / 修改者：**风穴翔**（<https://github.com/Ma8967>）
- 本仓库对原主题进行了修改与扩展，包括但不限于：主题页面布局与样式调整、社交图标与图形重绘、未使用文件精简、中文与站点配置适配，以及主题之外新增的博客模板、管理后台、图片管理、文章正文加密和部署脚本。
- 原主题的修改部分属于原作品的**演绎作品（Adapted Material）**，按 CC BY-NC-SA 4.0 的 ShareAlike 要求，继续以 **CC BY-NC-SA 4.0** 分发，不改为 MIT。
- 具体修改内容以本仓库当前文件为准。

### 推荐署名文本

当你在博客、文档或项目页面中公开使用或展示本项目时，建议保留以下署名（可按需调整排版，但应保留原作者、原仓库、许可链接、修改声明和修改者信息）：

> 本项目基于 Siricee 的 [hexo-theme-Chic](https://github.com/Siricee/hexo-theme-Chic) 修改制作。  
> 原主题 © Siricee，采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) 许可。  
> 主题修改及原创部分：**风穴翔**（<https://github.com/Ma8967>）；原创部分采用 MIT 许可，详见 `LICENSE.md`。  
> 本项目已对原主题进行修改（Modified from the original theme）。

---

## 2. 许可范围对照表 / License Scope

| 范围 | 作者 / 来源 | 适用许可 |
|---|---|---|
| `themes/Chic/` 中的原主题代码、模板、样式、脚本及资源 | Siricee（原主题）及风穴翔（修改） | **CC BY-NC-SA 4.0** |
| 对 `themes/Chic/` 的修改、适配与演绎内容 | 风穴翔、Siricee 原作品 | **CC BY-NC-SA 4.0**（作为原作品演绎作品，遵守 ShareAlike） |
| `admin/` 本地管理后台 | 风穴翔 | **MIT** |
| `admin-online/` 在线管理后台（**不含** `admin-online/vendor/` 第三方文件） | 风穴翔 | **MIT** |
| `lib/`、`tools/`、`scripts/` | 风穴翔 | **MIT** |
| `README.md`、`DOCS.md`、`AGENT_SETUP.md`、`LICENSE.md` | 风穴翔 | **MIT**（许可正文本身按其许可规则使用） |
| `_config.yml`、`package.json`、`package-lock.json`、`scaffolds/`、`.github/workflows/`、示例内容与占位配置中由风穴翔原创的部分 | 风穴翔 | **MIT** |
| `admin-online/vendor/marked.umd.js` | marked 原作者 | **MIT**（上游许可） |
| `admin-online/vendor/turndown.js`、`turndown-plugin-gfm.js` | turndown 原作者 | **MIT**（上游许可） |
| Node.js 依赖（`package.json` 中列出的 Hexo、Express、js-yaml 等） | 各自原作者 | 各自上游许可；安装时随包分发 |
| 主题中的字体（如 lanting）、iconfont、代码高亮主题等第三方资源 | 各自原作者 | 各自原始许可 / 声明；如与本节冲突，以上游许可为准 |

> **重要说明（整体分发）：**  
> 风穴翔的原创部分单独适用 MIT（允许商业使用、修改与再分发，但须保留版权与许可声明）。  
> 但 `themes/Chic/` 及其演绎内容适用 **CC BY-NC-SA 4.0**，因此在**包含该主题的整体项目中**，使用者仍须遵守非商业性使用、相同方式共享与署名要求。  
> 如你只使用不包含原主题及其演绎内容的原创部分（例如单独使用 `admin/`、`admin-online/`、`lib/`、`tools/`、`scripts/` 中的风穴翔原创代码），则适用 MIT 许可。  
> MIT 不会也不应被解释为将原主题或其演绎部分重新许可为 MIT；不能以 MIT 替代 CC BY-NC-SA 4.0 对主题部分的要求。

---

## 3. 风穴翔原创部分 — MIT License

以下为风穴翔原创部分适用的 MIT 许可全文：

```text
MIT License

Copyright (c) 2026 风穴翔 (https://github.com/Ma8967)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

中文提示：MIT 许可允许免费使用、复制、修改、合并、发布、分发、再许可和/或销售软件副本，但必须在所有副本或重要部分中保留上述版权声明与许可声明；软件按“原样”提供，不附带任何明示或默示担保。

---

## 4. 原主题部分 — CC BY-NC-SA 4.0 摘要

`themes/Chic/` 及其演绎内容采用 **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**。

你可以自由地：

- **共享（Share）**：在任何媒介以任何形式复制、发行作品
- **演绎（Adapt）**：修改、转换或以原作品为基础进行创作

但必须遵守以下条件：

- **署名（Attribution）**：给出适当署名、提供许可协议链接，并标明是否修改了原作品；不得暗示原作者背书
- **非商业性使用（NonCommercial）**：不得用于商业目的
- **相同方式共享（ShareAlike）**：若修改、转换或再创作，必须以相同的 CC BY-NC-SA 4.0 许可分发你的贡献
- **没有附加限制（No additional restrictions）**：不得施加法律条款或技术措施限制他人行使许可允许的权利

声明：你不必因属于公共领域的要素或适用法律例外/限制而遵守许可；本许可不提供任何担保，且肖像权、隐私权或人格权等其他权利仍可能限制你对作品的使用。

完整法律文本以 <https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode> 为准；原主题随附的许可说明见 `themes/Chic/LICENSE.md`。

---

## 5. 第三方组件与依赖

- `admin-online/vendor/marked.umd.js`：marked，MIT License，<https://github.com/markedjs/marked>
- `admin-online/vendor/turndown.js`、`turndown-plugin-gfm.js`：Turndown 及 GFM 插件，MIT License，<https://github.com/mixmark-io/turndown>
- `package.json` 中的依赖（Hexo、hexo-renderer-*、hexo-generator-*、Express、js-yaml、marked 等）：由各自作者按各自许可提供；重新分发时请保留各依赖的许可声明
- 主题中的字体、iconfont、代码高亮主题等第三方资源：遵循文件内或原始来源的许可与署名；各自许可优先于本文件的概括说明

---

## 6. 合规使用提示

1. 保留本文件、`themes/Chic/LICENSE.md` 及第三方许可声明，不要删除署名或替换许可链接。
2. 如果修改主题并通过博客、仓库或成品分发，请：
   - 保留原作者 Siricee 与原仓库链接
   - 保留 CC BY-NC-SA 4.0 许可链接
   - 标明你已修改主题
   - 以 CC BY-NC-SA 4.0 分发你对主题的演绎部分
   - 不得将包含原主题的项目用于商业目的
3. 如果你只复用风穴翔的原创部分（不含 `themes/Chic/` 及其演绎内容），可按 MIT 许可使用，但须保留版权声明与 MIT 许可文本。
4. 本项目中的文章正文加密只用于提高仓库内容被随手读取的门槛，不等同于访问控制或法律意义上的保密；公开部署的页面仍会展示解密后的明文内容。
5. 本许可协议不构成法律意见；如有商业使用、再许可或合规疑问，请咨询专业法律人士。

---

*协议整理日期：2026-12-21*
