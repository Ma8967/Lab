# models（训练套件）

本目录在训练套件中只保留底座的 `config.json`、`tokenizer_config.json`、`merges.txt`、`vocab.json` 等轻量文件，**不包含 1.7GB 底座权重**，以便训练套件体积可控。

开始训练前请先下载 Qwen3.5-0.8B 底座权重：

```powershell
pip install huggingface_hub
huggingface-cli download Qwen/Qwen3.5-0.8B --local-dir models\base\Qwen3.5-0.8B
```

下载完成后 `models\base\Qwen3.5-0.8B\model.safetensors-00001-of-00001.safetensors` 应存在（约 1.75 GB，SHA256：`04b1c301231dd422b8860db31311ab2721511346a32cb1e079c4c4e5f1fe4696`）。

训练脚本的输出默认写到 `outputs/checkpoints/`，可直接用 adapter 目录评估，无需先合并成完整模型：

- SFT 产物：`outputs/checkpoints/sft/sft_more_4ep/`
- GRPO 产物：`outputs/checkpoints/grpo/grpo_best/best/`

如需使用作者已训练好的最佳模型/adapter 做对照，可从发布包或 GitHub Release 获取后放到以下相对路径：

```text
models/deployed/Qwen3.5-0.8B-2048-Best/   # 最佳合并模型（1.63 GiB）
models/adapters/sft_more_4ep/             # 最佳 SFT adapter
models/adapters/grpo_more_best/           # 最佳 GRPO adapter
```

加载方式仍为：

```python
from unsloth import FastVisionModel

model, tokenizer = FastVisionModel.from_pretrained(
    "outputs/checkpoints/grpo/grpo_best/best",  # 或合并后的完整模型目录
    max_seq_length=160,
    load_in_4bit=False,
)
FastVisionModel.for_inference(model)
```
