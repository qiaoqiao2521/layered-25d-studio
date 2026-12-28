# layered-25d-studio

把同一张分层插画做成可检查、可收藏、可演出的 2.5D 作品：先在离线验货台看清深度与光照，再一键生成实体流麻收藏卡、可绑定的 Live2D 风格演出人偶，或按参考片复刻角色镜头。

`Python 3.10+ · WebGL2 离线验货台 · Blender 4.5+ Cycles 流麻与人偶管线 · AGPL-3.0`

![layered-25d-studio 离线 WebGL2 深度与法线交互验货台](docs/images/01-depth-normal-workbench.webp)

## 为什么使用 layered-25d-studio

把单张插画转成 2.5D 时，真正费时间的问题往往在出片后才暴露：人物边缘和发丝在视差倾斜时被撕裂，深度断层处露出背景空洞，法线布光一换就发现五官立体感不对。传统流程还要在 Blender、PSD、粒子脚本、音频口型和网页预览之间反复导图，实体流麻卡与 Live2D 风格演出常常靠多个软件手工拼装，改一处就要整条重来。

layered-25d-studio 把这些环节收进一个本地命令行工具：

- **提前发现问题**：`l25d preview` 生成严格零外网的单文件验货台，把深度断层遮挡风险、法线布光与 `1–5` 分屏对照放在同一个交互视口里。
- **保护原画五官**：所有验货页与流麻交互 HTML 都是纯本地离线文件，原图和立绘不上传、不联网；Live2D 人偶从已拆好的透明分层包开始，不用粗糙自动抠图重画五官。
- **保留可复用的制作资产**：流麻卡不只是渲染图，还同时产出 Blender Cycles 物理工程、离线交互网页和 8 格 QA 验收板；人偶则产出分组 PSD、口型时码、发束物理数据与可继续编辑的 Blender 工程。

## 四大创作管线与产品功能导览

| 创作目标 | 入口 | 主要产出 |
| --- | --- | --- |
| 检查深度、法线与视差 | `l25d preview` | 单文件离线 WebGL2 验货台：视差浮雕、琥珀色遮挡风险诊断、手电筒布光与 Canvas2D 回退 |
| 制作实体流麻收藏卡 | `l25d flowcard` | 程序化金属边框与衍射箔片、120 Hz 流体粒子、Blender Cycles 七层卡壳与 4 秒循环、离线交互 HTML |
| 绑定可演出角色人偶 | `l25d live2d` | 分组 RGBA PSD、中英口型时码与 BGM 混音、120 Hz 发束物理、Blender 透视补偿绑定与三场景 QA |
| 复刻参考片角色镜头 | [角色参考片流程](docs/character-reference-workflow.md) | 保住脸型、表演与运镜的定妆、最难近景试片、局部返修与成片验收方法库 |

### 深度与法线离线交互验货台 `l25d preview`

面向原画师和 2.5D 分镜师的第一道窗口。生成的单个 HTML 文件内嵌模板、脚本与无损 WebP 素材，页面带严格 CSP（`default-src 'none'`，禁止任何网络连接），双击即可离线打开。

- **两种使用方式**：直接生成空载通用拖拽工作台，把原图、深度图和法线图拖进页面即可；也可以用 `--image`、`--depth`、`--normal` 预打包素材。文件名含 `depth` / `normal` 时会自动归位到对应槽位；没有法线图时，由多尺度深度梯度自动推导法线（`--normal-strength` 默认 `3.2`，可用 `--invert-depth` 反转远近）。
- **WebGL2 视差浮雕**：鼠标拖动或自动摇镜时按深度图产生 2.5D 视差，可调视差强度、最大倾角和焦平面深度；浏览器不支持 WebGL2 或上下文丢失时自动回落到 Canvas2D 二维参考预览。
- **遮挡风险诊断（`E`）**：打开后以琥珀色标出图内真实深度断层在倾斜时可能露出的区域，帮助在正式绑定或动画前发现边缘撕裂点；画幅越界不会被误报成遮挡。
- **法线手电筒布光（`F`）**：支持点光、平行扫光、轮廓光三种模式，可调主光强度、光源高度、高光光泽与环境底光，并内置影棚暖白、鎏金侧光、冷青轮廓、绯红氛围四组光色预设。
- **五视图分屏（`1–5`）与复位（`R`）**：一键切换合成视差 + 光照、仅原图、深度图、法线图以及左右分屏（左原图 / 右视差光照），方便逐通道核对。
- **可视化验收**：`--verify` 调用本机 Node、Chrome 与 Playwright 无头截图核对页面与交互，并输出构建回执（文件大小、SHA-256、预装槽位与深度元数据）。

### 实体流麻收藏卡管线 `l25d flowcard`

从一份角色 JSON 配置和透明立绘出发，同时生成可打印级的实体收藏卡交互样机与完整 Blender 物理工程。

