# AGENTS.md — Qwen3.5-0.8B 2048 训练套件 AI/Agent 操作手册

> 本文件专为 AI / Agent 阅读设计：所有路径、命令、参数、指标与约束均为确定性事实，可按顺序直接执行。
> 根目录：本套件所在目录（下称 `ROOT`；Windows 10/11，PowerShell，Python 3.12，NVIDIA GPU 建议 ≥10GB VRAM）。
> 本套件自包含；不要修改或删除 `ROOT` 之外的文件。

## 0. 快速事实

| 键 | 值 |
|---|---|
| `ROOT` | 本套件所在目录（执行命令时的当前工作目录） |
| 所有命令工作目录 | `ROOT`（本文件所在目录） |
| Python 入口 | `.\run.ps1 <script> [args]`（使用 `ROOT\.venv\Scripts\python.exe`，自动设置 `PYTHONPATH=src`） |
| 底座模型目录 | `ROOT\models\base\Qwen3.5-0.8B`（当前仅含配置/分词器，**缺权重**） |
| 底座权重下载 | `huggingface-cli download Qwen/Qwen3.5-0.8B --local-dir models\base\Qwen3.5-0.8B` |
| 底座权重校验文件 | `models\base\Qwen3.5-0.8B\model.safetensors-00001-of-00001.safetensors`（1,746,942,600 字节） |
| 最佳配方 | SFT Step 1 → Step 2 → Step 3 → GRPO 50 轮 |
| 最佳纯模型成绩 | 10 局 **8190.4 分 / 601.6 最大块**；20 局 **7517.2 分 / 563.2 最大块**；到 1024 25%–30%，到 2048 0% |
| Hybrid 成绩 | 10 局 12699.2 分 / 947.2 最大块；70% 到 1024，10% 到 2048 |
| 训练产物根 | `ROOT\outputs\checkpoints\`（自动创建） |
| 评估方式 | 固定种子 10000+，默认最多 5000 步，合法动作掩码，非法率目标 0% |

## 1. Agent 决策树

```text
用户要求？
├─ 只想体验/评估已有模型
│   → 见 §2.0（下载底座 + 从发布包/Release 复制最佳权重）
│   → 运行 §5 评估命令
├─ 想训练自己的模型
│   → 执行 §2 环境 + 底座下载
│   → 严格按 §3 四步执行（不要跳步）
│   → 按 §4 断言产物与指标
└─ 想改数据/改算法
    → 先读 §4 数据构造与 §6 奖励/算法实现
    → 修改后必须用 §5 固定种子评估对比基线
