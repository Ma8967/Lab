# 模型与训练参数总清单

> 生成时间：2026-10-25。所有评估均为固定种子（默认 seeds 10000+），非法率 0%。

## 1. 部署用模型（推荐）

| 名称 | 路径 | 类型 | 大小 | 说明 |
|---|---|---|---:|---|
| **纯净官方模型** | `models/official/Qwen3.5-0.8B-Pure` | 完整模型（bf16） | 1.65 GB | 官方 `Qwen/Qwen3.5-0.8B`，未做任何本项目的训练；用于对照组 |
| **2048 最佳模型（合并）** | `models/deployed/Qwen3.5-0.8B-2048-Best` | 完整模型（bf16） | 1.61 GB | 由 `outputs/checkpoints/grpo/grpo_more/best` 合并 LoRA 得到；用于 Unsloth 客户端/服务端 |
| 最佳 LoRA adapter | `outputs/checkpoints/grpo/grpo_more/best` | LoRA（r=32） | — | 未合并，供继续训练/调试 |
| 训练底座（Unsloth 镜像） | `models/base/Qwen3.5-0.8B` | 完整模型（bf16） | — | 训练时使用的基座；adapter 的 `base_model_name_or_path` 指向它 |

两个完整模型均已实测可由 `scripts/gui/model_server.py` 加载并返回动作；合并模型与纯净模型使用同一套 tokenizer / chat template。

**最佳纯模型成绩（10 局，seeds 10000-10009）**

| Score | 最大块 | 到 256 | 到 512 | 到 1024 | 到 2048 |
|---:|---:|---:|---:|---:|---:|
| **8190**（10 局） | **602** | 90% | **80%** | **30%** | 0% |
| **7517**（20 局复测） | **563** | 90% | **75%** | **25%** | 0% |

20 局复测（seeds 10000-10019）：**75% 到 512、25% 到 1024**。10 局的 8190/30% 偏乐观；更广泛的实盘分布约为 **512:256:128 = 6:3:1**，1024 为偶发尾部。512 是主峰但不是稳定能力，2048 纯模型仍未达成；整体仍明显优于默认模型（默认基本停在 128）。

Hybrid（模型 + d2 搜索）是目前的 2048 路径：

| 评估 | Score | 最大块 | 到 1024 | 到 2048 |
|---|---:|---:|---:|---:|
| 旧 hybrid（`outputs/checkpoints/grpo/grpo_dagger/last`，5 局） | 13603 | 1024 | 60% | 20%（单局最高 32116） |
| **新 hybrid（`outputs/checkpoints/grpo/grpo_more/best`，10 局）** | **12699** | **947** | **70%** | **10%** |

新 hybrid 10 局分布：100% 到 256、90% 到 512、**70% 到 1024、10% 到 2048**。这已经达到“稳定 1024”，但 2048 仍不是稳定项。

## 2. 所有训练 checkpoint

