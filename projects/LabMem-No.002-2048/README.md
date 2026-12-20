# Qwen3.5-0.8B 2048 完整训练套件

本目录是一套**可直接落地训练**的完整套件：包含从教师生成数据、SFT 冷启动、GRPO 强化学习到固定种子评估的全部代码、数据、配置、记录与文档。目标：开发者拿到本目录和一个 Qwen3.5-0.8B 底座权重，就能训练出自己的 2048 模型。

> 原项目技术档案见 `docs/BEST_MODEL_DOSSIER.md`；完整实验记录见 `TECHNICAL.md`、`docs/MODELS.md`、`records/`。

---

## 1. 环境准备

实测环境（Windows 10 Pro，RTX 3080 10GB）：

| 组件 | 实测版本 |
|---|---|
| Python | 3.12.15 |
| PyTorch | 2.11.0+cu128 |
| Transformers | 5.5.0 |
| TRL | 1.15.0 |
| Unsloth | 2026.10.8 |
| Flash Linear Attention | 0.6.0 |
| GPU | NVIDIA RTX 3080 10GB（16 路 GRPO 约 4–5GB 显存；32 路会 WDDM 换页） |

```powershell
cd <项目根目录>

python -m venv .venv
.\.venv\Scripts\activate

# Windows 必须先装 CUDA 版 PyTorch
pip install --index-url https://download.pytorch.org/whl/cu128 torch torchvision
pip install -r requirements.txt
```

### 下载底座模型

```powershell
pip install huggingface_hub
huggingface-cli download Qwen/Qwen3.5-0.8B --local-dir models\base\Qwen3.5-0.8B
```

`models\base\Qwen3.5-0.8B\` 需出现 `model.safetensors-00001-of-00001.safetensors`（约 1.75 GB）。这是所有训练与 adapter 加载的基座路径。

检查环境：

```powershell
.\run.ps1 scripts\tools\check_env.py
```

> Linux/macOS 没有 `.venv`/`run.ps1`，可设置 `PYTHONPATH=src` 后直接用 `python scripts/...`；本项目在 Windows + CUDA 上验证。

---

## 2. 数据说明（已内置全部数据）

### 2.1 数据文件

`data/` 下已包含：

| 路径 | 规模 | 用途 |
|---|---|---|
| `data/datasets/sft_42k_more/` | 42,000（train 41,652 / val 348，129 局） | **最佳配方主训练集**：SFT 第 3 阶段 + GRPO replay buffer |
| `data/datasets/sft_28k_d2_40_balanced/` | 28,000（train 27,268 / val 732，40 局） | **最佳配方 SFT 第 1–2 阶段**（7 桶×4k 均衡） |
| `data/buffers/late_512plus.jsonl` | 14,320 条 | 512+ 中后盘起点（late/polish 实验） |
| `data/raw/d2/`、`data/raw/dagger/` | 约 150 MB 原始教师轨迹 | 可重新执行清洗/均衡生成自己的数据集 |

> 历史负结果实验数据集（DAgger、56k 扩展、未均衡反例等）已精简移除，可从 `data/raw/` 通过 `scripts/data/prepare_sft.py` 重建；对应评估记录仍保留在 `records/eval/`。

每个数据集含 `train.jsonl`、`val.jsonl`、`stats.json`。单条 SFT 记录示例：

```json
{"game_id":"expectimax-d2:10004","seed":10004,"step":1549,"board":"3 1 0 0 2 5 0 1 3 8 4 0 11 10 3 1","score":31100,"legal":"UDLR","action":"D","action_legal":true,"teacher_model":"expectimax-d2","final_max_tile":2048}
```

- `board` 为 16 个 log2 指数（空格=0，1=2，2=4，…，10=1024，11=2048）。
- `action` 为教师动作（U/D/L/R）。

### 2.2 数据是怎么造的（可完全重建）

1. **教师生成**：`scripts/data/generate_sft.py --teacher heuristic --teacher-depth 2 --games N --concurrency 1 --out data/raw/d2/xxx`（expectimax d2 纯 CPU；heuristic teacher 受 GIL 限制，建议多进程各 `--concurrency 1`）。
2. **清洗 / 阶段均衡**：
   ```powershell
   .\run.ps1 scripts\data\prepare_sft.py data\raw\d2\d2_40 data\raw\d2\d2_more_01 `
     --out data\datasets\sft_42k_more --target-per-bucket 6000
   ```
   流程：过滤非法动作 / 终局最大块 <256 / 过挤棋盘 → 按棋盘去重（保留终局更强记录）→ 单动作占比 ≤55% → 按步数 7 桶均衡（0-25 / 25-50 / 50-100 / 100-200 / 200-400 / 400-800 / 800+）→ 按整局 game 切 train/val。
