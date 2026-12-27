# layered-25d-studio

把一张分层插画变成可检查、可收藏、可演出的 2.5D 作品。一个命令行工具覆盖四件事：离线查看深度与法线、制作实体流麻收藏卡、把 PSD 立绘绑成 Live2D 风格人偶，以及按参考视频复刻角色镜头。

## 用一张立绘能做什么

| 目标 | 命令 | 产出 |
| --- | --- | --- |
| 检查深度、法线与视差 | `l25d preview` | 单文件离线 WebGL2 验货页：视差浮雕、边缘风险诊断与多种法线布光，无 WebGL2 时自动回落 Canvas2D |
| 制作实体流麻卡 | `l25d flowcard` | 程序化金属边框与箔片、120 Hz 流体粒子、Blender Cycles 七层卡壳工程与 4 秒循环、单文件离线交互 HTML |
| 绑定可演出角色 | `l25d live2d` | 分组 RGBA PSD、中英口型时码与混音、发束阻尼物理、Blender 透视补偿绑定与 QA 渲染 |
| 复刻参考镜头 | 角色参考片工作流 | 保留脸型、表演与运镜的 2.5D 短片制作与验收方法 |

- `preview` 快捷键：`1–5` 切换合成 / 原图 / 深度 / 法线 / 分屏，`F` 开关手电筒，`R` 复位。
- `flowcard` 支持单立绘三态眨眼，以及深度层、自定义边框 / 背印、浮雕高度图等可选素材。
- `live2d` 从已注册的透明分层包 `art/manifest.json` 与 `rig_spec.json` 开始，不自动抠图，避免破坏原画五官。

## 快速开始

需要 Python 3.10+。生成流麻卡、Live2D 人偶和 QA 渲染另需 Blender 4.5+、Chrome / Playwright、ImageMagick 与所需字体，可先用 `l25d doctor` 检查。

```sh
python3 -m pip install -e .
l25d doctor
l25d preview --out ./out/depth_normal_workbench.html --verify
```

其他工具按配置运行（`templates/` 中的示例配置使用占位立绘路径，复制后替换成自己的透明立绘即可）：

```sh
l25d flowcard --spec templates/flowcard.example.json --out-dir ./out/my_flowcard --render-qa --verify-web
l25d live2d --spec templates/live2d_rig.example.json --out-dir ./out/my_live2d --render-qa
```

## 案例与开发文档

- 制作与验收：[角色参考片制作流程](docs/character-reference-workflow.md) · [若娜瓦竖片复刻案例](docs/cases/ronova-vertical.md)
- 设计参考：[肢体 IK 与多层摄影](docs/studies/ik-and-multiplane.md) · [LangCore 实时角色实现](docs/studies/langcore-live2d.md)
- 运行测试：`PYTHONPATH=src python3 -m pytest -q`（或 `PYTHONPATH=src python3 -m unittest discover -s tests`）
- 许可以 [AGPL-3.0](LICENSE) 开源；生成的美术产物版权归原作者，内嵌字体子集遵循原字体许可。
