# Qwen3.5-0.8B 2048 — 技术路线与实验记录

> 版本：2026-10-25  
> 项目：AI Build AI — AI 教师生成数据，AI 学生学会玩 2048  
> 代码/权重许可证：Apache-2.0

## Abstract (English)

This project trains a 0.8B-parameter Qwen3.5 model to play 2048 without human gameplay data. An expectimax depth-2 teacher generates state-action data; the student is cold-started with SFT and then optimized with a custom GRPO loop. The best pure model reaches **8190/602 over 10 games** and **7517/563 over 20 games** (75% reach 512, 25% reach 1024, 0% reach 2048). In broader real play the distribution is closer to 512:256:128 ≈ 6:3:1, so 512 is the mode rather than a stable guarantee; the trained model is still clearly stronger than the default model, which mostly stops at 128. A confidence-gated hybrid of the same model and expectimax reaches **12699/947 over 10 games** (70% reach 1024, 10% reach 2048). The project documents both positive and negative results: more SFT epochs, late-game-only GRPO, r=64 capacity expansion, adapter soup, and 56k expanded data all failed to beat the 8190 checkpoint. The pure 0.8B model is at a practical plateau; 2048 is reachable with search or a larger model, but was not reached by the pure model.

---

## 1. 项目目标

目标：

1. 建立可复现的 2048 规则引擎、状态/动作编码、训练与评估平台。
2. 用 AI 教师（expectimax d2）生成数据，不依赖人类对局。
3. 用 Qwen3.5-0.8B + LoRA 做 SFT 冷启动。
4. 用 GRPO 做长期回报优化。
5. 目标：稳定 1024，理想情况下达到 2048。

“AI Build AI”指整个数据与训练闭环由 AI 完成：教师是搜索算法，学生是语言模型，评估与基线也是自动化的。

---

## 2. 结果总览

固定种子 10000+：

| 模式 | 局数 | 平均分 | 最大块 | 到 512 | 到 1024 | 到 2048 |
|---|---:|---:|---:|---:|---:|---:|
| **纯模型（最佳）** | 20 | **7517** | **563** | **75%** | **25%** | 0% |
| 纯模型（10 局） | 10 | 8190 | 602 | 80% | 30% | 0% |
| **Hybrid（模型 + d2）** | 10 | **12699** | **947** | **90%** | **70%** | **10%** |
| expectimax d2 基线 | 3 | 25664 | 1707 | 100% | — | 67% |
| greedy 基线 | 3 | 8357 | 683 | — | — | — |
| random 基线 | 3 | 1241 | 149 | — | — | — |

**结论：**

- 纯 0.8B 模型：512 是最常见结果（约 60%），256 约 30%，128 约 10%；1024 偶发，2048 未达成。512 不是稳定能力，但整体明显优于默认模型（默认基本停在 128）。
- 固定种子 20 局为 7517 / 25% 到 1024；10 局的 8190 / 30% 偏乐观，实盘更接近 512:256:128 ≈ 6:3:1。
- Hybrid 能稳定 1024（70%），偶尔 2048（10%）。
- 纯模型没有通过“继续堆 SFT/GRPO”突破；瓶颈是每步决策准确率与长序列误差累积，而不是单一超参数。

---

## 3. 工作栈

| 组件 | 版本/配置 |
|---|---|
| OS | Windows 10 Pro 10.0.19045 |
| Python | 3.12.15 |
| PyTorch | 2.11.0+cu128 |
| Transformers | 5.5.0 |
| TRL | 1.15.0 |
| Unsloth | 2026.10.8 |
| Flash Linear Attention | 0.6.0 |
| GPU | NVIDIA RTX 3080 10 GB |
| CPU | i5-12600KF, 10C/16T |
| 模型 | Qwen3.5-0.8B（`Qwen3_5ForConditionalGeneration`，混合 Gated DeltaNet + gated attention，24 层，248k vocab） |
| 训练 | bf16 LoRA，`FastVisionModel`，`load_in_4bit=False` |
| GUI | Tkinter |
| 服务 | Python `ThreadingHTTPServer` |