3. **关键经验**：原始轨迹约 95% 集中在中后盘，不均衡时动作准确率可到 0.646 但实战 139 步就死；阶段均衡是活过 256/512 的必要条件。

---

## 3. 从零训练：最佳配方四步走

以下命令均在项目根目录（本文件夹）执行，按顺序运行。每一步的配置、日志、预期指标都与原项目最佳模型一致。

### Step 1：SFT 第一段（28k 均衡数据，2 epochs）

```powershell
.\run.ps1 scripts\train\train_sft.py --config configs\sft\01_sft_28k_2ep.yaml
```

- 输出：`outputs/checkpoints/sft/sft_28k_2ep/`
- 参考记录：约 3,307 optimizer steps，约 40.6 分钟（RTX 3080 10GB），动作准确率约 **0.707**，eval loss 约 0.337，固定种子 5 局约 **4628 分 / 332.8 最大块**。
- 关键参数：LoRA r=32 α=64 dropout=0，bf16，序列长 160，batch 4×grad_accum 4，学习率 2e-4，cosine + 3% warmup，指标损失只算动作 token + EOS。

### Step 2：SFT 续训（28k，第 3 epoch，lr 1e-4）

```powershell
.\run.ps1 scripts\train\train_sft.py --config configs\sft\02_sft_28k_3ep_resume.yaml
```

- 输出：`outputs/checkpoints/sft/sft_28k_3ep/`
- 参考记录：1,654 optimizer steps，约 20.7 分钟，动作准确率 **0.7227**（SFT 准确率最高），eval loss 0.3097，5 局约 **5413.6 / 409.6**。
- 注意：动作准确率最高不等于实战最强（下一阶段 42k 续训准确率略低但实战更好）。

### Step 3：SFT 续训（42k 扩展均衡集，lr 5e-5）→ 最佳 SFT

```powershell
.\run.ps1 scripts\train\train_sft.py --config configs\sft\03_sft_42k_resume.yaml
```

- 输出：`outputs/checkpoints/sft/sft_more_4ep/`（**最佳 SFT adapter，GRPO 的起点和 KL 参考**）
- 参考记录：40,403 train / 1,249 eval examples，2,526 steps，约 31.2 分钟；loss 0.423 → 0.352；动作准确率 **0.6816**，eval loss **0.3670**；10 局固定种子约 **5845.6 分 / 460.8 最大块**（70% 到 512，10% 到 1024）。

### Step 4：GRPO 强化学习（50 轮）

```powershell
.\run.ps1 scripts\train\train_grpo.py --config configs\grpo\grpo_best_recipe.yaml
```

- 输出：`outputs/checkpoints/grpo/grpo_best/`（`best/`、`last/`、`checkpoint-50/`、`logs/metrics.csv`、`logs/episodes.jsonl`）
- 参考记录：50 iterations，每轮 16 条 episode（group 8 × prompts 2），共 800 条；horizon 32；约 25 秒/轮、总计约 **20.8 分钟**。
- 训练过程期望：KL 均值约 0.0035（最大 0.0075）、clip_frac 0、grad_norm 均值约 0.29、entropy 约 0.63 → 0.54、非法率 0%；第 50 轮 5 局内部评估约 **9392 分 / 563.2 最大块**。

> ⚠️ 不建议继续第 2 轮 50 轮：原项目验证会退化（内部 5526/384）。`best/` 实际就是第 50 轮。