```

## 2. 环境准备（一次性）

### 2.0 推理/训练环境

```powershell
cd <ROOT>
python -m venv .venv
.\.venv\Scripts\activate
pip install --index-url https://download.pytorch.org/whl/cu128 torch torchvision
pip install -r requirements.txt
```

### 2.1 下载底座权重（训练与 adapter 加载必需）

```powershell
pip install huggingface_hub
huggingface-cli download Qwen/Qwen3.5-0.8B --local-dir models\base\Qwen3.5-0.8B
```

**检查点**：确认 `models\base\Qwen3.5-0.8B\model.safetensors-00001-of-00001.safetensors` 存在且约 1.75 GB。

### 2.2 可选：获取作者已训练的最佳权重（仅对照/直接推理）

从发布包或对应 GitHub Release 获取权重（可选）：

| 权重 | 复制/放置路径 |
|---|---|
| `deployed\Qwen3.5-0.8B-2048-Best\*`（完整合并模型，1.63 GiB） | `models\deployed\Qwen3.5-0.8B-2048-Best\` |
| `adapters\sft_more_4ep\*` | `models\adapters\sft_more_4ep\` |
| `adapters\grpo_more_best\*` | `models\adapters\grpo_more_best\` |

### 2.3 环境自检

```powershell
.\run.ps1 scripts\tools\check_env.py
```

**必须看到**：Python 3.12.x、torch 2.11.0+cu128、CUDA available True、unsloth 可导入、动作 token 映射 U=52/D=35/L=43/R=49、规则引擎正常。

## 3. 训练流程（最佳配方，四步顺序执行）

### Step 1 — SFT：28k 均衡数据 2 epochs

```powershell
.\run.ps1 scripts\train\train_sft.py --config configs\sft\01_sft_28k_2ep.yaml
```

| 项 | 值 |
|---|---|
| 输入数据 | `data\datasets\sft_28k_d2_40_balanced\train.jsonl` |
| 输出 adapter | `outputs\checkpoints\sft\sft_28k_2ep\` |
| 预期日志 | `outputs\checkpoints\sft\sft_28k_2ep\sft_metrics.jsonl`、`sft_summary.json` |
| 参考步数 / 耗时 | 约 3,307 optimizer steps / 约 40.6 分钟（RTX 3080 10GB） |
| 预期指标 | `action_acc ≈ 0.707`，`final_eval_loss ≈ 0.337`，固定种子 5 局 ≈ 4628 分 / 332.8 最大块 |

### Step 2 — SFT 续训：28k 第 3 epoch（lr 1e-4）

```powershell
.\run.ps1 scripts\train\train_sft.py --config configs\sft\02_sft_28k_3ep_resume.yaml
```

| 项 | 值 |
|---|---|
| 依赖 | Step 1 输出 `outputs\checkpoints\sft\sft_28k_2ep` |
| 输出 adapter | `outputs\checkpoints\sft\sft_28k_3ep\` |
| 参考步数 / 耗时 | 1,654 steps / 约 20.7 分钟 |
| 预期指标 | `action_acc ≈ 0.7227`，`final_eval_loss ≈ 0.3097`，5 局 ≈ 5413.6 / 409.6 |

### Step 3 — SFT 续训：42k 扩展集 1 epoch（lr 5e-5）→ 最佳 SFT

```powershell
.\run.ps1 scripts\train\train_sft.py --config configs\sft\03_sft_42k_resume.yaml
```

| 项 | 值 |
|---|---|
| 依赖 | Step 2 输出 `outputs\checkpoints\sft\sft_28k_3ep` |
| 输入数据 | `data\datasets\sft_42k_more\train.jsonl` |
| 输出 adapter | `outputs\checkpoints\sft\sft_more_4ep\`（**最佳 SFT，GRPO 起点**） |
| 参考步数 / 耗时 | 2,526 steps / 约 31.2 分钟；train 40,403 / eval 1,249 |
| 预期指标 | `action_acc ≈ 0.6816`，`final_eval_loss ≈ 0.3670`，loss 0.423→0.352；10 局 ≈ 5845.6 / 460.8 |

### Step 4 — GRPO 强化学习：50 轮 → 最佳纯模型

```powershell
.\run.ps1 scripts\train\train_grpo.py --config configs\grpo\grpo_best_recipe.yaml
```

| 项 | 值 |
|---|---|
| 依赖 | Step 3 输出 `outputs\checkpoints\sft\sft_more_4ep` |
| 输出目录 | `outputs\checkpoints\grpo\grpo_best\`（含 `best\`、`last\`、`checkpoint-50\`、`logs\metrics.csv`、`logs\episodes.jsonl`） |
| 训练量 | 50 iterations × 16 episodes = 800 episodes；每条约 25 秒，总计约 20.8 分钟 |
| 预期过程指标 | KL 均值 ≈ 0.0035（max 0.0075）；`clip_frac = 0`；grad_norm 均值 ≈ 0.29；entropy 0.63→0.54；非法率 0% |
| 内部第 50 轮评估（5 局） | ≈ 9392 分 / 563.2 最大块 |
| 最终评估（10 局 / 20 局） | **8190.4 / 601.6**（30% 到 1024）；**7517.2 / 563.2**（25% 到 1024） |

**硬停止规则**：不要超过 50 轮；继续第 2 轮 GRPO 在原项目退化到 5526/384。训练完使用 `best\`，不要用 `last\`。

## 4. 数据与格式

### 4.1 当前保留的数据文件

| 路径 | 内容 | 用途 |
|---|---|---|
| `data\datasets\sft_28k_d2_40_balanced\` | 28,000 条（train 27,268 / val 732；7 桶×4,000） | SFT Step 1–2 |
| `data\datasets\sft_42k_more\` | 42,000 条（train 41,652 / val 348；7 桶×6,000） | SFT Step 3 + GRPO buffer |
| `data\buffers\late_512plus.jsonl` | 14,320 条 512+ 中后盘状态 | 历史实验起点（最佳配方不用） |
| `data\raw\d2\*`、`data\raw\dagger\*` | 原始教师轨迹（d2 + DAgger，约 150 MB） | 可重建数据集 |

每数据集含 `train.jsonl`、`val.jsonl`、`stats.json`，按整局 game 切分避免泄漏。

### 4.2 单条 JSONL 记录

```json
{
  "game_id": "expectimax-d2:10004",
  "seed": 10004,
  "step": 1549,
  "board": "3 1 0 0 2 5 0 1 3 8 4 0 11 10 3 1",
  "score": 31100,
  "legal": "UDLR",
  "action": "D",
  "action_legal": true,
  "teacher_model": "expectimax-d2",
  "final_max_tile": 2048
}
```

- `board`：16 个空格分隔的 **log2 指数**（`0=空, 1=2, 2=4, …, 10=1024, 11=2048, 12=4096`）。
- `action`：合法单字符 `U/D/L/R`。

### 4.3 数据构造管线

```text
expectimax d2 teacher (depth=2, sample_cells=3/4)
  → scripts\data\generate_sft.py（生成 raw states.jsonl）
  → scripts\data\prepare_sft.py：
      过滤非法动作 / final_tile<256 / 过挤棋盘
      → 按棋盘去重（保留终局最大块更高者）
      → 单动作占比 ≤ 55%
      → 7 桶步数均衡（0-25 / 25-50 / 50-100 / 100-200 / 200-400 / 400-800 / 800+）
      → 按 game 切 train/val
  → data\datasets\...\train.jsonl / val.jsonl
