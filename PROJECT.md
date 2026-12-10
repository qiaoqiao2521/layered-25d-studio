# PROJECT.md — layered-25d-studio

## 目标
围绕分层插画建设综合性 2.5D 制作仓。可执行工具、创作流程与技术研究分别标注成熟度，共用可追溯的原画、画布坐标、图层顺序与验收参考。当前有三条配置驱动的制作管线。
1. `l25d preview`：本地离线交互深度图 + 法线图视差/扫光验货台（支持拖拽换图与预装打包）。
2. `l25d flowcard`：任意立绘一键生成实体流麻收藏卡（Blender Cycles 4 秒循环 `.blend` + 单文件离线交互 HTML + 自动化 QA）。
3. `l25d live2d`：任意标准分层立绘一键生成可编辑 Blender 2.5D 演出人偶（原画配准、原生分组 PSD、配音口型、120 Hz 发束惯性、EEVEE 成片与验收板）。

## 制作与研究方向

- **角色短片**沿用[参考片制作流程](docs/character-reference-workflow.md)。保留原片时间基准、角色母版和各镜头的同帧对照。
- **肢体动画与镜头舞台**从目标点驱动的两段肢体和前中后景遮挡入手。已有相机配准函数可复用，约束三角网格、双骨骼 IK 和通用多层镜头编排属于扩展设计。[设计与验收样例](docs/studies/ik-and-multiplane.md)
- **实时角色**研究与离线成片共用哪些图层和参数。网页已有验画与流麻卡交互，角色的 Web 运行时另作研发。[实时角色参考](docs/studies/langcore-live2d.md)

## 当前状态
- `v0.1.0` 已完成三条通用管线实现、8 项单测与真实端到端测试全绿（含 Blender 4.5.3 LTS Cycles/EEVEE、原生 PSD 逐像素 + ImageMagick 独立回读、本地 Chrome/Playwright 离线验收），并以只读方式通过外部多图层角色真实素材的全链路回归验证。
- 默认目标环境：Linux + Python 3.10+ + Blender 4.5.3 LTS + Node.js + 本机 Chrome/Playwright + ImageMagick（可选复核）。
