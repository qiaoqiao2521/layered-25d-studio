# layered-25d-studio

独立原创架构的 **2.5D 分层立绘通用工作流工具仓**，覆盖从前期验货到正式交付的三条生产管线：

1. **深度图 + 法线图离线交互验货台（`l25d preview`）**
   - 纯本地零外网（严格 CSP），WebGL2 视差浮雕、边缘风险诊断与多种法线布光（无 WebGL2 时自动回落 Canvas2D）。
   - 支持直接生成通用拖拽工作台，也支持将原图 + 灰度/彩虹深度图 + 法线图（留空时由多尺度深度梯度推导法线）打包成单文件离线 HTML。
   - 快捷键：`1–5` 切换视图（合成 / 原图 / 深度 / 法线 / 左右分屏），`F` 开关手电筒，`R` 复位。

2. **实体流麻收藏卡管线（`l25d flowcard`）**
   - 只需一份角色 JSON 配置（参考 `templates/flowcard.example.json`）+ 透明立绘（1 态静态或 3 态眨眼），自动生成：
     - 程序化金属边框、背印、前后衍射箔片与面部防眩光蒙版
     - 120 Hz 双腔阻尼流体粒子轨迹（含 SDF 边界与面部避让椭圆约束、首尾闭环验证）
     - Blender 4.5+ Cycles 物理 7 层金属卡壳 + 4 秒循环工程（F1–96 闭环，F121 背面，F130 侧边厚度）与 8 格 QA 验收板
     - 单文件离线交互 HTML（无损 WebP + 子集 WOFF 内嵌，WebGL2 珠光流体，可回落 Canvas2D）与本机 Chrome/Playwright 自动化离线验收。

3. **Blender 2.5D Live2D 演出人偶管线（`l25d live2d`）**
   - **明确入口边界**：以「已注册透明分层包 `art/manifest.json` + `rig_spec.json`」作为入口，不强行用粗糙自动抠图破坏原画五官。
   - 全自动执行：
     - 零 `psd_tools` 依赖的 8-bit sRGB 分组 RGBA PSD 写入 + 原生逐像素回读验收（含可选 ImageMagick 第三方校验）
     - 干声响度归一化 + 中文/英文自动口型时码 + BGM 闪避混音
     - 120 Hz N 束发丝阻尼物理求解 + 眨眼/挑眉/口型/镜头编排
     - Blender 4.5+ 透视补偿 ArtMesh 绑定、双眼同步闭合与眼裂遮罩、下颌及下脸连动、自定义属性驱动器、3 场景（Dialogue / Idle / Registration）及亚像素配准门禁。

### V2 流麻卡素材入口

原来只提供一张透明立绘的配置仍可以使用。可选高级配置：

- **depth_rear / depth_front**：与角色原图共用画幅的透明背景层 / 前景发丝或装饰层，与主体形成深度层次。
- **custom_border / custom_back**：与卡片共用画幅的自定义透明边框与背印。
- **emboss_height**：与卡片共用画幅的灰度浮雕高度图；用于金属表面的微结构，不会替换图层中的原图。

素材通过 JSON 配置引用。不要把受限制的图像、音频、工程、测试渲染或本机路径写入公共仓库。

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
- 如需在闭源商业软件、私有云服务或商业定制交付中免除 AGPL-3.0 开源义务，请联系版权方获取单独的商业授权许可。
- **生成产物与第三方字体边界**：用户使用本工具处理自有原画生成的图像、视频与工程文件，其美术版权归属原作者；若离线流麻卡 HTML 启用了系统字体子集内嵌（如 Noto 字体），所嵌字体子集遵循对应字体原始许可（如 SIL OFL 1.1）。
