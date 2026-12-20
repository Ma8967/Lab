# configs

本训练套件只保留可直接复现最佳模型的 4 个配置：

| 配置 | 阶段 | 说明 | 前置依赖 |
|---|---|---|---|
| `sft/01_sft_28k_2ep.yaml` | Step 1 | 28k 均衡数据训练 2 epochs，lr 2e-4 | `models/base/Qwen3.5-0.8B` |
| `sft/02_sft_28k_3ep_resume.yaml` | Step 2 | 从 Step 1 续训 1 epoch，lr 1e-4 | `outputs/checkpoints/sft/sft_28k_2ep` |
| `sft/03_sft_42k_resume.yaml` | Step 3 | 从 Step 2 在 42k 数据续训 1 epoch，lr 5e-5 → 最佳 SFT | `outputs/checkpoints/sft/sft_28k_3ep` |
| `grpo/grpo_best_recipe.yaml` | Step 4 | 从最佳 SFT 出发 50 轮 GRPO → 最佳纯模型 | `outputs/checkpoints/sft/sft_more_4ep` |

运行命令（在项目根目录，即本套件文件夹）：

```powershell
.\run.ps1 scripts\train\train_sft.py --config configs\sft\01_sft_28k_2ep.yaml
.\run.ps1 scripts\train\train_sft.py --config configs\sft\02_sft_28k_3ep_resume.yaml
.\run.ps1 scripts\train\train_sft.py --config configs\sft\03_sft_42k_resume.yaml
.\run.ps1 scripts\train\train_grpo.py --config configs\grpo\grpo_best_recipe.yaml
```

`out_dir` 指向 `outputs/checkpoints/...`，脚本会自动创建目录。历史负结果实验（polish / r64 / DAgger / 56k 扩展等）的参数与结论见 `TECHNICAL.md` 与 `docs/MODELS.md`。
