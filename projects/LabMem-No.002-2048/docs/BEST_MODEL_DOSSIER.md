# Qwen3.5-0.8B 2048 最佳模型技术档案

> 版本：2026-10-25　｜　许可证：Apache-2.0（代码、训练权重、数据集）
> 说明：本文档由现有项目文件与训练日志整理而来，所有原始文件均未修改。

## 1. 项目概述

**AI Build AI**：不依赖人类对局数据，由 expectimax depth-2 搜索教师自动生成 2048 对局，Qwen3.5-0.8B 学生通过 SFT 冷启动 + 自研 GRPO 强化学习学会玩 2048。

- 最佳纯模型：`models/deployed/Qwen3.5-0.8B-2048-Best`
- 来源：`outputs/checkpoints/grpo/grpo_more/best`（LoRA adapter 合并进基座）
- 推理方式：每步一次前向、单 token 动作、合法动作掩码、温度 0
- 关键结论：纯模型以 512 为主峰、1024 偶发（20 局 25%）、2048 为 0%；Hybrid（模型 + d2 搜索）可达 70% 到 1024、10% 到 2048

## 2. 最佳模型架构

### 2.1 模型骨架

| 项目 | 值 |
|---|---|
| 架构类 | `Qwen3_5ForConditionalGeneration`（`model_type: qwen3_5`） |
| 基座 | `Qwen/Qwen3.5-0.8B`（Apache-2.0），训练使用 Unsloth 镜像 `models/base/Qwen3.5-0.8B` |
| 文本隐藏维度 | 1024 |
| MLP 中间维度 | 3584 |
| 层数 | 24 |
| 注意力类型 | 每 4 层 1 层 full attention：**18 层 Gated DeltaNet 线性注意力 + 6 层全注意力** |
| Query / KV 头 | 8 / 2（GQA），`head_dim = 256` |
| 线性注意力 | 16 key 头、16 value 头，key/value `head_dim = 128`，`linear_conv_kernel_dim = 4` |
| 激活 / 归一化 | SiLU / RMSNorm（eps 1e-6） |
| 词表 | 248,320，`tie_word_embeddings = true` |
| 上下文长度 | 最大位置 262,144；实际序列长度固定 160 |
| RoPE | theta 1e7，`partial_rotary_factor = 0.25`，mRoPE interleaved |
| 视觉塔（配置保留，2048 未使用） | depth 12、hidden 768、12 头、patch 16、intermediate 3072 |
| 精度 | bf16（merged 权重另含极少量 F32 归一化参数） |

### 2.2 参数统计（safetensors 头实测）

| 模型 | Tensor 数 | 参数总数 | 明细 |
|---|---:|---:|---|
| 基座 `Qwen3.5-0.8B` / 官方 `Qwen3.5-0.8B-Pure` | 488 | **873,438,784** | language 752,393,024 + visual 100,592,896 + mtp 20,452,864 |
| 合并部署模型 `Qwen3.5-0.8B-2048-Best` | 473 | **852,985,920** | language 752,393,024 + visual 100,592,896；合并时去掉 15 个 MTP 张量（20,452,864 参数） |
| LoRA adapter（SFT / GRPO 各一份） | 468 | **26,363,904** | language 21,645,312 + visual 4,718,592；约占基座 3.0% |

### 2.3 LoRA 配置

| 参数 | 值 |
|---|---|
| 类型 | PEFT LoRA（`CAUSAL_LM`） |
| r / alpha / dropout | **32 / 64 / 0.0** |
| 目标模块 | 语言模型与视觉塔中的 q/k/v/o、gate/up/down、in_proj 等线性层 |
| 适配器文件大小 | `adapter_model.safetensors` 105,524,616 字节（F32） |
| base_model_name_or_path | `models/base/Qwen3.5-0.8B` |

### 2.4 模型文件清单与校验