```

关键约束：不做阶段均衡时动作准确率可达 0.646，但开局 139 步即死；均衡是活过 256/512 的必要条件。

### 4.4 提示词与动作协议

System prompt（与训练完全一致）：

```text
2048. Cell = log2(tile): 0 empty, 1=2, 2=4, 3=8, 10=1024, 11=2048, 12=4096. Slide all tiles U/D/L/R; equal tiles merge once. Reply one letter.
```

User template（约 140 token，固定 pad 到 160）：

```text
Board:
0 0 0 2
0 1 0 0
0 0 0 0
0 0 0 0
Legal: U D L R
Move 0  Score 0
```

- 动作固定单 token：`U=52, D=35, L=43, R=49`。
- 推理 `max_new_tokens=1`、`temperature=0`；`ActionMask` 将 logits 限制在合法动作。

## 5. 评估与验收

### 5.1 公理（任何 Agent 必须遵循）

- 所有比较必须使用固定种子 `10000+`、同一 `--max-steps`（默认 5000）、合法动作约束开启。
- 训练产物是 LoRA adapter 目录，可直接作为 `--model` 传给评估脚本。
- 报告结果必须同时给出：局数、平均分、最大块均值、到 512/1024/2048 比例、非法率。

### 5.2 命令

```powershell
# 纯模型 20 局评估（训练完成后）
.\run.ps1 scripts\eval\evaluate.py --model outputs\checkpoints\grpo\grpo_best\best --games 20

# 10 局快速验证
.\run.ps1 scripts\eval\evaluate.py --model outputs\checkpoints\grpo\grpo_best\best --games 10

# Hybrid（模型置信度 >=0.55 用模型，否则 expectimax d2）
.\run.ps1 scripts\eval\evaluate.py --agent hybrid --model outputs\checkpoints\grpo\grpo_best\best `
  --depth 2 --hybrid-threshold 0.55 --games 10

# 基线对照
.\run.ps1 scripts\eval\baselines.py --games 3 --expectimax-depth 2

# 终端观战
.\run.ps1 scripts\eval\play.py --model outputs\checkpoints\grpo\grpo_best\best --delay 0.2
```

### 5.3 验收阈值（固定种子 10000+）

