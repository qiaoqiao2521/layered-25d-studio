# LangCore 的实时角色分层做法

这份笔记核对了 Misakago 的 `langcore-live2d-studio` 固定提交 `eaae129`。它把角色配置、遮罩和物理驱动分开，适合用来设计自有角色的数据。以下数字只描述对应的示例或测试条件。[上游仓库版本](https://github.com/Misakago/langcore-live2d-studio/tree/eaae129613270f9d811737a6b4c8d323fce856e2)

| 能借鉴什么 | 核对结果 | 在自己的制作中怎么用 |
| --- | --- | --- |
| 统一画布坐标 | 用原解析器读取两个角色包，分别有 47 层和 117 层，头颈和部件枢轴都归一到画布像素。两包分别有 11 和 13 个显式裁剪关系，引用的遮罩层均能找到。 | 在清单中保存裁切框、原画位置、枢轴和遮挡归属。按镜头会暴露的区域决定拆层数量。[解析器](https://github.com/Misakago/langcore-live2d-studio/blob/eaae129613270f9d811737a6b4c8d323fce856e2/src/characters/parseRig.ts#L75-L172) |
| 每只眼单独裁剪 | 两个包都将虹膜和高光关联到同侧眼白，渲染器用遮罩限定可见区域。 | 转眼和半闭时检查瞳色是否越过睫线，全闭时检查残留高光。短片的眨眼时刻写入镜头时间轴。[遮罩绘制](https://github.com/Misakago/langcore-live2d-studio/blob/eaae129613270f9d811737a6b4c8d323fce856e2/src/engine/webglRenderer.ts#L2452-L2474) |
| 发根定位，中段与发梢分别响应 | 对原物理引擎做 60 Hz 对照，输入 8° 水平转头，在 6 个时间步内完成，减去相同微风下的静止响应。侧发中段与发梢的位移控制量绝对峰值相差 9 个时间步，约 0.15 秒。 | 用同样的短动作检验本角色的发根是否稳定、发梢是否跟上。振幅和延迟按发长与原片另定。[物理驱动](https://github.com/Misakago/langcore-live2d-studio/blob/eaae129613270f9d811737a6b4c8d323fce856e2/src/engine/physics.ts#L188-L211) · [沿发束分配变形](https://github.com/Misakago/langcore-live2d-studio/blob/eaae129613270f9d811737a6b4c8d323fce856e2/src/engine/webglRenderer.ts#L2156-L2171) |

**脸型验收要看真实画面。** 在测试副本中，将 117 层角色的左眼锚点水平平移 8 像素，解析器输出的新坐标随之变化，`contentHash` 仍相同。它计算的字段没有覆盖这个眼锚。项目另存定妆图和关键点，对实际成片执行同帧比例检查。上游示例拆图脚本的眼区也有角色专用坐标，换人物时应在自己的画布上重新标定。[指纹覆盖字段](https://github.com/Misakago/langcore-live2d-studio/blob/eaae129613270f9d811737a6b4c8d323fce856e2/src/characters/parseRig.ts#L175-L185) · [示例裁区](https://github.com/Misakago/langcore-live2d-studio/blob/eaae129613270f9d811737a6b4c8d323fce856e2/scripts/process_rig.mjs#L429-L436) · [项目验收流程](../character-reference-workflow.md)

本仓的 Blender 人偶接收已配准的分层包。浏览器角色如需使用相同的画布和遮罩关系，可以从自有角色的原画与配置开始。上游注明源码采用 AGPL-3.0，随附的角色图和角色专用绑定配置另有 CC BY-NC-ND 4.0 条款，个别角色包可有单独声明。[上游资产许可](https://github.com/Misakago/langcore-live2d-studio/blob/eaae129613270f9d811737a6b4c8d323fce856e2/docs/ASSETS_LICENSE.md)
