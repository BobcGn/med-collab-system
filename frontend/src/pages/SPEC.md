---
id: research-segmentation-client
type: submodule-design
status: draft
title: 独立科研分割客户端与真实栅格查看
parent: frontend
references: [task-e3-seed42-serving-acceptance, hospital-ai-boundary]
tags: [research, frontend, pixels, privacy]
---

# 独立科研分割客户端与真实栅格查看

## 范围与状态

独立登录路由 `/research/segmentation`（部署 base `/medcollab/`），采用已批准的 `moe-serving-sandbox-v4.html` 布局，不修改旧医学聊天/SVG，不调用旧分析、报告、PDF、LLM 或普通患者 API。仅研究用途 ULTRASOUND，默认关闭的服务由 `METRIC_RESEARCH_SEGMENTATION_ENABLED` 控制；菜单不是授权。此规格只记录客户端实现，不表示 HTTP、权限、B1–B4 浏览器或医学验收已通过。

验收任务的旧暂停段落是历史状态；本次明确批准的单图策略为 RAM 中复制同一输入形成固定 batch2，仅返回第一份，不混合不同用户图片。客户端只核验并展示实际返回的固定E3/seed42/epoch29、MPS/float32、batch/policy及已批准checkpoint/来源/manifest SHA（部署manifest固定1d6e1fed…）；不自行运行模型、不硬编码显示成功来源或伪造 hash。

## 通信与私有状态

`lib/researchApi.js` 独立使用 fetch，不复用有日志、刷新、重试/直连回退的旧 `api.js`。默认 `getGatewayOrigin() + /metric/research`；构建时显式设置 `VITE_RESEARCH_DIRECT_METRIC=true` 才使用 `getMetricApiOrigin() + /research`。任何 HTTP 状态（含 401/403/404）和网络失败均不切换入口、不自动重试；写请求结果不明确时指导手动刷新历史。每次读取当前 authStore token，加 Authorization header、`cache:no-store`、`credentials:omit`、`redirect:error`，不用 URL token 或无鉴权 image src，不记录影像、token 或患者信息。

POST `/segment` 仅发送原始 PNG/JPEG（≤10 MB）Data URL 的 `{imageDataUrl}`，不压缩/缩放，不带 owner/hospital/patient；本地计算原始文件 SHA 与正常/失败响应的 sourceImageSha256 核对，防止展示另一张上传的记录。GET `/results`、`/results/{id}`、`/test-patients` 读取独立资源；PUT `/results/{id}/patient` 只发送 `{patientId:uuid|null}`；DELETE `/results/{id}` 需明确确认和 204 后才移除本地条目；GET `/artifacts/{id}` 以 JWT 读取 blob。不透明 ID 不作为访问能力；仅上传者的服务端资源授权必须另外验收。

全部历史均保留展示，包括未关联、pending、服务错误与质量 FAIL/LIMITED。仅消费服务端批准的虚构测试允许列表（可以为空），不创建/搜索普通患者，不从文件名推断患者。等待 pending 完成后才开放关联；绑定/解绑/改绑消费服务端结果及实际新增审计，核对不可变字段未变，不重新推理、不分享。历史刷新后重新 GET 所选记录详情以恢复真实审计。失败 HTTP 保留 status/code/payload.result；缺字段/坏 JSON 不转换成空列表或成功。

任何 auth user/token 变化都会中断请求、重建页面、清除全部历史/像素/文件状态；请求完成前后再次核验会话，拒绝迟到响应。切换记录、离开页面、退出时中断工件读取，撤销所有 blob object URL，清空 canvas 与像素缓存。页面与 API 不建立 localStorage/IndexedDB 图像缓存。

## 栅格完整性与显示

原图与实际 mask PNG 分别核验下载字节数/MIME/SHA-256，原图 SHA 必须等于本记录 sourceImageSha256。仅解码时使用去除 JPEG Exif / PNG eXIf 方向元数据的内存副本，防止浏览器自动旋转，而不改上传/下载原字节、压缩像素数据或工件 SHA，不进行重采样。解码 W/H 必须等于记录原尺寸；mask 必须完全不透明，RGB 同值且仅 0/255，按 `[y,x]` C-order 转成 uint8 0/1。canonical hash 为 SHA256(ASCII `mask-u8-v1:{H}:{W}:` + H×W 的 0/1 字节)。Web Crypto 缺失、hash/shape/格式/像素计数不符或下载失败均明确报错，不使用 overlay 工件、SVG、轮廓或 bbox 回退。

两个 canvas backing buffer 固定原 W×H，原图与 mask 索引不变，仅 CSS 统一缩放 50/100/200%，最近邻、`imageSmoothingEnabled=false`，溢出滚动且两侧同步。叠加色只来自真实前景；mask-only 是真实黑白二值像素。不反推轮廓、不重算医学指标；栅格像素计数/范围仅用于核对服务测量。合法全 0 PNG 保留原图、透明叠加和 0 pixels，明确“空预测/未检出前景，需复核，并非正常”；无工件明确“无mask工件”，不当作空预测。

## 字段与空值

`researchContract.js` 校验新 camelCase 快照（含 required-nullable 字段），直接返回原对象以保留精度与 null；拒绝不匹配用途、模态、单位、模型身份和相互矛盾的来源。`meanForegroundProbability` 仅为未校准前景概率均分，`confidence=null`、`confidenceCalibrated=false`；物理尺寸/间距/面积必须 null，界面显示“未标定”，不调用 Number(null)、不补 0 mm/95%。质量 PASS 不代表医学成功。元数据与关联审计以实际 JSON 文本展开，非 HTML，不生成 Dice 或诊断。

## 检查与未完成验收

无新依赖。纯 JS 检查：`node --test frontend/src/lib/research.test.js`；最低编译检查：`npm --prefix frontend run build`。这些只检查传输/空值/合成栅格逻辑和编译，不替代实际浏览器 B1–B4 像素缓冲区/缩放/坐标、真实 HTTP 和 D1–D11 资源授权验收。客户端纯JS/构建验证未启动浏览器或运行模型；真实Python HTTP和Kotlin/数据库字段回放的独立证据归运行/验收说明，不能将其当浏览器或医院账号验收。