| 路径 | 类型 | 数据 | 训练 | 动作准确率 | Eval loss | 实战（固定种子） | 结论 |
|---|---|---|---|---:|---:|---|---|
| `outputs/checkpoints/sft/sft_v4` | SFT r16 | d1 3.6k | 100 步 | ~0.55 | — | — | 早期实验 |
| `outputs/checkpoints/sft/sft_v5` | SFT r16 | d1 3.6k | 1 ep | 0.592 | 0.394 | 1822 / 128 | 早期基线 |
| `outputs/checkpoints/sft/sft_d2` | SFT r16 | d2 10k | 1 ep | 0.537 | 0.464 | 3026 / 256 | 10k 数据基线 |
| `outputs/checkpoints/sft/sft_d2_aug` | SFT r16 | d2 10k + 8 重增广 | 1 ep | 0.545 | 0.473 | 2746 / 192 | 增广 1ep 欠拟合 |
| `outputs/checkpoints/sft/sft_50k_unbalanced_rejected` | SFT r32 | d2 54k 未均衡 | 1 ep | **0.6465** | 0.412 | 139 步 / 0% 到 256 | **反例：中后盘过拟合，开局崩** |
| `outputs/checkpoints/sft/sft_balanced` | SFT r32 | d2 28k 7×4k 均衡 | 1 ep | 0.6016 | 0.413 | 3648 / 320 | 阶段均衡修复开局 |
| `outputs/checkpoints/sft/sft_balanced_2ep` | SFT r32 | 同上 | 2 ep | **0.707** | 0.337 | 4628 / 332 | 2ep 准确率跳升 |
| `outputs/checkpoints/sft/sft_balanced_3ep` | SFT r32 | 同上 | 3 ep（续训 1ep, lr 1e-4） | **0.7227** | **0.310** | 5413 / 410（40% 512、20% 1024） | 3ep 最佳 SFT |
| `outputs/checkpoints/sft/sft_dagger_26pct_rejected` | SFT r32 | 28k 含 26% DAgger | 1 ep | 0.576 | 0.448 | 3396 / 307 | DAgger 混入无净收益 |
| `outputs/checkpoints/sft/sft_dagger_r2_rejected` | SFT r32 | 28k 含 26% DAgger r2 | 1 ep | 0.504 | 0.492 | 2807 / 230 | **负收益** |
| `outputs/checkpoints/sft/sft_dagger_r2_cap20` | SFT r32 | 28k，DAgger 限流 20% | 1 ep | 0.570 | 0.469 | 4132 / 307 | 止损，但仍不如 GRPO |
| `outputs/checkpoints/sft/sft_more_4ep` | SFT r32 | 13.9 万→42k（7×6k） | 续训 1 ep, lr 5e-5 | 0.6816 | 0.367 | **5846 / 461（70% 512、10% 1024）** | **最佳 SFT 底座** |
| `outputs/checkpoints/grpo/grpo_v5` | GRPO | — | 2 轮 | — | — | — | 链路冒烟 |
| `outputs/checkpoints/grpo/grpo_dagger` | GRPO | 从 `sft_dagger` | 48 轮（早停） | — | — | 4846 / 435（40% 512、20% 1024） | 早期最佳 |
| `outputs/checkpoints/grpo/grpo_2ep/best` | GRPO | 从 `sft_balanced_2ep` | 50 轮 | — | — | 5378 / 435（80% 512、0% 1024） | 512 为主 |
| `outputs/checkpoints/grpo/grpo_3ep/best` | GRPO | 从 `sft_balanced_3ep` | 50 轮 | — | — | 4862 / 384（15 局：53% 512、6.7% 1024） | 512 为主 |
| `outputs/checkpoints/grpo/grpo_h128_rejected/best` | GRPO | 从 `grpo_dagger/last` | 50 轮，horizon 128 | — | — | 4213 / 282 | **负收益：视距 128 太短/退化** |
| `outputs/checkpoints/grpo/grpo_curriculum_h64_rejected/last` | GRPO | 从 `grpo_dagger/last` | 20 轮，horizon 64 | — | — | 3412 / 320 | **负收益** |
| **`outputs/checkpoints/grpo/grpo_more/best`** | GRPO | 从 `sft_more_4ep` | 50 轮，horizon 32 | — | — | **8190 / 602（80% 512、30% 1024）** | **最终最佳纯模型** |
| `outputs/checkpoints/grpo/grpo_more/last` | GRPO | 同上 | 第 50 轮 | — | — | 略低于 best | 保留，不推荐 |
| `outputs/checkpoints/grpo/grpo_more2_rejected/*` | GRPO | 从 `grpo_more/best` | 再 50 轮 | — | — | 内部 5526 / 384 | **负收益：继续训练退化，不要用** |

### 2.1 2026-10-25 继续训练实验（均未超过 `grpo_more/best`）