| 对象 | 局数 | 平均分 | 最大块均值 | 到 1024 | 到 2048 |
|---|---:|---:|---:|---:|---:|
| 最佳 SFT `sft_more_4ep` | 10 | 5845.6 | 460.8 | 10% | 0% |
| **最佳纯模型 10 局** | 10 | **8190.4** | **601.6** | **30%** | 0% |
| **最佳纯模型 20 局** | 20 | **7517.2** | **563.2** | **25%** | 0% |
| Hybrid 10 局 | 10 | 12699.2 | 947.2 | 70% | 10% |
| random 基线 | 3 | 1241.3 | 149.3 | 0% | 0% |
| greedy 基线 | 3 | 8357.3 | 682.7 | 33% | 0% |
| expectimax d2 教师 | 3 | 25664 | 1706.7 | 100% | 67% |

- 若结果低于阈值：先检查底座权重路径、config 依赖链、是否用 best 而非 last、是否固定种子。
- 纯模型允许方差（10 局 std ≈ 3416，20 局 std ≈ 3649）；不要用单局结果断言能力。

## 6. 完整超参数（机读摘要）

```yaml
# ===== SFT (Step 1/2/3 相同基础配置) =====
base_model: models/base/Qwen3.5-0.8B
lora: {r: 32, alpha: 64, dropout: 0.0}
precision: bf16            # load_in_4bit=false
max_seq_length: 160
batch_size: 4
grad_accum: 4
weight_decay: 0.01
warmup_ratio: 0.03
augment: false
eval_ratio: 0.03
accuracy_every: 50
accuracy_probes: 512
save_steps: 200
seed: 3407
UNSLOTH_RETURN_LOGITS: "1" # 必须
sft_stages:
  - {config: configs/sft/01_sft_28k_2ep.yaml, params: {lr: 2.0e-4, epochs: 2.0, data: sft_28k_d2_40_balanced}}
  - {config: configs/sft/02_sft_28k_3ep_resume.yaml, params: {lr: 1.0e-4, epochs: 1.0, init_adapter: outputs/checkpoints/sft/sft_28k_2ep, data: sft_28k_d2_40_balanced}}
  - {config: configs/sft/03_sft_42k_resume.yaml, params: {lr: 5.0e-5, epochs: 1.0, init_adapter: outputs/checkpoints/sft/sft_28k_3ep, data: sft_42k_more}}
loss: 只对 action token + EOS 计算；prompt labels = -100

# ===== GRPO (configs/grpo/grpo_best_recipe.yaml) =====
grpo:
  model_name: models/base/Qwen3.5-0.8B
  sft_adapter: outputs/checkpoints/sft/sft_more_4ep
  out_dir: outputs/checkpoints/grpo/grpo_best
  buffer_path: data/datasets/sft_42k_more/train.jsonl
  group_size: 8
  prompts_per_iter: 2           # 16 episodes/iter; 32 OOM on 10GB
  horizon: 32
  fresh_start_ratio: 0.35       # 35% fresh board + 65% replay buffer
  buffer_size: 50000
  max_seq_length: 160
  gamma: 0.99
  score_weight: 0.01
  potential_weight: 0.5
  illegal_penalty: 0.5
  terminal_weight: 1.0
  win_bonus: 2.0
  truncation_bootstrap: 0.5
  learning_rate: 1.0e-6         # never 3e-5 (KL>10 in one step)
  num_iterations: 50
  ppo_epochs: 1
  micro_batch_size: 16
  clip_eps: 0.2
  kl_coef: 0.01
  max_grad_norm: 1.0
  entropy_coef: 0.0
  temperature: 1.0
  advantage_mode: step          # return-to-go, per-timestep group normalization
  eval_every: 50
  eval_games: 5
  eval_max_steps: 3000
  save_every: 50
  log_every: 1
  seed: 3407
```

实现位置：`src\game2048\training\sft.py`、`src\game2048\training\grpo.py`、`src\game2048\heuristics.py`、`src\game2048\agents\hybrid.py`、`scripts\train\train_sft.py`、`scripts\train\train_grpo.py`。

## 7. 奖励与 GRPO 算法（实现级伪代码）

