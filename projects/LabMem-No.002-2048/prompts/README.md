# 2048 提示词（Unsloth 客户端 / 任意聊天客户端）

## 用法

1. **System prompt** 粘贴 `2048_system_prompt.txt` 的内容。
2. 每一轮把当前棋盘填进 `2048_user_template.txt`，作为 user 消息发送。
3. 只取回复里的第一个 `U` / `D` / `L` / `R` 作为动作。
4. 用游戏引擎执行动作、生成新棋盘，再发下一轮。

## 推荐参数

| 参数 | 值 |
|---|---|
| thinking | 关闭（`enable_thinking=False`） |
| temperature | 0（稳定）或 0.1~0.2（增加多样性） |
| max tokens | 1~4 |
| 输出约束 | 只允许四个动作 token（若客户端支持） |

## 棋盘编码

| 符号 | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | ... | 17 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 方块 | 空 | 2 | 4 | 8 | 16 | 32 | 64 | 128 | 256 | 512 | 1024 | 2048 | 4096 | ... | 131072 |

`Board` 是 4 行、每行 4 个数字；`Legal` 是当前合法动作；`Move` 是步数，`Score` 是当前分数。

## 示例（第一轮）

System：

```text
2048. Cell = log2(tile): 0 empty, 1=2, 2=4, 3=8, 10=1024, 11=2048, 12=4096. Slide all tiles U/D/L/R; equal tiles merge once. Reply one letter.
```

User：

```text
Board:
0 0 0 2
0 1 0 0
0 0 0 0
0 0 0 0
Legal: U D L R
Move 0  Score 0
```

Assistant 期望输出：

```text
R
```

## 说明

- 这套提示词就是微调时使用的格式；纯净模型也能用同一套提示词，只是它没有经过 2048 数据训练。
- 不要追加“请解释”“输出 JSON”等额外要求；模型只输出一个字母时最稳。
- 如果你用 HTTP 服务（`scripts/gui/model_server.py`），客户端只需发送
  `{"board":[...],"score":...,"steps":...}`，服务端已经处理好提示词和合法动作掩码。