| 路径 | 字节数 | SHA256 |
|---|---:|---|
| `models/base/Qwen3.5-0.8B/model.safetensors-00001-of-00001.safetensors` | 1,746,942,600 | `04b1c301231dd422b8860db31311ab2721511346a32cb1e079c4c4e5f1fe4696` |
| `models/deployed/Qwen3.5-0.8B-2048-Best/model.safetensors` | 1,706,217,272 | `2a5251e4f8e49e7b7a74a7a306f1e1308eac35aee632d4b68a4678c8af745340` |
| `models/adapters/sft_more_4ep/adapter_model.safetensors` | 105,524,616 | `7227a668ae6fdbdc84fd1ee24068d4ebdfbea86e55eb46767761a73a56bc55c6` |
| `models/adapters/grpo_more_best/adapter_model.safetensors` | 105,524,616 | `1f9fbea70ed1e351665204ac6a68d2d4ff6ed9cde979ed7cb3f4d5204d8a7499` |

完整模型目录还包含 `config.json`、`generation_config.json`、`tokenizer.json`、`tokenizer_config.json`、`chat_template.jinja`、`processor_config.json`。

## 3. 推理协议与算法逻辑

### 3.1 状态与动作编码

- **棋盘**：4×4，16 个格子用 log2 指数表示：`0=空, 1=2, 2=4, 3=8, …, 10=1024, 11=2048, 12=4096`。
- **系统提示词**：
  ```text
  2048. Cell = log2(tile): 0 empty, 1=2, 2=4, 3=8, 10=1024, 11=2048, 12=4096. Slide all tiles U/D/L/R; equal tiles merge once. Reply one letter.
  ```
- **用户消息**：
  ```text
  Board:
  0 0 0 2
  0 1 0 0
  0 0 0 0
  0 0 0 0
  Legal: U D L R
  Move 0  Score 0
  ```
- 提示词约 140 token，训练/评估统一 pad 到 160。
- **动作 token**：U=52、D=35、L=43、R=49（本 tokenizer），单 token 生成，`max_new_tokens=1`，温度 0。
- **合法动作约束**：`ActionMask`（LogitsProcessor）将第一个 token 的 logits 限制在当前合法动作上，非法动作率被压到 0%。
- 稳态推理约 **50–90 ms/步**（评估记录约 80 ms/步），首次加载/编译约 2–3 秒。

### 3.2 推理流程

```text
棋盘 → log2 编码 + 提示词 → Qwen3.5-0.8B 前向一次
     → ActionMask 限制合法动作 → softmax / argmax → U/D/L/R
     → 规则引擎执行并生成新块 → 下一轮
```

### 3.3 Agent 家族

| Agent | 逻辑 |
|---|---|
| `LocalLLMAgent` | 本地模型受限解码，输出动作概率、熵、耗时 |
| `GreedyAgent` | 单步贪心启发式 |
| `ExpectimaxAgent` | depth 2/3 搜索，机会节点枚举新块位置（最多 sample_cells 个抽样），叶子用势函数评估 |
| `HybridAgent` | 置信度门控：`max(action_probs) ≥ threshold` 用模型动作，否则回退 expectimax |
| `RandomAgent` | 随机合法动作基线 |

### 3.4 Hybrid 工作原理

```text
action = model.choose(board)
if max(action_probs) >= threshold (0.55):
    use model action
else:
    use expectimax d2 action
```

- 默认配置：`threshold=0.55`、`depth=2`、`sample_cells=4`。
- HTTP 返回包含 `source`、`confidence`、`action_probs`、`action_entropy`、`model_action`、`search_action`。
- Hybrid 不是单一权重模型：搜索是代码，不能合并进权重；要得到纯神经网络近似需做蒸馏。

## 4. 数据构造

### 4.1 教师与原始数据

| 项目 | 内容 |
|---|---|
| 教师 | `ExpectimaxAgent(depth=2, sample_cells=3/4)`，规则搜索，非人类对局 |
| 旧 d2 数据 | 129 局 / 139,600 状态 → 42k 主训练集 |
| 新增 d2 数据 | 200 局 / 262,274 状态 → 56k 扩展集（后期实验，未超越最佳） |
| DAgger 数据 | 30 局 / 9,774 状态（仅历史实验） |
| 生成效率 | heuristic teacher 受 GIL 限制，8 进程各 `--concurrency 1`，200 局约 17 分钟 |

### 4.2 清洗与阶段均衡（`scripts/data/prepare_sft.py`）

1. 过滤非法动作、终局最大块 <256 的弱局、过挤棋盘；
2. 按棋盘去重，保留终局最大块更高的记录；
3. 单个动作占比上限 55%；
4. 按步数分 7 桶均衡采样（每桶目标 6,000 条）：
   `0-25 / 25-50 / 50-100 / 100-200 / 200-400 / 400-800 / 800+`；
