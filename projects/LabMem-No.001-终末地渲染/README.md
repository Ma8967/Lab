# 终末地渲染

一个 Unreal Engine 5.8 工程（`终末地.uproject`），内容位于 `Content/`

使用了GPT6.1SOL和Renderdoc进行制作

## 打开方式

1. 安装 **Unreal Engine 5.8**（工程 `EngineAssociation` 为 `5.8`）。
2. 保持本文件夹结构完整，双击 `终末地.uproject` 打开工程。
3. 默认地图为 `Content/EndfieldReconstruction/Maps/L_CharacterDetails`。

## 目录结构

```text
LabMem-No.001-终末地渲染/
├── 终末地.uproject
├── Config/
├── Content/
│   ├── character/             # 角色描边相关资产
│   ├── world/                 # baseMap.umap
│   └── EndfieldReconstruction/
│       ├── Maps/              # L_CharacterDetails.umap
│       ├── Materials/
│       ├── Meshes/
│       ├── Textures/
│       ├── Blueprints/
│       ├── Calibration/
│       └── UI/                # UI 重建资产（Materials / Textures / SplitMeshes 等）
└── README.md
```

## 注意
- 已排除 `Intermediate/`、`Saved/`、`DerivedDataCache/`，首次打开时引擎会自动重新生成。

