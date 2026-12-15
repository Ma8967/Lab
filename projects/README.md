# projects

这里存放各个项目的文件。

## 命名规则

每个项目一个文件夹，目录名与 `CATALOG.md` 中的编号对应：

```text
LabMem-No.XXX-项目名/
```

例如：

```text
LabMem-No.001-项目1/
*LabMem-No.002-有AI参与的项目2/
```

> 有 AI 参与的项目，在目录名前加 `*`，同时记得在 `CATALOG.md` 中同步标注。

## 单个项目建议结构

```text
LabMem-No.XXX-项目名/
├── README.md      # 项目说明（是什么、怎么用、涉及哪些 AI 内容）
├── assets/        # 图片、示例、资源文件
└── ...            # 源码 / 工程文件
```

## 新增项目步骤

1. 在 `projects/` 下新建对应文件夹；
2. 在 `CATALOG.md` 的「项目列表」中按顺序添加一行；
3. 在项目文件夹中补一个 `README.md` 说明用途。