Windows 注意事项：

- `causal_conv1d` 不可用，FLA 走 PyTorch fallback；不是主要瓶颈。
- 32 个并发 GRPO episode 会触发 WDDM 换页；最终使用 16 个（group 8 × prompts 2）。
- SFT batch 8 + r32 + raw logits 会接近 10GB 并触发换页；最终 batch 4 × grad_accum 4。
- Unsloth 会按形状编译；训练时固定 padding 到 160，避免反复重编译。

---

## 4. 系统架构

```text
2048 engine
  └─ encoding (log2 board, prompt, action parser)
       ├─ SFT data generation (expectimax teacher)
       ├─ SFT training (Unsloth + custom loop)
       ├─ GRPO training (custom stateless policy)
       ├─ evaluation harness (fixed seeds)
       ├─ agents (LLM / greedy / expectimax / hybrid)
       └─ GUI (Tkinter) + HTTP /move service
```

### 4.1 规则引擎

`src/game2048/engine.py`：

- 4×4 棋盘，动作 U/D/L/R。
- 滑动、合并、生成新块、计分、合法动作、终局判断。
- 支持固定种子，保证评估可复现。
- 测试覆盖：滑动/合并、合法动作、对称变换与规则交换性等。

### 4.2 状态编码

`src/game2048/encoding.py`：

- 单元格用 **log2 指数** 表示：0 空、1=2、2=4、3=8、4=16、…、10=1024、11=2048、12=4096。
- 这样 16 个格子都是小整数，避免大数字被 tokenizer 拆成多个 token。
- 系统提示词：

```text
2048. Cell = log2(tile): 0 empty, 1=2, 2=4, 3=8, 10=1024, 11=2048, 12=4096. Slide all tiles U/D/L/R; equal tiles merge once. Reply one letter.
```

- 用户消息：

```text
Board:
0 0 0 2
0 1 0 0
0 0 0 0
0 0 0 0
Legal: U D L R
Move 0  Score 0
```

### 4.3 动作与解码

- 动作固定为单 token：U/D/L/R（本 tokenizer 下 id 52/35/43/49）。
- 推理时用 `ActionMask` 把第一个 token 限制在合法动作上，保证不会输出非法动作。
- 只取回复中的第一个 U/D/L/R；训练时只对动作 token + EOS 计算 loss，prompt label 全部为 -100。
- 单步推理约 50–100 ms（稳态），首次约 2–3 s（编译）。

### 4.4 Agent 层

| Agent | 说明 |
|---|---|
| `LocalLLMAgent` | 本地模型，受限解码，输出动作概率/熵 |
| `GreedyAgent` | 贪心基线 |
| `ExpectimaxAgent` | depth 2/3 搜索，教师和 Hybrid 的回退 |
| `HybridAgent` | 模型置信度 ≥ threshold 时用模型，否则用搜索 |
| `RandomAgent` | 随机基线 |

---

## 5. 数据

### 5.1 教师

最终数据由 **expectimax depth 2** 生成，`sample_cells=3/4`。它是 AI 搜索，不是人类对局，也不需要 DeepSeek API。教师基线：

- 3 局：平均 **25664 / 1707**，67% 到 2048。

### 5.2 数据规模

| 数据 | 对局 | 原始状态 | 处理后 |
|---|---:|---:|---:|
| 旧 d2 | 129 | 139,600 | 42,000（7×6,000） |
| 新增 d2 | 200 | 262,274 | 56,000（7×8,000） |
| DAgger r2 | 30 | 9,774 | 只作为历史实验 |

处理流程（`scripts/data/prepare_sft.py`）：

1. 过滤非法动作、弱局（final tile < 256）、过挤棋盘。
2. 按棋盘去重，保留 final tile 更高的记录。
3. 单个动作最多占 55%。
4. **按步数分 7 桶均衡**：0-25 / 25-50 / 50-100 / 100-200 / 200-400 / 400-800 / 800+。
5. 按 **game** 切 train/val，避免同局泄漏。

阶段均衡是关键：原始轨迹约 95% 在中后盘；不均衡时训练准确率很高，但开局就死（139 步）。