5. 按整局 game 划分 train/val，避免同局泄漏。

### 4.3 最终数据规模

| 数据集 | 规模 | 说明 |
|---|---:|---|
| `sft_42k_more` | 42,000（train 41,652 / val 348；训练脚本统计 train 40,403 / val 1,249） | 129 局 d2，最佳 SFT/GRPO 使用 |
| `sft_56k_extra` | 56,000（train 54,891 / val 1,109） | 301 局，扩展实验使用，未超越 |
| `late_512plus.jsonl` | 14,320 | 512+ 中后盘起点，late/polish 实验使用 |

- 动作分布：D≈27%、R≈29%、U≈23%、L≈21%。
- 关键经验：原始轨迹约 95% 集中在中后盘；不均衡时动作准确率 0.6465 但开局 139 步即死，阶段均衡是模型活过 256/512 的必要条件。

## 5. SFT 训练方法与记录

### 5.1 配置（`configs/sft/sft_base.yaml`）

| 参数 | 值 |
|---|---|
| 基座 | `models/base/Qwen3.5-0.8B` |
| 数据 | `data/datasets/sft_42k_more/train.jsonl` |
| LoRA | r=32, alpha=64, dropout=0 |
| 精度 | bf16, `load_in_4bit=False` |
| 序列长度 | 160（固定 pad） |
| Batch | 4 × grad_accum 4（有效 batch 16） |
| 学习率 | 2e-4（1–3 ep）；本次 42k 续训 5e-5 |
| 调度 | cosine + 3% warmup |
| 权重衰减 | 0.01 |
| 损失 | 只对动作 token + EOS 计算（prompt label=-100） |
| 关键开关 | `UNSLOTH_RETURN_LOGITS=1`（否则 fused loss 发散） |

> 不使用 HF `Trainer`：同模型/数据下 Trainer 路径出现 1e4–1e5 梯度并发散；手写循环稳定（grad ≈ 2–8）。

### 5.2 最佳 SFT adapter：`models/adapters/sft_more_4ep`

训练路径：d1 3.6k（冒烟）→ d2 10k → 28k 7×4k 均衡（1/2/3 ep）→ 从 3ep 模型在 42k 数据上续训 1 epoch（lr 5e-5），即第 4 个 epoch。

| 指标 | 值 |
|---|---:|
| train / eval examples | 40,403 / 1,249 |
| optimizer steps | 2,526（日志记录到 step 2520） |
| 耗时 | 1,874.9 s（约 31.2 分钟） |
| 吞吐 | 约 26 samples/s |
| 训练 loss | step 10 = 0.423 → step 2520 = 0.352；min 0.261 / max 0.478 / mean 0.376 |
| grad norm | 多在 2–4，少数尖峰 8.28 |
| 最终 probe | action_acc **0.6816**，legal_rate 1.0，entropy 0.6714 |
| final eval loss | **0.3670** |
| 固定种子实战（10 局） | **5845.6 分 / 460.8 最大块**；80% 到 256、70% 到 512、10% 到 1024、0% 到 2048 |

完整曲线见 `models/adapters/sft_more_4ep/sft_metrics.jsonl`（与 `sft_summary.json` 同目录）。

### 5.3 SFT 演进对照（节选）

| Checkpoint | 数据/轮次 | 动作准确率 | Eval loss | 实战（平均分 / 最大块） |
|---|---|---:|---:|---|
| `sft_v5` | d1 3.6k, 1 ep | 0.592 | 0.394 | 1822 / 128（2 局） |
| `sft_d2` | d2 10k, 1 ep | 0.537 | 0.464 | 3026 / 256（2 局） |
| `sft_balanced` | 28k 均衡, 1 ep | 0.6016 | 0.413 | 3648 / 320（2 局） |
| `sft_balanced_2ep` | 28k 均衡, 2 ep | 0.7070 | 0.337 | 4628 / 332.8（5 局） |
| `sft_balanced_3ep` | 28k 均衡, 3 ep | **0.7227** | **0.3097** | 5413.6 / 409.6（5 局） |
| **`sft_more_4ep`** | 42k, 续训 1 ep, lr 5e-5 | 0.6816 | 0.3670 | **5845.6 / 460.8（10 局）** |
| `sft_more_5ep_rejected` | 42k, 再续 1 ep | 0.6895 | 0.3693 | 4966.4 / 371.2（10 局，退化） |