---

## 4. 参数集（完整）

### 4.1 SFT 全部参数

| 参数 | 值 |
|---|---|
| 基座 | `models/base/Qwen3.5-0.8B` |
| LoRA | r=32, α=64, dropout=0.0 |
| 精度 | bf16（`load_in_4bit=False`） |
| 序列长度 | 160（固定 pad） |
| Batch | 4 × grad_accum 4（有效 16） |
| 学习率 | 2e-4（28k 1–2 ep）→ 1e-4（28k 第 3 ep）→ 5e-5（42k 续训） |
| 调度 | cosine + 3% warmup，weight_decay 0.01 |
| 优化器 | AdamW |
| 损失 | 只对动作 token + EOS；prompt label 全 -100 |
| 数据切分 | 按 game；脚本内 `eval_ratio=0.03` |
| 准确率探测 | 每 50 steps / 512 probes |
| 保存 | 每 200 steps + 最终 adapter |
| 随机种子 | 3407 |
| 环境开关 | `UNSLOTH_RETURN_LOGITS=1`（必须；否则 fused loss 发散） |
| 实现 | 手写训练循环（HF Trainer 路径曾梯度 1e4–1e5 发散） |

### 4.2 GRPO 全部参数（`configs/grpo/grpo_best_recipe.yaml`）

| 分组 | 参数 | 值 |
|---|---|---|
| 模型 | `model_name` | `models/base/Qwen3.5-0.8B` |
| | `sft_adapter` | `outputs/checkpoints/sft/sft_more_4ep`（同时作 KL ref 副本） |
| | `max_seq_length` / `seed` | 160 / 3407 |
| Rollout | `group_size` | 8（同一棋盘 8 条 rollout 组内比较） |
| | `prompts_per_iter` | 2（每轮 16 条 episode；32 路会爆 10GB 显存） |
| | `horizon` | 32（每条最多 32 步） |
| | `fresh_start_ratio` | 0.35（35% 空棋盘 + 65% 42k SFT 状态） |
| | `buffer_path` / `buffer_size` | `data/datasets/sft_42k_more/train.jsonl` / 50,000 |
| 奖励 | `gamma` | 0.99 |
| | `score_weight` | 0.01 |
| | `potential_weight` | 0.5 |
| | `illegal_penalty` | 0.5 |
| | `terminal_weight` | 1.0 |
| | `win_bonus` | 2.0 |
| | `truncation_bootstrap` | 0.5 |
| 优化 | `learning_rate` | 1e-6（Qwen3.5 线性注意力极敏感，3e-5 曾一步 KL>10） |
| | `num_iterations` | 50 |
| | `ppo_epochs` / `micro_batch_size` | 1 / 16 |
| | `clip_eps` / `kl_coef` | 0.2 / 0.01 |
| | `max_grad_norm` / `entropy_coef` | 1.0 / 0.0 |
| | `temperature` / `advantage_mode` | 1.0 / `step` |
| 评估 | `eval_every` / `eval_games` / `eval_max_steps` | 50 / 5 / 3000 |
| 日志 | `log_every` / `save_every` | 1 / 50 |

### 4.3 状态编码与动作协议

- 棋盘 16 格：`0=空, 1=2, 2=4, …, 10=1024, 11=2048, 12=4096`。
- 系统提示：
  `2048. Cell = log2(tile): 0 empty, 1=2, 2=4, 3=8, 10=1024, 11=2048, 12=4096. Slide all tiles U/D/L/R; equal tiles merge once. Reply one letter.`
- 用户模板：`Board:` 4×4 数字、`Legal: U D L R`、`Move {steps}  Score {score}`，约 140 token，统一 pad 160。
- 动作 token：U=52、D=35、L=43、R=49；`max_new_tokens=1`；`ActionMask` 把 logits 限制在合法动作上。

---

## 5. 奖励机制与强化学习算法

### 5.1 单步奖励