### 5.3 数据分布

42k 最终块分布：256=597、512=3,327、1024=17,145、2048=29,998、4096=4,933（这是记录所属对局的终局）。  
56k 扩展集来自 301 局，后期状态更多；它的 GRPO buffer 实验反而损害开局（见第 9 节）。

### 5.4 生成效率

heuristic teacher 是同步 CPU 代码，受 GIL 限制。单进程 `--concurrency 16` 不会真正并行；最终用 **8 个进程**，每个 `--concurrency 1`，200 局约 17 分钟。

---

## 6. SFT

### 6.1 配置

| 参数 | 值 |
|---|---|
| 基座 | `models/base/Qwen3.5-0.8B` |
| LoRA | r=32, alpha=64, dropout=0 |
| 精度 | bf16，`load_in_4bit=False` |
| 序列长度 | 160（固定 pad） |
| Batch | 4 × grad_accum 4 |
| 学习率 | 2e-4（1–3 ep）；续训 1e-4 / 5e-5 |
| 调度 | cosine + 3% warmup |
| 损失 | 只对动作 token + EOS |
| 关键开关 | `UNSLOTH_RETURN_LOGITS=1` |

为什么不用 HF `Trainer`：同一模型/数据下，`Trainer` 路径出现 1e4–1e5 梯度并发散；手写循环稳定（grad ≈ 2–8）。`UNSLOTH_RETURN_LOGITS=1` 是必要的。

### 6.2 SFT 结果

| 数据/轮次 | 动作准确率 | Eval loss | 实战 |
|---|---:|---:|---|
| d1 3.6k, 1 ep | 0.592 | 0.394 | 1822 / 128 |
| d2 10k, 1 ep | 0.537 | 0.464 | 3026 / 256 |
| 28k 均衡, 1 ep | 0.6016 | 0.413 | 3648 / 320 |
| 28k 均衡, 2 ep | 0.707 | 0.337 | 4628 / 332 |
| 28k 均衡, 3 ep | **0.7227** | **0.3097** | 5413 / 410 |
| 42k, 续训 1 ep, lr 5e-5 | 0.6816 | 0.367 | **5846 / 461** |

注意：动作准确率高不等于实战强。3ep 的准确率最高，但 42k 的 4ep 模型实战更好，因为数据多样性更重要。

最佳 SFT adapter：`models/adapters/sft_more_4ep`。

---

## 7. GRPO

### 7.1 设计

- 无状态策略：只看当前棋盘，不看历史。
- 每个起点生成 group_size=8 条 rollout。
- 每轮 2 个起点（16 个 episode），horizon=32。
- 起点：35% 空棋盘 + 65% replay buffer（42k SFT 状态）。
- 学习率 1e-6，PPO clip 0.2，KL 系数 0.01，1 个 PPO epoch，micro batch 16。
- 奖励：

```text
r = 0.01 * 合并得分
  + 0.5 * (gamma * Phi(s') - Phi(s))      # potential shaping, gamma=0.99
  - 0.5 * 非法动作
  + terminal
```

自然终局：`terminal = best_tile / 2048`；达到 2048 再加 `win_bonus=2.0`。  
horizon 截断：`terminal = 0.5 * Phi(s')`（bootstrap）。

势函数 `Phi` 包含空格、单调性、平滑性、角落、最大块，近似 O(0.1–1)/步。

### 7.2 结果

从 42k SFT（5846/461）出发，50 轮 GRPO：

- 10 局：**8190 / 602**，80% 到 512，30% 到 1024。
- 20 局：**7517 / 563**，75% 到 512，25% 到 1024，0% 到 2048。
- 实盘观察：512:256:128 ≈ 6:3:1，1024 为偶发尾部；512 是主峰，不是稳定保证。

继续第二轮 GRPO（`grpo_more2`）退化到内部 5526/384；不要用。

### 7.3 监控

`outputs/checkpoints/grpo/.../logs/` 下：