| 实验 | 设置 | 结果（10 局，seeds 10000+） | 结论 |
|---|---|---|---|
| SFT 5ep | 旧 42k，从 4ep 续训 1 ep，lr 5e-5 | **4966 / 371**，512 40%，1024 10% | 动作准确率 0.689，但实战退化；**拒绝** |
| GRPO late | 14,320 条 512+ 中后盘起点，fresh 0.25，50 轮 | **6710 / 486**，512 70%，1024 10% | 中后盘起点损害开局；**拒绝** |
| GRPO polish | 从 best 出发，20 轮，fresh 0.5，lr 5e-7，KL 0.02 | **7735 / 614**，512 80%，1024 30% | 最好 checkpoint 为 iter10；不优于 8190；**拒绝** |
| r=64 SFT | merged best + 新 r64，旧 42k，lr 2e-5 | 中止于 step 750：acc 0.668，熵 0.43 | 只在拟合标签，**拒绝** |
| r=64 GRPO | merged best + 零初始化 r64，20 轮，KL 0.01 | iter10 **6030 / 486** | 策略漂移；**拒绝** |
| Model soup | `grpo_more/best` 0.65 + `grpo_polish/best` 0.35 | **5148 / 397**，1024 10% | 权重平均不成立；**拒绝** |
| 新数据 SFT | 200 新局 → 56k 均衡，从 4ep 续训 | 中止于 step 950：acc 0.625 | 新数据更难，续训退化；**拒绝** |
| 新数据 GRPO | 56k buffer，50 轮，其余同最佳配方 | 5 局 **5243 / 410**，1024 0% | 新均衡集 2048/4096 起点过多；**拒绝** |

**结论**：纯 Qwen3.5-0.8B + r=32 在当前配方下已接近平台。最佳仍是 `outputs/checkpoints/grpo/grpo_more/best`（10 局 8190/602，20 局复测 **7517/563，75% 512、25% 1024、0% 2048**）。进一步 GRPO/SFT/容量/数据量尝试都会破坏已有策略。要稳定 1024/2048，现实路径是 **Hybrid（模型 + d2 搜索）**，或换更大模型 / 更强教师后重做 SFT。

新数据仍保留，供后续实验：

| 资产 | 规模 | 说明 |
|---|---|---|
| `data/raw/d2/d2_extra_01..08` | 200 局 / 262,274 状态 | 8 进程并行生成，d2 教师 |
| `data/datasets/sft_56k_extra` | **56,000**（301 局） | 7 阶段 × 8,000；2048 局 29,998 条、4096 局 4,933 条 |
| `configs/sft/sft_r64_from_best.yaml` | — | r=64 容量实验配置 |
| `configs/grpo/grpo_polish.yaml` | — | 混合 polish 配置 |
| `configs/grpo/grpo_r64.yaml` | — | r=64 GRPO 配置 |
| `scripts/data/make_late_buffer.py` | — | 从 SFT 数据筛 512+ 中后盘起点 |
| `scripts/tools/soup_adapters.py` | — | LoRA 权重平均 |

## 3. 超参数

### SFT
| 参数 | 值 |
|---|---|
| 基座 | `models/base/Qwen3.5-0.8B`（Unsloth mirror，bf16） |
| LoRA | r=32，alpha=64，dropout=0（早期 r=16/alpha=32） |
| 序列长度 | 160（固定 pad；改动会触发 Unsloth 重编译） |
| Batch | 4 × grad_accum 4（早期 8×2；8 会顶满 10GB 换页） |
| 学习率 | 2e-4（1~3 ep）；续训 1e-4 / 5e-5 |
| 调度 | cosine + 3% warmup |
| 精度 | bf16；`load_in_4bit=False` |
| 关键开关 | `UNSLOTH_RETURN_LOGITS=1`（否则 fused loss 发散） |
| 损失 | 只对动作 token + EOS 计算（prompt label=-100） |
| 增广 | 支持 8 重对称（`augment: true`）；1 epoch 下默认关闭 |
| 数据构造 | 只对动作 token + EOS 监督；prompt 140 tokens |