```text
r_t = r_score + r_potential + r_illegal + r_terminal

r_score     = 0.01 × 本步合并得分
r_potential = 0.5 × (0.99 × Φ(s') − Φ(s))      # potential-based shaping
r_illegal   = −0.5  若非法动作，否则 0

自然终局（棋盘走死）:
    r_terminal = 1.0 × (best_tile / 2048)
    if best_tile >= 2048: r_terminal += 2.0
截断（t == horizon−1 或非自然终局结束）:
    r_terminal = 0.5 × Φ(s')                     # bootstrap
```

势函数：

```text
Φ(s) = 0.6  × log(1 + 空格数)
     + 0.12 × 单调性
     + 0.02 × 平滑性
     + 0.15 × 角落奖励 / 11
     + 0.35 × log2(最大块)
```

### 5.2 优势与更新

```text
G_t = Σ_{k=t}^{T-1} γ^(k-t) r_k                          # return-to-go
A_t = (G_t − 组内均值_t) / max(组内标准差_t, 1e-4)        # 组内按时间步标准化

ratio = exp(log π_new(a|s) − log π_old(a|s))
L_policy = −mean(min(ratio·A, clip(ratio, 0.8, 1.2)·A))
KL = mean(exp(log π_ref − log π_new) − (log π_ref − log π_new) − 1)   # k3
L = L_policy + 0.01 × KL
```

- 参考策略 `π_ref` 是起始 SFT adapter；`old` logprob 用第一次更新前向结果，规避 batch 形状不同造成的 bf16/FLA 数值误差。
- rollout 采样温度 1.0；每轮起点 35% 空棋盘、65% replay buffer；buffer 动态回填满足 `8<=steps<=600 且空格>=3` 的状态。

---

## 6. 评估与预期成绩

训练完成后（`outputs/checkpoints/grpo/grpo_best/best` 是 adapter 目录，可直接评估）：

```powershell
# 纯模型 20 局固定种子
.\run.ps1 scripts\eval\evaluate.py --model outputs\checkpoints\grpo\grpo_best\best --games 20

# Hybrid：模型置信度 >=0.55 用模型，否则回退 expectimax d2
.\run.ps1 scripts\eval\evaluate.py --agent hybrid --model outputs\checkpoints\grpo\grpo_best\best `
  --depth 2 --hybrid-threshold 0.55 --games 10