- `metrics.csv`：loss、KL、entropy、return、score、tile、steps、动作分布、奖励分量。
- `episodes.jsonl`：每条 episode 的起点/终点、动作、tile 直方图。
- 告警：KL_HIGH、GRAD_HIGH、ENTROPY_COLLAPSE、ILLEGAL_HIGH、RETURN_DROP、REWARD_HACKING?。

---

## 8. 评估与基线

固定种子（默认 10000+），每局最多 5000 步：

- score mean/median/min/max/std
- max tile mean/median
- 256/512/1024/2048 到达率
- 平均步数、非法率、秒/局、秒/步
- LLM 额外记录每步动作概率与熵

基线：

| Agent | 平均分 | 最大块 | 到 2048 |
|---|---:|---:|---:|
| random | 1241 | 149 | — |
| greedy | 8357 | 683 | — |
| expectimax d2 | 25664 | 1707 | 67% |

---

## 9. 实验记录（含负结果）

| 实验 | 设置 | 结果（10 局，除非注明） | 结论 |
|---|---|---|---|
| SFT d1 3.6k | 1 ep | 1822 / 128 | 早期基线 |
| SFT d2 10k | 1 ep | 3026 / 256 | 数据更多但仍弱 |
| SFT 28k 均衡 | 1 ep | 3648 / 320 | 阶段均衡修复开局 |
| SFT 28k 均衡 | 2 ep | 4628 / 332 | 准确率跳升 |
| SFT 28k 均衡 | 3 ep | 5413 / 410 | 准确率最高但实战不如 4ep |
| SFT 42k | 续训 1 ep, lr 5e-5 | **5846 / 461** | 最佳 SFT 底座 |
| GRPO 42k | 50 轮 | **8190 / 602** | 最佳纯模型 |
| GRPO 42k 第二轮 | 再 50 轮 | 5526 / 384 | 退化，拒绝 |
| GRPO horizon 128 | 50 轮 | 4213 / 282 | 负收益 |
| GRPO curriculum h64 | 20 轮 | 3412 / 320 | 负收益 |
| DAgger 26% | 28k + DAgger | 3396 / 307 | 无净收益 |
| DAgger r2 26% | 28k + r2 | 2807 / 230 | 负收益 |
| DAgger r2 限流 20% | 28k | 4132 / 307 | 止损，仍不如 GRPO |
| SFT 第 5 ep | 42k, lr 5e-5 | 4966 / 371 | 准确率 0.689 但实战退化 |
| SFT lr 1e-4 | 42k | 中止于 step 350 | 准确率 0.682→0.57 |
| GRPO late | 14,320 条 512+ 起点, fresh 0.25 | 6710 / 486 | 中后盘起点损害开局 |
| GRPO polish | 从 best, 20 轮, fresh 0.5, lr 5e-7, KL 0.02 | 7735 / 614 | 不优于 8190 |
| r=64 SFT | merged best + r64, 42k, lr 2e-5 | 中止于 step 750 | 准确率停滞 0.668，熵塌缩 |
| r=64 GRPO | merged best + 零初始化 r64, 20 轮, KL 0.01 | 6030 / 486 | 策略漂移 |
| Adapter soup | grpo_more 0.65 + polish 0.35 | 5148 / 397 | 权重平均不成立 |
| 新增 200 局 SFT | 56k, 从 4ep 续训 | 中止于 step 950 | 准确率 0.625 |
| 新增 200 局 GRPO | 56k buffer, 50 轮 | 5243 / 410（5 局） | 2048/4096 起点过多 |
| 20 局复测 | 最佳纯模型 | **7517 / 563** | 75% 到 512、25% 到 1024；实盘约 512:256:128=6:3:1 |
| Hybrid 10 局 | 最佳模型 + d2, threshold 0.55 | **12699 / 947** | 70% 到 1024，10% 到 2048 |

**重要教训：**

- 数据分布 > 数据量。阶段均衡是让模型活过 256/512 的关键。
- 动作准确率不是唯一指标；3ep 准确率最高但实战不如 4ep。
- GRPO 只在前 50 轮有效；继续训练会退化。
- 只练中后盘会破坏开局；纯 0.8B 的瓶颈不是“后期知识”而是中局/整体一致性。
- r=64、adapter soup、更多同分布数据都没有突破；当前是 0.8B + r=32 的平台。