### GRPO
| 参数 | 值 |
|---|---|
| 策略 | 无状态（只看当前棋盘），单 token 动作 |
| 组大小 | 8（同一棋盘 8 条 rollout） |
| 每轮起点 | 2 个（16 局）；horizon 32 |
| 学习率 | **1e-6**（3e-5 会让 KL 一步冲到 10+） |
| PPO | 1 epoch，clip 0.2，KL 系数 0.01 |
| 优势 | step-wise return-to-go，组内归一化 |
| 奖励 | `0.01*合并得分 + 0.5*(γΦ(s')-Φ(s)) - 0.5*非法 + 终局最大块奖励`；γ=0.99 |
| 起点 | 35% 空棋盘 + 65% replay buffer |
| 显存 | 16 局约 4~5GB；32 局会触发 WDDM 换页 |
| 经验 | 50 轮后继续训练会退化；用 `best` 而不是 `last` |

## 4. 数据

| 数据集 | 规模 | 说明 |
|---|---|---|
| d2 教师原始 | 129 局 / **139,600 状态** | expectimax depth 2，终局含 2048/4096 |
| 均衡训练集 | **42,000**（7 阶段 × 6,000） | 0-25 / 25-50 / 50-100 / 100-200 / 200-400 / 400-800 / 800+ |
| DAgger r2 | 30 局 / 9,774 状态 | 学生 GRPO 模型 rollout + d2 标签；限流 20% |
| 动作分布 | D≈27%、R≈29%、U≈23%、L≈21% | 已做 55% 单动作上限 |

**关键教训**：原始轨迹约 95% 在中后盘；不做阶段均衡时，训练准确率很高但开局就死（139 步）。阶段均衡是让模型活过 256/512 的必要条件。

## 5. 本地部署与对比

- **对照组（默认模型）**：`models/official/Qwen3.5-0.8B-Pure`
- **实验组（2048 模型）**：`models/deployed/Qwen3.5-0.8B-2048-Best`（合并后完整模型）
- **本地服务**：`scripts/gui/model_server.py` 分别加载两者，暴露 `POST /move`
- **图形界面（推荐）**：`scripts/gui/gui_lab.py`，可导入任意本地模型、编辑统一提示词、1/2 块棋盘
- **简化界面**：`scripts/gui/gui_2048.py`，单模型进程内或双棋盘 HTTP 对比
- **提示词文件**：`prompts/2048_system_prompt.txt`、`prompts/2048_user_template.txt`

### 5.1 启动命令

**方式 A（推荐）：模型实验室，支持导入任意模型、编辑提示词、1/2 块棋盘**

Windows 快捷启动：桌面双击 **`2048 模型实验室`**（单棋盘）或 **`2048 双棋盘`**；也可双击项目目录的 `launch_2048_lab.bat` / `launch_2048_two_boards.bat`。快捷方式直接调用 `pythonw.exe`，无控制台窗口。GUI 内 `Refresh models` 可在新增模型目录后重新扫描。

```powershell
# 单棋盘，默认纯净模型
.\run.ps1 scripts\gui\gui_lab.py --autostart --delay 200

# 双棋盘，A=纯净，B=微调
.\run.ps1 scripts\gui\gui_lab.py --two --autostart --delay 200

# 任意模型 / LoRA adapter
.\run.ps1 scripts\gui\gui_lab.py --model outputs\checkpoints\grpo\grpo_more\best --autostart
```

GUI 内可直接输入模型路径、点 `Browse…` 选择目录，或从扫描出的 37 个本地模型/adapter 中选择；每块棋盘可独立选择模型或 `[Greedy]` / `[Random]`。提示词默认预填训练格式，`Edit prompt…` 可自定义（`{board}` / `{board_values}` / `{legal}` / `{steps}` / `{score}`），Apply 后立即对已加载模型生效。

**方式 B：`gui_2048.py` 单模型进程内加载（简化版）**

```powershell
# 纯净模型，单棋盘，自动开局
.\run.ps1 scripts\gui\gui_2048.py --model models\official\Qwen3.5-0.8B-Pure --autostart --delay 200

# 微调模型，单棋盘，自动开局
.\run.ps1 scripts\gui\gui_2048.py --model models\deployed\Qwen3.5-0.8B-2048-Best --autostart --delay 200
```

