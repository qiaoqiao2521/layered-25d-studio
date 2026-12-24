# Moon Gate · 月门｜2.5D 合成画面可复现样例

这是自主生成的几何图稿（768×576）和可复现的深度测试夹具，不使用第三方角色、客户工程或外部图片。亮度表示远近；图层边缘和月面起伏用来检查视差与法线响应。

![实际浏览器视口录制](demo.gif)

| 文件 | 用途 |
|---|---|
| [30 秒静音 MP4](demo.mp4) | 实际浏览器交互录屏，完整界面 |
| [预装验货台 HTML](inspector.html) | 下载 raw 文件后使用现代浏览器本地打开，无外网请求 |
| [albedo.png](albedo.png) / [depth.png](depth.png) | 对齐的原创样本；法线由仓库自动推导 |
| [make_fixture.py](make_fixture.py) | 可复现生成图稿及深度输入 |
| [record_demo.cjs](record_demo.cjs) | 通过 Playwright 驱动页面、记录真实状态与画面 |
| [receipt.json](receipt.json) | 实际录制运行的状态回执 |

## 复现

在仓库根目录（Python 3.10+）：

```bash
python -m pip install -e .
python examples/moon-gate/make_fixture.py
l25d preview \
  --image examples/moon-gate/albedo.png \
  --depth examples/moon-gate/depth.png \
  --title "MOON GATE | 2.5D Inspector" \
  --out out/moon-gate/inspector.html \
  --receipt out/moon-gate/build.json
```

打开 `out/moon-gate/inspector.html`。移动鼠标；合成、原图、深度、法线和分屏通过 1–5 切换；F 切换扫光，R 复位。浏览器验收脚本（需本机 Node.js、Playwright 和可用 Chromium；录屏需 Playwright FFmpeg）：

```bash
# 按本机环境指定实际二进制和已安装的 Playwright 路径
export CHROME_BIN=/path/to/chromium
export PLAYWRIGHT_PATH=/path/to/node_modules/playwright
node examples/moon-gate/record_demo.cjs \
  out/moon-gate/inspector.html out/moon-gate/capture
```

## 证据与边界

- 基线：`f827443310f93eb1a861889f3f2092da0237df9e` 的生产 CLI 与模板未修改。
- 实际浏览器为 Chromium 158 Headless Shell、软件 WebGL2（SwiftShader），视口 1360×1160，预装素材 768×576；录屏中不存在拼贴或后期生成特效，仅剪除加载、末帧短暂停留和压缩，GIF 是真实视口节选。
- 实测合成视差偏转、原图/深度/法线/分屏切换、扫光开关状态变化；零外网请求、零页面错误和控制台错误。详见回执。
- 原仓库 `--verify` 在本次低性能软件渲染首次运行时，固定 250 ms 的倾角阈值未满足；本目录演示验收采用等待真实状态收敛，不把该独立回归冒充原门禁通过。
- 这里只验证 `preview` 图层检查路径，不代表自动深度估计、实体流麻卡、Live2D 全链路或角色客户作品验收；也未改变 AGPL-3.0 许可。

- 原仓库 unittest 共 8 项：5 项核心单测及 preview 生成 E2E（不含浏览器录制）通过；flowcard 与 live2d 原生 Blender E2E 因云端只有 4.3.2、缺少 `action_get_channelbag_for_slot` 导入而失败。项目要求 4.5+，本次不改运行源码、不把这两条未通过的端到端管线宣传为已验收。