- **灵活立绘输入**：支持 1 态静态立绘，或 `portrait_open / portrait_half / portrait_closed` 三态眨眼立绘；可配置裁切区域、缩放、偏移，以及面部中心与半径坐标。
- **程序化卡面美术**：自动绘制金属边框刻度、正反面文字与背印、前后衍射箔片、珠光底纹与装饰粒子分布，并在前层衍射箔片和粒子区域上叠加面部防眩光蒙版，保证角色脸部干净通透。
- **120 Hz 双腔阻尼流体粒子**：在前后两个流麻腔室内求解带阻尼的流体粒子轨迹，用窗口 SDF 边界约束容器并叠加椭圆面部避让约束；输出前校验首尾周期闭合误差、最小面部余量与最小腔壁余量，不合格会直接报告。
- **Blender 4.5+ Cycles 物理卡壳**：生成含 7 层金属与光学夹层的相机工程（车削拉丝金属边框、漆封、碳纤背板、前后衍射箔、注册好的立绘画片与浮雕高度层），默认 4 秒循环（F1–F96 为首尾闭合循环，F121 背面，F130 侧边厚度）。`--render-qa` 渲染 10 张 Cycles 诊断帧并拼成 8 格 QA 验收板（含面部防眩光开/关对照、流麻运动变化像素统计与循环闭合指标）。
- **单文件离线交互 HTML**：将无损 WebP 卡面与子集 WOFF 字体内嵌为单个 HTML，WebGL2 呈现珠光箔片随倾斜流动的效果，可回落 Canvas2D；`--verify-web` 用本机 Chrome / Playwright 做离线打开与交互验收。只需网页样机时可加 `--skip-blender`。
- **V2 高级分层能力**：配置中可选 `depth_rear / depth_front`（与原图共用画幅的透明后景层与前发丝 / 装饰层，形成真实深度层次）、`custom_border / custom_back`（自定义透明边框与背印）、`emboss_height`（灰度浮雕高度图，用于金属表面微结构，不会替换原图图层）。

### Blender 2.5D 演出人偶管线 `l25d live2d`

把已经拆分好的分层立绘变成可眨眼、可说话、可摆头的 Blender 2.5D 演出人偶。

- **干净的入口边界**：以「已注册的透明分层包 `art/manifest.json` + `rig_spec.json`」作为输入，不强行自动抠图，避免二次处理毁掉原画五官。配置可直接引用现有 `templates/live2d_rig.example.json` 结构。
- **零 `psd_tools` 依赖的分组 PSD**：内置 8-bit sRGB RGBA PSD 写入与读取器，按 `psd_groups` 建立可继续在绘图软件编辑的分组图层、透明通道与剪贴关系；写完后逐像素回读比对每个图层的像素与元数据，并在检测到 ImageMagick 时追加第三方解码校验。
- **音频、口型与混音**：给定干声 WAV 时，自动做响度归一化、按帧提取能量与 RMS，并根据中文 / 英文台词生成 A/E/I/O/U 口型时码（安装 `pypinyin` 时按拼音映射，否则使用确定性分布）；同时把语音包络映射为 BGM 闪避增益并输出立体声混音。
- **120 Hz 发束与表演编排**：每束发丝用「发根 / 中段 / 发梢」三个锚点定义，独立配置固有频率、阻尼比、惯性耦合、阵风幅度与相位，以 120 Hz 求解阻尼物理；再编排眨眼、挑眉、口型开合与镜头推拉。
- **Blender 4.5+ 透视补偿绑定**：在 EEVEE Next 中建立带透视补偿的 ArtMesh 绑定、双眼同步闭合与眼裂遮罩、下颌及下脸连动形态键，以及自定义属性驱动器（`eye_L/R`、`brow_L/R`、`jaw_open`、`gaze_x/y`、发束物理等）。工程包含 DIALOGUE、IDLE、REGISTRATION 三个场景，`--render-qa` 输出关键帧与亚像素配准门禁报告。

### 角色参考片复刻与制作方法库

文档沉淀了从参考视频到最终成片的完整制作与验收方法，不依赖软件黑盒：

- [角色参考片制作与验收流程](docs/character-reference-workflow.md)：先定镜头与定妆坐标，先做最容易暴露问题的近景，再做局部修订和全片交付；附一次近景返修的实测记录（眼线至颏尖比例从 `1.07` 掉到 `0.96` 的短脸问题如何用同帧比例查出）。
- [若娜瓦竖屏复刻案例](docs/cases/ronova-vertical.md)：24 层画片如何拆分与注册到同一画布、R01 到 R11 共 11 个编号版本的改动与测量、420 帧 14 秒成片的收工核验。
- [肢体 IK 与多层摄影](docs/studies/ik-and-multiplane.md) 与 [LangCore 实时角色实现参考](docs/studies/langcore-live2d.md)：大幅抬手、迈步、近景穿插以及眼、发、遮挡的实时后端设计参考。