```text
# 每一步 reward（src/game2048/training/grpo.py::collect_rollouts）
r_score     = 0.01 * gained                     # 本步合并得分
r_potential = 0.5 * (0.99 * Phi(s') - Phi(s))   # potential-based shaping
r_illegal   = -0.5 if illegal else 0
if natural_game_over:
    r_terminal = 1.0 * (best_tile / 2048)
    if best_tile >= 2048: r_terminal += 2.0
elif t == horizon-1 or done:
    r_terminal = 0.5 * Phi(s')                  # truncation bootstrap
r = r_score + r_potential + r_illegal + r_terminal

# Phi（src/game2048/heuristics.py::potential）
Phi(s) = 0.6*log(1+empties) + 0.12*monotonicity + 0.02*smoothness
       + 0.15*corner_bonus/11 + 0.35*log2(max_tile)

# 优势（advantage_mode=step）
G_t = sum_{k=t..T-1} gamma^(k-t) * r_k
A_t = (G_t - group_mean(group, t)) / max(group_std(group, t), 1e-4)

# 更新
ratio = exp(logpi_new - logpi_old)
L_policy = -mean(min(ratio*A, clip(ratio, 0.8, 1.2)*A))
KL = mean(exp(logpi_ref - logpi_new) - (logpi_ref - logpi_new) - 1)   # k3
loss = L_policy + 0.01 * KL
```

- 组：同一开局状态 + 不同随机种子生成 8 条 rollout。
- 起点：每轮 2 个 prompt，35% 空棋盘，65% 从 `buffer_path` 采样；rollout 中每 4 步回填满足 `8<=steps<=600 且空格>=3` 的状态进 buffer。
- `pi_ref` = 起始 SFT adapter 副本；`old` logprob 用第一次更新前向结果冻结，规避 bf16/FLA 数值偏差。
- 势函数塑形 `F(s,s')=γΦ(s')−Φ(s)` 不改变最优策略。
- 监控字段与告警见 `src/game2048/training/monitor.py`：`KL_HIGH`、`GRAD_HIGH`、`ENTROPY_COLLAPSE`、`ILLEGAL_HIGH`、`RETURN_DROP`、`REWARD_HACKING?`。

## 8. 文件地图

| 路径 | 作用 |
|---|---|
| `README.md` | 人类可读训练指南（环境/流程/参数/排错） |
| `AGENTS.md` | 本文件：AI/Agent 操作手册 |
| `configs/sft/01..03*.yaml` | 最佳配方 SFT 配置 |
| `configs/grpo/grpo_best_recipe.yaml` | 最佳配方 GRPO 配置 |
| `src/game2048/engine.py` | 2048 规则引擎（唯一真相） |
| `src/game2048/encoding.py` | log2 棋盘编码、提示词、动作解析 |
| `src/game2048/heuristics.py` | 势函数 `potential`、启发式评估 |
| `src/game2048/agents/` | `LocalLLMAgent`、`GreedyAgent`、`ExpectimaxAgent`、`HybridAgent`、`RandomAgent` |
| `src/game2048/training/sft.py` | 手写 Unsloth SFT 循环 |
| `src/game2048/training/grpo.py` | 自研无状态 GRPO（rollout/advantage/update） |
| `src/game2048/training/monitor.py` | 训练指标与告警 |
| `scripts/data/prepare_sft.py` | 过滤/去重/动作上限/7 桶均衡/按 game 切分 |
| `scripts/data/generate_sft.py` | expectimax 教师数据生成 |
| `scripts/train/train_sft.py` | SFT 入口（支持 `--init-adapter` 续训） |
| `scripts/train/train_grpo.py` | GRPO 入口 |
| `scripts/eval/evaluate.py` | 固定种子评估（llm/hybrid/greedy/expectimax/random） |
| `scripts/tools/check_env.py` | 环境与模型自检 |
| `data/datasets/sft_28k_d2_40_balanced/` | Step 1–2 数据 |
| `data/datasets/sft_42k_more/` | Step 3 + GRPO buffer |
| `data/raw/` | 原始教师轨迹 |
| `models/base/Qwen3.5-0.8B/` | 底座配置/分词器（权重需下载） |
| `records/grpo/grpo_more/` | 原始最佳 GRPO 完整日志（`metrics.csv`、`episodes.jsonl`、`eval_it50.json`） |
| `records/sft/` | 关键 SFT 阶段（`sft_balanced`、`2ep`、`3ep`、`sft_more_4ep`）汇总与日志 |
| `records/eval/` | 全部历史实验固定种子评估记录 |
| `docs/BEST_MODEL_DOSSIER.md` | 最佳模型完整技术档案（架构/参数/奖励/成绩/文件 SHA256） |
| `docs/MODELS.md` | 全 checkpoint 超参与实验结论 |
| `TECHNICAL.md` | 原项目技术路线与负结果记录 |

