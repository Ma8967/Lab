# data

本训练套件保留最佳配方所需的核心数据集 + 全部原始教师轨迹。

## datasets

| 目录 | 规模 | 对局数 | 说明 |
|---|---:|---:|---|
| **`sft_28k_d2_40_balanced`** | **28,000**（train 27,268 / val 732） | 40 | 最佳配方 SFT Step 1–2 使用，7 桶 × 4,000 均衡 |
| **`sft_42k_more`** | **42,000**（train 41,652 / val 348） | 129 | 最佳配方 SFT Step 3 + GRPO replay buffer，7 桶 × 6,000 均衡 |

每个数据集包含 `train.jsonl`、`val.jsonl`、`stats.json`；切分按 game，避免同局泄漏。

单条记录字段：`ts`、`game_id`、`seed`、`step`、`board`（16 个 log2 指数，空格=0，1=2，…）、`score`、`legal`、`action`（U/D/L/R）、`action_legal`、`teacher_raw`、`teacher_model`、`final_max_tile`、`final_score`、`game_steps`。

## buffers

- `buffers/late_512plus.jsonl`：从 `sft_42k_more` 筛出的 14,320 条 512+ 中后盘状态，用于历史 late/polish 实验。

## raw

全部原始教师轨迹（约 150 MB），可用于重新执行清洗/均衡生成自己的数据集：

| 目录 | 内容 |
|---|---|
| `raw/d2/d2_40` | 40 局 d2 |
| `raw/d2/d2_more_01..05` | 第二批 5 组 d2 对局 |
| `raw/d2/d2_extra_01..08` | 新增 200 局（8 进程并行生成，262,274 状态） |
| `raw/d2/d2_v1` | 最早 d2 教师数据 |
| `raw/d2/d2_pilot` | 2 局速度测试 |
| `raw/dagger/dagger_balanced` | DAgger 早期数据 |
| `raw/dagger/dagger_r2` | DAgger 第二轮数据 |

每个 run 目录包含 `states.jsonl`、`games.jsonl`、`stats.json`。

## 重新生成数据集

```powershell
# 重新清洗/均衡（示例）
.\run.ps1 scripts\data\prepare_sft.py data\raw\d2\d2_40 data\raw\d2\d2_more_01 `
  --out data\datasets\sft_42k_more --target-per-bucket 6000

# 重新生成教师轨迹（示例：8 个进程各 25 局）
1..8 | ForEach-Object {
  .\run.ps1 scripts\data\generate_sft.py --teacher heuristic --games 25 `
    --concurrency 1 --seed-offset (1000 + $_ * 100) `
    --out "data\raw\d2\d2_extra_0$_"
}
```

历史实验数据集（DAgger、56k 扩展、未均衡反例等）未包含，可由上述脚本从 `raw/` 重建。