---

## 10. 分阶段动作准确率与极限分析

对最佳模型在 5,490 个样本上按最大块/步数分组，贪心动作与 d2 标签比较：

| 最大块 | 准确率 |
|---|---:|
| 128 | 0.521 |
| 256 | 0.589 |
| 512 | 0.635 |
| 1024 | 0.641 |
| 2048 | 0.672 |

| 步数 | 准确率 |
|---|---:|
| 0–100 | 0.693 |
| 100–200 | **0.547** |
| 200–400 | 0.635 |
| 400–800 | 0.688 |
| 800+ | 0.651 |

解读：

- 不是“后期不会玩”；2048 状态的标签准确率反而最高，因为训练数据里多。
- 最弱的是 **100–200 步、128–256 块**，即开局转中局。
- 512/1024 阶段约 0.64；2048 需要上千步、几十次关键决策，0.64 的每步准确率会导致错误累积。
- 所以纯模型能到 512（75–80%），到 1024 只有 25%，到 2048 为 0%。

**理论上能到 2048 吗？**

- 2048 是有限、完全可观测的 MDP；最优策略只依赖当前棋盘。
- 0.8B 参数的表征能力远大于 4×4/18 值棋盘的需求；d2 搜索（无神经网络）也能 67% 到 2048。
- 因此“理论上”没有不可逾越的障碍；瓶颈是 **优化、数据信号、长序列误差累积**，不是参数量绝对不够。
- 但“理论可能”不等于当前配方能做到。当前纯 0.8B + r=32 + d2 标签已接近平台；要突破需要更大的模型、更强的教师、不同的训练目标，或推理搜索。

---

## 11. Hybrid 与部署包

`HybridAgent`：

```text
action = model.choose(board)
if max(action_probs) >= threshold:
    use model action
else:
    use expectimax d2 action
```

- threshold=0.55, depth=2, sample_cells=4。
- 10 局：12699 / 947，70% 到 1024，10% 到 2048。
- 模型置信度高时完全由模型决策；低置信度才搜索。

Hybrid 不是单一权重模型：expectimax 是算法，不能合并进模型参数。可将其打成部署包：

- `scripts/tools/build_hybrid_package.py --zip`
- 包内包含合并模型、Hybrid 代码、HTTP 服务、终端观战、配置和清单。
- HTTP 响应包含 `source`、`confidence`、`model_action`、`search_action`。

如果目标是“一个纯神经网络近似 Hybrid”，需要 **distillation**：用 Hybrid 生成动作标签，再 SFT 学生模型；这不是文件合并。

---

## 12. 复现

### 12.1 环境

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install --index-url https://download.pytorch.org/whl/cu128 torch torchvision
pip install -r requirements.txt
```

Windows 建议使用项目自带 `run.ps1`（设置 PYTHONPATH / HF_HOME / NO_PROXY）。Linux/macOS 使用：

```bash
export PYTHONPATH=src
python scripts/eval/evaluate.py --model models/deployed/Qwen3.5-0.8B-2048-Best --games 20
```

### 12.2 数据

仓库包含处理后的 42k/56k 数据集。重新生成原始轨迹：

```powershell
.\run.ps1 scripts\data\generate_sft.py --teacher heuristic --games 25 --concurrency 1 `
  --seed-offset 1000 --out data\raw\d2\d2_extra_01
.\run.ps1 scripts\data\prepare_sft.py data\raw\d2\d2_40 data\raw\d2\d2_more_01 `
  --out data\datasets\sft_42k_more --target-per-bucket 6000
```

### 12.3 SFT

```powershell
.\run.ps1 scripts\train\train_sft.py --config configs\sft\sft_base.yaml
# 从最佳 SFT 续训（可选）
.\run.ps1 scripts\train\train_sft.py --config configs\sft\sft_base.yaml `
  --init-adapter models\adapters\sft_more_4ep --out outputs\checkpoints\sft\sft_5ep --lr 5e-5
```