## 6. GRPO 训练方法与记录

### 6.1 配置（`configs/grpo/grpo_base.yaml`）

| 分组 | 参数 | 值 | 说明 |
|---|---|---|---|
| 模型/数据 | `model_name` | `models/base/Qwen3.5-0.8B` | 基座 |
| | `sft_adapter` | `models/adapters/sft_more_4ep` | 策略初始化 + KL 参考（ref 副本哈希一致） |
| | `buffer_path` | `data/datasets/sft_42k_more/train.jsonl` | replay buffer 起点 |
| | `max_seq_length` | 160 | 固定长度 |
| | `seed` | 3407 | 随机种子 |
| Rollout | `group_size` | 8 | 同起点 8 条 rollout 组内比较 |
| | `prompts_per_iter` | 2 | 每轮 16 条 episode（32 路会触发 10GB 显存换页） |
| | `horizon` | 32 | 每条最多 32 步 |
| | `fresh_start_ratio` | 0.35 | 35% 空棋盘 + 65% replay buffer |
| | `buffer_size` | 50,000 | 动态回填状态上限 |
| 奖励 | `gamma` | 0.99 | 折扣因子 |
| | `score_weight` | 0.01 | 合并得分权重 |
| | `potential_weight` | 0.5 | 势函数塑形权重 |
| | `illegal_penalty` | 0.5 | 非法动作惩罚 |
| | `terminal_weight` | 1.0 | 自然终局最大块奖励系数 |
| | `win_bonus` | 2.0 | 达到 2048 额外奖励 |
| | `truncation_bootstrap` | 0.5 | horizon 截断 bootstrap 系数 |
| 优化 | `learning_rate` | 1e-6 | AdamW，cosine + 3% warmup（3e-5 曾一步 KL>10） |
| | `num_iterations` | 50 | 最佳 checkpoint 在第 50 轮 |
| | `ppo_epochs` | 1 | 每批样本 1 个 PPO epoch |
| | `micro_batch_size` | 16 | 微批大小 |
| | `clip_eps` | 0.2 | PPO 裁剪 `[0.8, 1.2]` |
| | `kl_coef` | 0.01 | 对 SFT 参考策略的 KL 惩罚 |
| | `max_grad_norm` | 1.0 | 梯度裁剪 |
| | `entropy_coef` | 0.0 | 无额外熵正则 |
| | `temperature` | 1.0 | rollout 采样温度 |
| | `advantage_mode` | `step` | 按时间步 return-to-go 组内标准化 |
| 评估/日志 | `eval_every` / `eval_games` | 50 / 5 | 每 50 轮固定种子评估，分数提升才更新 best |
| | `eval_max_steps` / `save_every` / `log_every` | 3000 / 50 / 1 | 评估与保存频率 |

实验性 `configs/experiments/grpo_polish.yaml` 差异：`lr=5e-7`、`kl_coef=0.02`、`fresh_start_ratio=0.5`、`buffer=late_512plus.jsonl`、20 轮、`eval_every=10`、`eval_games=10`。

### 6.2 奖励机制与算法

每一步即时奖励：

```text
r_t = r_score + r_potential + r_illegal + r_terminal

r_score     = 0.01 × result.info.gained                  # 本步合并得分
r_potential = 0.5 × (0.99 × Φ(s') − Φ(s))                # potential-based shaping
r_illegal   = −0.5  if result.info.illegal else 0.0

自然终局（棋盘无路可走）:
    r_terminal = 1.0 × (best_tile / 2048)
    if best_tile >= 2048: r_terminal += 2.0
截断（t == horizon-1 或非自然终局终止）:
    r_terminal = 0.5 × Φ(s')
```

势函数：

```text
Φ(s) = 0.6  × log(1 + empties)
     + 0.12 × monotonicity(s)
     + 0.02 × smoothness(s)
     + 0.15 × corner_bonus(s) / 11
     + 0.35 × log2(max_tile(s))
```

