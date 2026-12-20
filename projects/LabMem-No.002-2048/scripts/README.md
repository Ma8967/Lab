# scripts

| 目录 | 脚本 | 用途 |
|---|---|---|
| `train/` | `train_sft.py`, `train_grpo.py` | SFT / GRPO 训练入口 |
| `data/` | `generate_sft.py`, `generate_dagger.py`, `prepare_sft.py`, `make_late_buffer.py` | 教师数据生成、清洗均衡、GRPO 起点筛选 |
| `eval/` | `evaluate.py`, `baselines.py`, `play.py` | 固定种子评估、基线、终端观战 |
| `gui/` | `gui_lab.py`, `gui_2048.py`, `model_server.py` | 模型实验室 GUI、简化 GUI、HTTP `/move` 服务 |
| `tools/` | `check_env.py`, `smoke_test.py`, `bench_train.py`, `soup_adapters.py`, `build_hybrid_package.py` | 环境检查、冒烟测试、训练基准、LoRA 平均、Hybrid 打包 |
| `diagnostics/` | `debug_*.py` | 训练调试辅助脚本 |

常用入口（项目根目录）：

```powershell
# 环境检查
.\run.ps1 scripts\tools\check_env.py

# 最佳配方训练（四步，完整流程见根目录 README.md）
.\run.ps1 scripts\train\train_sft.py --config configs\sft\01_sft_28k_2ep.yaml
.\run.ps1 scripts\train\train_sft.py --config configs\sft\02_sft_28k_3ep_resume.yaml
.\run.ps1 scripts\train\train_sft.py --config configs\sft\03_sft_42k_resume.yaml
.\run.ps1 scripts\train\train_grpo.py --config configs\grpo\grpo_best_recipe.yaml

# 评估训练产物（adapter 目录可直接评估）
.\run.ps1 scripts\eval\evaluate.py --model outputs\checkpoints\grpo\grpo_best\best --games 20
.\run.ps1 scripts\eval\evaluate.py --agent hybrid --model outputs\checkpoints\grpo\grpo_best\best `
  --depth 2 --hybrid-threshold 0.55 --games 10
.\run.ps1 scripts\eval\play.py --model outputs\checkpoints\grpo\grpo_best\best --delay 0.2

# GUI（模型实验室）
.\run.ps1 scripts\gui\gui_lab.py --model outputs\checkpoints\grpo\grpo_best\best --autostart
```

所有脚本的 `ROOT` 都是 `scripts/<category>/xxx.py -> parents[2]`，直接在当前目录运行即可。