### 12.4 GRPO

```powershell
.\run.ps1 scripts\train\train_grpo.py --config configs\grpo\grpo_base.yaml
```

### 12.5 评估

```powershell
# 纯模型
.\run.ps1 scripts\eval\evaluate.py --model models\deployed\Qwen3.5-0.8B-2048-Best --games 20

# Hybrid
.\run.ps1 scripts\eval\evaluate.py --agent hybrid `
  --model models\deployed\Qwen3.5-0.8B-2048-Best `
  --depth 2 --hybrid-threshold 0.55 --games 10
```

### 12.6 GUI / 服务 / 打包

Windows 可直接双击仓库根目录的 `Start 2048 Benchmark.bat` 启动 GUI。启动脚本全部使用相对路径（`%~dp0`），与盘符解耦；整个仓库移动到任意盘符后仍可使用，并会自动优先使用仓库内 `.venv`。

```powershell
.\run.ps1 scripts\gui\gui_lab.py
.\run.ps1 scripts\gui\model_server.py --backend hybrid `
  --model models\deployed\Qwen3.5-0.8B-2048-Best --port 8000
.\run.ps1 scripts\tools\build_hybrid_package.py --zip
```

---

## 13. 仓库内容

```text
models/base/Qwen3.5-0.8B                 训练底座（Apache-2.0）
models/deployed/Qwen3.5-0.8B-2048-Best   最佳合并模型
models/adapters/sft_more_4ep             最佳 SFT adapter
models/adapters/grpo_more_best           最佳 GRPO adapter
data/datasets/sft_42k_more               42k 主训练集
data/datasets/sft_56k_extra              56k 扩展集
data/buffers/late_512plus.jsonl          14k 中后盘起点
src/game2048                             引擎、编码、agent、训练、评估
scripts/                                 train/data/eval/gui/tools
configs/                                 SFT/GRPO 配置
outputs/eval/                            关键评估记录
prompts/                                 训练/客户端提示词
Start 2048 Benchmark.bat                 Windows 一键启动（相对路径，与盘符解耦）
```

未包含：官方纯净模型、历史 checkpoint、`*_rejected` 实验、原始 15 万条轨迹、`dist` Hybrid zip（可重建）。

---

## 14. 限制与下一步

**限制：**

- 纯模型 512 是主峰（实盘约 60%），但 256/128 仍占约 30%/10%；1024 偶发，2048 为 0%。不是“稳定 1024”，也不是“稳定 512”。
- 动作准确率约 0.64–0.69，长序列错误累积是主因。
- 0.8B + r=32 在当前数据/奖励下已接近平台。
- 训练/评估是 Windows 优先；Linux 需手动设置 `PYTHONPATH`。
- 没有人类对局数据；教师 d2 本身不是完美策略。

**下一步（按优先级）：**

1. **中局课程**：重点采样 100–400 步 / 128–512 块，而不是只练 512+；这是分阶段准确率最弱的区间。
2. **更大模型**：Qwen3.5-1.7B/3B，或 0.8B 全参微调/更高 rank 从零训练。
3. **更强教师**：d3/d4 expectimax 或更强模型生成标签，再从 base 做全新 SFT。
4. **搜索蒸馏**：用 Hybrid/d2 生成动作，再 SFT 学生，尝试把搜索能力压进单一网络。
5. **推理搜索**：Hybrid 已能 70% 到 1024、10% 到 2048；降低 threshold 可提高 2048 率，代价是延迟。

---

## 15. 许可证与致谢

- 项目代码与训练权重：Apache-2.0。
- Qwen3.5-0.8B：Apache-2.0，Copyright Alibaba Cloud；许可证全文见 `LICENSES/Qwen3.5-0.8B-LICENSE`。
- 教师数据由本仓库的 expectimax 程序生成，不使用人类对局或第三方对局数据。
- 感谢 Unsloth、PyTorch、Transformers、TRL、FLA 等开源项目。

> 本项目是一个实验性研究项目，不保证模型在任意局面下的最优性。2048 的纯模型成绩以固定种子评估为准；不同种子会有方差。