# 终端观战 / GUI
.\run.ps1 scripts\eval\play.py --model outputs\checkpoints\grpo\grpo_best\best --delay 0.2
.\run.ps1 scripts\gui\gui_lab.py --model outputs\checkpoints\grpo\grpo_best\best --autostart
```

参考成绩（固定种子 10000+）：

| 阶段 | 局数 | 平均分 | 最大块均值 | 到 512 | 到 1024 | 到 2048 |
|---|---:|---:|---:|---:|---:|---:|
| 最佳 SFT（`sft_more_4ep`） | 10 | 5845.6 | 460.8 | 70% | 10% | 0% |
| 最佳纯模型（10 局） | 10 | **8190.4** | **601.6** | 80% | 30% | 0% |
| 最佳纯模型（20 局） | 20 | **7517.2** | **563.2** | 75% | 25% | 0% |
| Hybrid（10 局） | 10 | **12699.2** | **947.2** | 90% | 70% | 10% |
| greedy 基线 | 3 | 8357.3 | 682.7 | 100% | 33% | 0% |
| expectimax d2 教师 | 3 | 25664 | 1706.7 | 100% | 100% | 67% |

---

## 7. 训练记录与监控

- `records/sft/<checkpoint>/sft_summary.json`：各 SFT 版本最终指标（`sft_more_4ep` 等）。
- `records/sft/sft_more_4ep/sft_metrics.jsonl`：最佳 SFT 逐 step loss / grad_norm / lr / samples/s。
- `records/grpo/grpo_more/metrics.csv`：最佳 GRPO 50 轮逐轮完整指标。
- `records/grpo/grpo_more/episodes.jsonl`：800 条 rollout episode 记录 + 第 50 轮 eval。
- `records/eval/`：全部 SFT / GRPO / Hybrid / 基线固定种子评估 jsonl 与 summary。
- 本项目 GRPO 训练日志中的告警：`KL_HIGH`、`GRAD_HIGH`、`ENTROPY_COLLAPSE`、`ILLEGAL_HIGH`、`RETURN_DROP`、`REWARD_HACKING?`；最佳运行中 `REWARD_HACKING?` 仅在 iter 11/12/23/38/44/46/47 作为启发式提示出现，未崩溃。

---

## 8. 调参与排错提示

| 现象 | 处理 |
|---|---|
| 显存不足 / 训练卡住（WDDM 换页） | 把 `prompts_per_iter` 从 2 降到 1；SFT 保持 batch 4×grad_accum 4；不要用 32 路 GRPO |
| GRPO KL 瞬间爆炸（>10） | 学习率必须 1e-6 量级；从 3e-5 降到 1e-6 |
| SFT loss 不降 / 梯度异常 | 保持 `UNSLOTH_RETURN_LOGITS=1`；不要用 HF Trainer；固定 `max_seq_length=160` |
| 动作准确率高但实战崩 | 检查数据是否阶段均衡（7 桶）；不要只堆中后盘数据 |
| 训练后模型不会开局 | 起点 `fresh_start_ratio` 不要低于 0.35；避免只用 late_512plus |
| 继续训练后变差 | GRPO 50 轮后停止，使用 `best/` 而非 `last/` |
| `causal_conv1d` 不可用 | Windows 下 FLA 走 PyTorch fallback，属正常现象 |
| 模型加载失败 | 确认底座权重已下载到 `models/base/Qwen3.5-0.8B/` 且从项目根目录运行 |

其他实验结果（多数为负收益，详见 `TECHNICAL.md` / `docs/MODELS.md`）：SFT 第 5 轮（4966/371）、GRPO horizon 128（4213/282）、curriculum h64（3412/320）、DAgger、GRPO late（6710/486）、polish（7735/614）、adapter soup（5148/397）、r=64（6030/486）、56k 新数据（5243/410）均未超过最佳配方。

---

## 9. 目录结构

```text
<项目根目录>\
├─ README.md                          # 本文件：训练指南
├─ TECHNICAL.md                       # 原项目技术报告
├─ run.ps1 / requirements.txt / pyproject.toml
├─ configs\
│  ├─ sft\01_sft_28k_2ep.yaml         # 最佳配方 Step 1
│  ├─ sft\02_sft_28k_3ep_resume.yaml  # 最佳配方 Step 2
│  ├─ sft\03_sft_42k_resume.yaml      # 最佳配方 Step 3
│  └─ grpo\grpo_best_recipe.yaml      # 最佳配方 Step 4
├─ src\game2048\                      # 规则引擎、编码、SFT、GRPO、评估、监控
├─ scripts\                           # train / data / eval / gui / tools / diagnostics
├─ prompts\                           # 训练/推理提示词
├─ tests\test_engine.py               # 规则单测
├─ data\
│  ├─ datasets\sft_28k_d2_40_balanced # 最佳配方 SFT Step 1–2 数据
│  ├─ datasets\sft_42k_more           # 最佳配方 SFT Step 3 + GRPO buffer
│  ├─ buffers\late_512plus.jsonl
│  └─ raw\                            # 原始教师轨迹（d2 + dagger）
├─ models\
│  ├─ base\Qwen3.5-0.8B\              # 配置/分词器（权重需下载）
│  └─ MANIFEST.json
├─ docs\
│  ├─ BEST_MODEL_DOSSIER.md           # 最佳模型完整档案（架构/参数/奖励/成绩）
│  └─ MODELS.md                       # 全 checkpoint 参数清单
└─ records\
   ├─ sft\<checkpoint>\               # 关键阶段 SFT 汇总与最佳 SFT metrics
   ├─ grpo\grpo_more\                 # GRPO 完整日志
   └─ eval\                           # 全部实验评估
```

---

## 10. 许可证

- `LICENSE`：Apache-2.0（原项目与底座 Qwen3.5-0.8B 许可证）
- `LICENSE-MIT`：MIT License，Copyright (c) 2026 风穴翔/https://github.com/Ma8967