## 快速开始

需要 Python 3.10+。`preview` 的构建与交互只需 Python 依赖；流麻卡与人偶工程需要本机 Blender 4.5+，自动化验收另需 Node、Chrome / Playwright、ImageMagick 与所需字体，可先运行 `l25d doctor` 查看本机探测结果。

```sh
# 1. 安装命令行工具（已包含 numpy / pillow / scipy）
python3 -m pip install -e .

# 2. 环境自检：Blender、Chrome、Playwright、ImageMagick、字体与 ffmpeg
l25d doctor

# 3. 秒出离线深度 / 法线验货台，浏览器双击打开即可拖图检查
l25d preview --out ./out/depth_normal_workbench.html

# 预打包原图 / 深度图 / 法线图，或追加无头浏览器验收
l25d preview --out ./out/depth_normal_workbench.html \
  --image art/portrait.png --depth art/depth.png --normal art/normal.png
l25d preview --out ./out/depth_normal_workbench.html --verify
```

流麻卡与人偶配置以 `templates/` 中的示例为起点（示例里的立绘与分层路径使用 `path/to/...` 占位，复制后替换成自己的素材路径）：

```sh
# 4. 一键生成流麻收藏卡：程序化卡面 + 120 Hz 粒子 + 离线 HTML + Blender 物理工程与 QA
cp templates/flowcard.example.json my_flowcard.json
l25d flowcard --spec my_flowcard.json --out-dir ./out/my_flowcard --render-qa --verify-web

# 只生成离线交互 HTML，不启动 Blender
l25d flowcard --spec my_flowcard.json --out-dir ./out/my_flowcard --skip-blender --verify-web

# 5. 一键生成 2.5D 演出人偶：分组 PSD + 发束物理 + Blender 绑定 + EEVEE QA
cp templates/live2d_rig.example.json my_live2d.json
l25d live2d --spec my_live2d.json --out-dir ./out/my_live2d --render-qa
```

示例配置见 [templates/flowcard.example.json](templates/flowcard.example.json) 与 [templates/live2d_rig.example.json](templates/live2d_rig.example.json)，完整命令行参数可直接查看 [src/layered25d/cli.py](src/layered25d/cli.py)。

## 运行环境、状态与开源许可

- **环境边界**：`l25d preview` 只需要 Python 3.10+ 与 `numpy / pillow / scipy`，不联网、不需要 Blender；`--verify` 另需 Node、Chrome / Chromium 与 Playwright。`l25d flowcard` 与 `l25d live2d` 的渲染与 QA 需要 Blender 4.5+（Cycles / EEVEE Next）；`flowcard --verify-web` 需要 Chrome / Playwright；PSD 第三方复核使用可选的 ImageMagick；离线流麻 HTML 的字体子集内嵌需要字体与可选的 `fonttools`，中文口型拼音映射可用可选依赖 `pypinyin`，音频处理使用 ffmpeg（若本机可用）。运行 `l25d doctor` 可一次看清探测结果。
- **项目状态**：当前版本 `0.2.0`，`preview`、`flowcard`、`live2d` 三个命令行管线与 V2 流麻高级分层均已可用；模板中的素材路径需要替换为你自己的透明立绘与分层包。
- **开源许可与素材边界**：本项目源码以 [AGPL-3.0](LICENSE) 开源发布。你可以用于个人与商业项目，但修改后的分发或通过网络向第三方提供服务（包括 SaaS / 在线生成平台）须按 AGPL-3.0 开源对应完整源代码并保留版权声明；如需在闭源商业软件或私有服务中免除该义务，请另行联系版权方确认商业授权。仓库内不包含个人路径、密钥或受限第三方商业素材，请只使用你拥有授权的原画与音频；使用本工具生成的图像、视频与工程文件，其美术版权归属原作者，若离线流麻 HTML 内嵌了系统字体子集（如 Noto 字体），该子集遵循对应字体的原始许可（如 SIL OFL 1.1）。

## 深入文档与开发验证

- 制作与案例：[角色参考片制作与验收](docs/character-reference-workflow.md) · [若娜瓦竖屏复刻案例](docs/cases/ronova-vertical.md) · [肢体 IK 与多层摄影](docs/studies/ik-and-multiplane.md) · [LangCore 实时角色实现参考](docs/studies/langcore-live2d.md)
- 配置样例：[流麻卡配置](templates/flowcard.example.json) · [人偶绑定配置](templates/live2d_rig.example.json)
- 主要源码入口：[命令行入口](src/layered25d/cli.py) · [离线验货台构建](src/layered25d/preview/build_inspector.py) · [流麻流体求解](src/layered25d/flowcard/particle_sim.py) · [人偶 PSD 编解码](src/layered25d/live2d/psd_codec.py)
- 运行测试：

```sh
PYTHONPATH=src python3 -m pytest -q
# 或使用标准库 unittest
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