## 9. Agent 约束与禁忌

1. **不要修改/删除** `ROOT` 之外的文件；只在 `ROOT` 内工作（除非用户明确授权）。
2. **不要跳过 SFT 直接 GRPO**；`grpo_best_recipe.yaml` 依赖 `outputs/checkpoints/sft/sft_more_4ep`。
3. **不要改学习率到 1e-5 以上**做 GRPO；3e-5 会导致一步 KL>10。
4. **不要把 `prompts_per_iter` 调到 4 以上**在 10GB 显存机器上；会 OOM / WDDM 换页。
5. **不要用 last 替代 best**；GRPO 超过 50 轮会退化。
6. **不要用未固定种子的评估**下结论；始终 `--games >= 10`（正式报告 20）并记录 seeds 10000+。
7. **不要只根据动作准确率选 checkpoint**；`sft_balanced_3ep` 准确率 0.7227 高于 `sft_more_4ep` 的 0.6816，但实战 5413.6 低于 5845.6。
8. **不要改 `max_seq_length=160`**（固定 pad 防 Unsloth 重编译）；不要关闭 `UNSLOTH_RETURN_LOGITS=1`。
9. **不要用 HF Trainer 替换 SFT 手写循环**（原项目 Trainer 路径梯度 1e4–1e5 发散）。
10. **不要上传/推送任何内容**，除非用户明确要求。
11. Windows 优先；Linux 下需自行设置 `PYTHONPATH=src` 并验证 Unsloth/FLA 可用性。
12. `records/eval/` 与 `docs/MODELS.md` 包含历史负结果实验记录，仅作参考，不代表当前套件包含其数据集或权重。

## 10. 故障排查对照表

| 症状 | 原因 | 处理 |
|---|---|---|
| 找不到底座权重 | 未执行 §2.1 | 下载 `Qwen/Qwen3.5-0.8B` 到 `models\base\Qwen3.5-0.8B` |
| `.venv` 缺失 / run.ps1 失败 | 未创建 venv | 按 §2.0 创建 `.venv` |
| CUDA 不可用 | 装了 CPU 版 torch | 用 `--index-url https://download.pytorch.org/whl/cu128` 重装 |
| SFT loss 不降/NaN | 关闭了 raw logits 或用了 Trainer | 保持 `UNSLOTH_RETURN_LOGITS=1` + 手写循环 |
| GRPO KL 爆炸 | lr 过大 | 使用 1e-6；resume 时不要覆盖成 1e-5 |
| 显存不足 | 并发 rollout 太多 | `prompts_per_iter: 2`；10GB 卡不要超 |
| 训练后开局崩 | 数据未阶段均衡/只练中后盘 | 用均衡数据集；保持 `fresh_start_ratio=0.35` |
| 评估分数波动大 | 样本小、方差大 | 用 20 局固定种子；报告分布而非单局 |
| `causal_conv1d` 不可用 | Windows 无该内核 | FLA 走 PyTorch fallback，正常 |
| adapter 加载失败 | 底座目录结构不符 | 确认 `models\base\Qwen3.5-0.8B` 路径和 `adapter_config.json` 一致 |

## 11. 最小验证命令序列

```powershell
cd <ROOT>
python -m venv .venv
.\.venv\Scripts\activate
pip install --index-url https://download.pytorch.org/whl/cu128 torch torchvision
pip install -r requirements.txt
huggingface-cli download Qwen/Qwen3.5-0.8B --local-dir models\base\Qwen3.5-0.8B
.\run.ps1 scripts\tools\check_env.py
.\.venv\Scripts\python.exe -m pytest
```

全部通过后即可按 §3 执行训练，按 §5 验收。