- shaping 形式 `F = γΦ(s') − Φ(s)` 理论上不改变最优策略，只提供密集学习信号；单步量级约 O(0.1–1)。
- 同时记录了每项奖励分量（`r_score`、`r_potential`、`r_illegal`、`r_terminal`）用于监控。

优势值（`advantage_mode=step`）：

```text
G_t = Σ_{k=t}^{T-1} γ^(k-t) · r_k
A_t = (G_t − group_mean_t) / max(group_std_t, 1e-4)
```

策略更新目标：

```text
ratio = exp(log π_new(a|s) − log π_old(a|s))
L_policy = −mean( min(ratio·A, clip(ratio, 0.8, 1.2)·A) )
KL = mean( exp(log π_ref − log π_new) − (log π_ref − log π_new) − 1 )   # k3 估计
L = L_policy + 0.01 × KL
```

- `old` log-prob 使用第一次更新时的前向结果（规避 rollout 与 update batch 形状不同导致的 bf16/FLA ~0.05 数值偏差），之后 epoch 冻结。
- 监控指标与告警：`metrics.csv` 含 loss、KL、entropy、return、score、tile、steps、动作分布、奖励分量；告警包括 `KL_HIGH`、`GRAD_HIGH`、`ENTROPY_COLLAPSE`、`ILLEGAL_HIGH`、`RETURN_DROP`、`REWARD_HACKING?`。

### 6.3 实际训练记录（`records/grpo_more/`）

| 指标 | 值 |
|---|---:|
| 训练轮次 | 50 iterations |
| 总 episode 数 | 800（16 × 50，另 1 条评估记录） |
| 每轮耗时 | 平均 24.97 s（21.3–37.6 s）；总计约 20.8 分钟 |
| tokens/s | 平均 2,923 |
| KL | 均值 0.0035，最大 0.0075 |
| clip_frac | 全程 0 |
| grad_norm | 均值 0.292，最大 0.752 |
| entropy | 0.63 → 0.54（范围 0.52–0.85） |
| 非法率 | 0% |
| 截断率 | 均值 94.5% |
| replay buffer | 36,005 → 40,332 |
| REWARD_HACKING? 告警 | iter 11、12、23、38、44、46、47（启发式提示，训练未崩溃） |
| 训练内第 50 轮评估（5 局） | 9392 分 / 563.2 最大块（80% 到 512、20% 到 1024） |
| `best/` 与 `checkpoint-50` | SHA256 一致：`1F9FBEA7…7499` |
| `best/ref` 与 `sft_more_4ep` | SHA256 一致：`7227A668…55C6` |

> episode 日志中的 `final_max_tile` 受 replay buffer 高开局影响，不能直接视为完整冷启动胜率。

### 6.4 训练决策与负结果

- 有效：仅前 50 轮有效；继续训练（`grpo_more2`）退化到 5526/384。
- 负结果：horizon 128（4213/282）、curriculum h64（3412/320）、DAgger、GRPO late（6710/486）、polish（7735/614）、adapter soup（5148/397）、r=64（6030/486）、56k 新数据（5243/410，5 局）均未超过 8190。
- 平台判断：0.8B + r=32 在现有数据/奖励下已接近上限，瓶颈是每步准确率与长序列误差累积；分阶段准确率最弱在 100–200 步、128–256 块（0.547），2048 状态标签准确率反而最高（0.672）。

## 7. 最佳模型成绩（固定种子 10000+）

### 7.1 纯模型 10 局（seeds 10000–10009）

| 指标 | 值 |
|---|---:|
| 平均分 | **8190.4** |
| 中位数 / 最小 / 最大 / 标准差 | 8496 / 1728 / 12840 / 3416.1 |
| 最大块均值 / 中位数 | **601.6 / 512** |
| 到 256 / 512 / 1024 / 2048 | **90% / 80% / 30% / 0%** |
| 平均步数 / 非法率 | 543.0 / 0% |
| 耗时 | 44.5 s/局，81.9 ms/步 |

单局：3872、12608、6956、1728、9072、9140、7920、12840、11220、6548；最大块：256、1024、512、128、512、512、512、1024、1024、512。

### 7.2 纯模型 20 局复测（seeds 10000–10019）

