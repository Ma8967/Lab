# eval

| 目录 | 内容 |
|---|---|
| `sft/` | SFT 各 checkpoint 的固定种子评估 |
| `grpo/` | GRPO 各轮评估，含 `grpo-more` 与 `grpo-more-20g` |
| `hybrid/` | 模型 + d2 搜索的 Hybrid 评估 |
| `baselines/` | random / greedy / expectimax 基线 |

命名规则：`<agent>-<checkpoint>[-<games>g].jsonl` 与同名 `.summary.json`。评估默认使用 seeds 10000+，`-20g` 表示 20 局（否则通常 5 或 10 局）。

重要结果：

- `grpo/grpo-more.summary.json`：**8190.4 / 601.6**（10 局，80% 512、30% 1024）。
- `grpo/grpo-more-20g.summary.json`：**7517.2 / 563**（20 局，75% 512、25% 1024、0% 2048）。
- `hybrid/hybrid-more-10g.summary.json`：**12699.2 / 947**（70% 1024、10% 2048）。
- `sft/sft-more-4ep.summary.json`：5845.6 / 460.8。
