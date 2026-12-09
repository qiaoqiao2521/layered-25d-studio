# PROJECT.md — layered-25d-studio

## 目标
把 2.5D 分层立绘相关的三类高频产物沉淀为一套**角色无关、配置驱动、可离线复现、带量化门禁**的通用工具仓：
1. `l25d preview`：本地离线交互深度图 + 法线图视差/扫光验货台（支持拖拽换图与预装打包）。
2. `l25d flowcard`：任意立绘一键生成实体流麻收藏卡（Blender Cycles 4 秒循环 `.blend` + 单文件离线交互 HTML + 自动化 QA）。
3. `l25d live2d`：任意标准分层立绘一键生成可编辑 Blender 2.5D 演出人偶（原画配准、原生分组 PSD、配音口型、120 Hz 发束惯性、EEVEE 成片与验收板）。

## 当前状态
- `v0.1.0` 已完成三条通用管线实现、8 项单测与真实端到端测试全绿（含 Blender 4.5.3 LTS Cycles/EEVEE、原生 PSD 逐像素 + ImageMagick 独立回读、本地 Chrome/Playwright 离线验收），并以只读方式通过外部多图层角色真实素材的全链路回归验证。
- 默认目标环境：Linux + Python 3.10+ + Blender 4.5.3 LTS + Node.js + 本机 Chrome/Playwright + ImageMagick（可选复核）。