`--delay` 只控制画面播放节奏（毫秒/步），不影响统计里的真实 `ms/步`；不写 `--autostart` 则等模型加载完后手动点 Start。

**方式 C：两个模型各起一个 HTTP 服务，`gui_2048.py` 双棋盘对比**

```powershell
# 终端 1：纯净模型（端口 8001）
.\run.ps1 scripts\gui\model_server.py --model models\official\Qwen3.5-0.8B-Pure --port 8001

# 终端 2：微调模型（端口 8002）
.\run.ps1 scripts\gui\model_server.py --model models\deployed\Qwen3.5-0.8B-2048-Best --port 8002

# 终端 3：双棋盘 GUI
.\run.ps1 scripts\gui\gui_2048.py

# 没有 GPU/模型时看界面效果
.\run.ps1 scripts\gui\gui_2048.py --demo
```

GUI 的 `Benchmark 3 games` 用固定种子 10000+ 对两侧各跑 3 局，输出平均分、最大块、步数和 ms/步。

### 5.2 预留的 HTTP 接口

```http
POST /move
Content-Type: application/json

{"board": [0,0,0,2, 0,2,0,0, 0,0,0,0, 0,0,0,0], "score": 0, "steps": 0}
```

```json
{"action": "D", "latency_ms": 73.5, "probs": {"U":0.118,"D":0.875,"L":0.004,"R":0.003},
 "entropy": 0.406, "model": "models/deployed/Qwen3.5-0.8B-2048-Best", "backend": "model"}
```

- `board` 是 16 个**实际方块值**（0、2、4、8…），不是 log2 编码；服务端负责编码和提示词。
- 返回的 `action` 已做合法动作约束，非法动作为 `null`。
- `GET /health` 用于探活。
- 实测：首次请求约 2~3 秒（Triton/推理图编译），随后稳定 **50~90 ms/步**（RTX 3080，两个服务同时常驻）。

### 5.3 Unsloth 客户端

直接加载两个完整模型目录即可，不需要再合并 LoRA；系统提示词和用户模板见第 6 节，也可直接复制 `prompts/` 下的文件。

### 5.4 Hybrid 部署包

Hybrid = `outputs/checkpoints/grpo/grpo_more/best` 模型 + expectimax d2 搜索。搜索是代码，不能合并进权重。已打包为：

- 目录：`dist/2048-hybrid-d2-2026-10-25/`
- 压缩包：`dist/2048-hybrid-d2-2026-10-25.zip`（约 1.36 GB）
- 包内模型：`model/Qwen3.5-0.8B-2048-Best/`（合并后的完整模型）
- 启动：`run_server.ps1`（HTTP，端口 8000）或 `run_play.ps1`（终端观战）
- 重新构建：`.\run.ps1 scripts\tools\build_hybrid_package.py --zip --force`

`scripts/gui/model_server.py` 已支持：

```powershell
.\run.ps1 scripts\gui\model_server.py --backend hybrid `
  --model models\deployed\Qwen3.5-0.8B-2048-Best --port 8000 `
  --depth 2 --hybrid-threshold 0.55
```

## 6. 给模型的提示词（Unsloth 客户端）

系统提示词（原样粘贴，英文，与训练一致）：

```text
2048. Cell = log2(tile): 0 empty, 1=2, 2=4, 3=8, 10=1024, 11=2048, 12=4096. Slide all tiles U/D/L/R; equal tiles merge once. Reply one letter.
```

每轮用户消息（把棋盘替换成当前局面）：

```text
Board:
0 0 0 2
0 1 0 0
0 0 0 0
0 0 0 0
Legal: U D L R
Move 0  Score 0
```

要求：
- 只输出一个字母 `U` / `D` / `L` / `R`；
- 关闭 thinking（`enable_thinking=False`）；温度 0（或 0.1~0.2 增加多样性）；
- 如果客户端支持 logits 约束，把输出限制在四个动作 token；
- 每走一步后，用游戏引擎生成新棋盘，再发下一轮。
