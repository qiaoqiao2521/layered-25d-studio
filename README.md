# layered-25d-studio

面向分层插画的 **2.5D 制作工具与方法库**。从同一张立绘出发，可以检查深度与光照、制作实体收藏卡、绑定可编辑角色，或按参考视频制作短片。肢体大动作、多层摄影和实时角色共用画布坐标与图层遮挡的约定。

## 30 秒看见实际效果

**Moon Gate · 月门**：用本仓库的离线验货台，将同一份原创几何图稿与深度图变成可交互的 2.5D 画面。前后景产生相对位移，法线参与实时扫光，原图与合成可同屏核对。

[![Moon Gate：实际 WebGL2 视差与光照演示](examples/moon-gate/demo.gif)](examples/moon-gate/demo.mp4)

- **[播放 30 秒实录（MP4）](examples/moon-gate/demo.mp4)**：原生浏览器界面，依次展示原图、视差扫光、深度图、法线图和分屏比较；无后期特效。
- **[下载离线交互样例（HTML）](examples/moon-gate/inspector.html)**：打开文件页后选择 Download raw file，保存并用浏览器打开。预装图层，不需要安装本仓库、上传素材或联网。移动鼠标扫光，按 1–5 切换检查视图。
- [复现步骤、原始图层与验证回执](examples/moon-gate/README.md) · [反馈问题及商业合作／授权咨询](https://github.com/qiaoqiao2521/layered-25d-studio/issues)

该样例为原创几何测试图稿和 `l25d preview` 实际 WebGL2 输出，不是实拍、客户成片或 Blender 角色动画。实体流麻卡与 Live2D 人偶的独立入口见下表。

## 按制作目标进入

| 想做什么 | 当前可用内容 | 入口 |
| --- | --- | --- |
| 检查深度、法线和光照 | 可运行的离线网页验货台 | [`l25d preview`](src/layered25d/preview/build_inspector.py) |
| 制作实体流麻卡和交互预览 | 可运行的 Blender / HTML 管线 | [`l25d flowcard` 配置样例](templates/flowcard.example.json) |
| 把已拆层的立绘绑成演出人偶 | 可运行的 PSD、时码、发束动力学与 Blender 管线 | [`l25d live2d` 配置样例](templates/live2d_rig.example.json) |
| 按原片保住脸型、表演与运镜 | 正式制作流程，含最难近景试片、局部返修和成片验收 | [角色参考片制作与验收](docs/character-reference-workflow.md) · [若娜瓦复刻案例](docs/cases/ronova-vertical.md) |
| 做大幅抬手、迈步和近景穿插 | 肢体 IK 与多层舞台的设计和验收样例，附可运行的现有投影计算 | [肢体动画与多层摄影](docs/studies/ik-and-multiplane.md) |
| 为网页或直播角色设计眼、发和遮挡 | 已核对的外部角色包与物理实现，供实时后端设计参考 | [LangCore 工程借鉴](docs/studies/langcore-live2d.md) |

## 现有制作工具

1. **深度图 + 法线图离线交互验货台（`l25d preview`）**
   - 纯本地零外网（严格 CSP），WebGL2 视差浮雕 + 法线手电筒光照（无 WebGL2 时自动回落 Canvas2D）。
   - 支持直接生成通用拖拽工作台，也支持将原图 + 灰度/彩虹深度图 + 法线图（留空自动由深度推导法线）打包成单文件离线 HTML。
   - 快捷键：`1–5` 切换视图（合成 / 原图 / 深度 / 法线 / 左右分屏），`F` 开关手电筒，`R` 复位。

2. **实体流麻收藏卡管线（`l25d flowcard`）**
   - 只需一份角色 JSON 配置（参考 `templates/flowcard.example.json`）+ 透明立绘（1 态静态或 3 态眨眼），自动生成：
     - 程序化金属边框、背印、前后衍射箔片与面部防眩光蒙版
     - 120 Hz 双腔阻尼流体粒子轨迹（含 SDF 边界与面部避让椭圆约束、首尾闭环验证）
     - Blender 4.5+ Cycles 物理 7 层金属卡壳 + 4 秒循环工程（F1–96 闭环，F121 背面，F130 侧边厚度）与 8 格 QA 验收板
     - 单文件离线交互 HTML（无损 WebP + 子集 WOFF 内嵌，Canvas 166 粒实时重力流麻）与本机 Chrome/Playwright 自动化离线验收。

3. **Blender 2.5D Live2D 演出人偶管线（`l25d live2d`）**
   - **明确入口边界**：以「已注册透明分层包 `art/manifest.json` + `rig_spec.json`」作为入口，不强行用粗糙自动抠图破坏原画五官。
   - 全自动执行：
     - 零 `psd_tools` 依赖的 8-bit sRGB 分组 RGBA PSD 写入 + 原生逐像素回读验收（含可选 ImageMagick 第三方校验）
     - 干声响度归一化 + 中文/英文自动口型时码 + BGM 闪避混音
     - 120 Hz N 束发丝阻尼物理求解 + 眨眼/挑眉/口型/镜头编排
     - Blender 4.5+ 透视补偿 ArtMesh 绑定、眼白固定孔径 UV 裁剪、自定义属性驱动器、3 场景（Dialogue / Idle / Registration）及亚像素配准门禁。

## 快速开始

```bash
# 1. 环境自检（Blender 4.5+ / Chrome / Playwright / ImageMagick / 字体）
PYTHONPATH=src python3 -m layered25d.cli doctor

# 2. 生成离线深度/法线验货工作台（可本地拖拽任意原图/深度图/法线图）
PYTHONPATH=src python3 -m layered25d.cli preview \
  --out ./out/depth_normal_workbench.html \
  --verify

# 3. 按配置一键生成流麻收藏卡（Blender Cycles + 离线交互 HTML + 双端验收）
PYTHONPATH=src python3 -m layered25d.cli flowcard \
  --spec templates/flowcard.example.json \
  --out-dir ./out/my_flowcard \
  --render-qa --verify-web

# 4. 按配置一键生成 Live2D 2.5D 人偶（PSD + 120Hz 物理 + Blender 绑定 + EEVEE QA）
PYTHONPATH=src python3 -m layered25d.cli live2d \
  --spec templates/live2d_rig.example.json \
  --out-dir ./out/my_live2d \
  --render-qa
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 开源协议与商业许可

- 本项目源码以 **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)** 开源发布：允许个人与商业使用，但任何修改后的分发或通过网络向第三方提供服务（包括 SaaS / 在线生成平台）均须按 AGPL-3.0 开源对应完整源代码并保留版权声明。
- 如需在闭源商业软件、私有云服务或商业定制交付中免除 AGPL-3.0 开源义务，请联系版权方获取单独的商业授权许可（[公开咨询入口](https://github.com/qiaoqiao2521/layered-25d-studio/issues)，请勿提交客户私有素材或凭据）。
- **生成产物与第三方字体边界**：用户使用本工具处理自有原画生成的图像、视频与工程文件，其美术版权归属原作者；若离线流麻卡 HTML 启用了系统字体子集内嵌（如 Noto 字体），所嵌字体子集遵循对应字体原始许可（如 SIL OFL 1.1）。