| 指标 | 值 |
|---|---:|
| 平均分 | **7517.2** |
| 中位数 / 最小 / 最大 / 标准差 | 7286 / 1728 / 15508 / 3648.8 |
| 最大块均值 / 中位数 | **563.2 / 512** |
| 到 256 / 512 / 1024 / 2048 | **90% / 75% / 25% / 0%** |
| 平均步数 / 非法率 | 504.5 / 0% |
| 耗时 | 40.1 s/局，79.5 ms/步 |
| 最大块分布 | 128×2、256×3、512×10、1024×5 |

更广泛实盘分布约 512 : 256 : 128 = 6 : 3 : 1，1024 为偶发尾部，2048 未达成。

### 7.3 横向对比

| 模式 / 模型 | 局数 | 平均分 | 最大块均值 | 到 1024 | 到 2048 |
|---|---:|---:|---:|---:|---:|
| 默认纯净 `Qwen/Qwen3.5-0.8B` | 单局截图 | 1808 | 128 | 0% | 0% |
| 初始 SFT smoke `sft_v5` | 2 | 1822 | 128 | 0% | 0% |
| 最佳 SFT `sft_more_4ep` | 10 | 5845.6 | 460.8 | 10% | 0% |
| **最佳纯模型 `Qwen3.5-0.8B-2048-Best`** | 10 | **8190.4** | **601.6** | **30%** | 0% |
| **最佳纯模型（20 局复测）** | 20 | **7517.2** | **563.2** | **25%** | 0% |
| Hybrid（最佳模型 + d2，阈值 0.55） | 10 | **12699.2** | **947.2** | **70%** | **10%** |
| random 基线 | 3 | 1241.3 | 149.3 | 0% | 0% |
| greedy 基线 | 3 | 8357.3 | 682.7 | 33% | 0% |
| expectimax d2 教师 | 3 | 25664 | 1706.7 | 100% | 67% |

### 7.4 相对提升（以默认纯净模型约 1808 / 128 为基准，单局证据，仅作近似）

- 最佳纯模型 10 局平均分 8190 vs ~1808：约 **4.5 倍（+350%）**；20 局 7517：约 **4.2 倍（+316%）**。
- 最大块均值 601.6 vs 128：约 **4.7 倍**（中位数 512，为 4 倍、2 次翻倍）。
- 1024 达成率：0% → 25%–30%。
- Hybrid：平均分 12699 vs ~1808 约 **7.0 倍（+602%）**；中位数最大块 1024（8 倍）。

## 8. 复现命令

```powershell
# 纯模型 20 局评估
.\run.ps1 scripts\eval\evaluate.py --model models\deployed\Qwen3.5-0.8B-2048-Best --games 20

# Hybrid 评估
.\run.ps1 scripts\eval\evaluate.py --agent hybrid --model models\deployed\Qwen3.5-0.8B-2048-Best `
  --depth 2 --hybrid-threshold 0.55 --games 10

# SFT / GRPO
.\run.ps1 scripts\train\train_sft.py --config configs\sft\sft_base.yaml
.\run.ps1 scripts\train\train_grpo.py --config configs\grpo\grpo_base.yaml
```

## 9. 记录文件索引

| 路径 | 内容 |
|---|---|
| `records/grpo_more/metrics.csv` | GRPO 50 轮逐轮完整指标（loss、KL、entropy、奖励分量、动作分布、耗时等） |
| `records/grpo_more/episodes.jsonl` | 800 条 rollout episode 记录 + 第 50 轮 eval |
| `records/grpo_more/eval_it50.json` | GRPO 训练内第 50 轮 5 局评估 |
| `models/adapters/grpo_more_best/adapter_config.json` | 最佳 GRPO adapter 配置 |
| `models/adapters/sft_more_4ep/sft_metrics.jsonl` | SFT 逐 step 日志（loss、grad_norm、lr、samples/s） |
| `models/adapters/sft_more_4ep/sft_summary.json` | SFT 最终 probe 指标与 summary |
| `outputs/eval/` | 全部实验评估记录（SFT/GRPO/Hybrid/基线） |
| `docs/MODELS.md` | 全模型/checkpoint 清单与超参记录 |
| `docs/baseline_pure_single_game.png` | 官方纯净模型单局截图（1808 分 / 128 块） |
| `TECHNICAL.md` / `README.md` | 项目原始技术报告与说明 |
