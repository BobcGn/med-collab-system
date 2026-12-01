# E3 seed42 私有科研查看：运行与验收边界

权威边界：[架构](../architecture.md)、[医疗政策](hospital-ai-boundary-policy.md)、[Python规格](../segmentation-service/SPEC.md)、[metric规格](../metric-service/SPEC.md)、[客户端规格](../frontend/src/pages/SPEC.md)。本页是操作/证据索引，不是临床授权或另一套模型契约。

## 当前状态

已实现独立科研页、私有RPC、专用SQL记录/工件、上传者权限、允许列表关联与审计。默认关闭，不调用LLM、旧临床分析/报告登记或PDF。实际医院账号/MySQL、浏览器坐标与重启联调仍待完成；代码/构建/公开Validation通过不能代替这些项目，更不能证明医学有效。

本次没有训练、Test评分、修改原研究源/权重/GT/I0或旧UNet，也未提交、推送、创建PR或合并。Case1013等标注问题仍待专业人员独立复核。

## 模型与新增批策略

只允许原E3 seed42 best/epoch29：PT SHA256 `e25d0e0ebd3d255dc4f95b4fc74d15ebfe58332fe833a1654f5727992dc3eecd`。服务内架构`moe_unet_soft_v1`保留三残差专家动态soft路由，MPS/float32、256²、>=0.5、原图四连通BFS64。不能将64推广到其他seed。

用户明确新增批准`duplicate_single_return_first`：一张输入在RAM复制为batch2，网络前向一次，仅返回第一份；不混入他人数据、不产生第二条结果/独立观察。部署manifest SHA256为`1d6e1fed9338eb1735fe3a442b1626f7fc0f7a9b06048caf53815f2eadc37669`，原PT字节不重存。单图原batch1曾在第17图超出1e-6，失败记录保留；没有放宽容差、换权重或按Case特判。

只支持受限单帧8-bit、不透明PNG/JPEG，无EXIF旋转；超限/不支持格式明确失败，不偷偷重采样、补结果或校准毫米。测量单位px/px²；前景概率均值不是医学置信度，confidence及未标定物理量保持null。

## 本机证据（未入Git）

根目录：`.data/moe-unet/serving-demo-v1/`。原批准文本SHA为`ac45ed02b3fe77316a0075725b0a47db84ffba1fb6f03b48f98da773ee1b4529`。

- `pixel-gates.json`：原batch2/末短batch的281图完全对齐；原batch1只查17图即因最大概率误差1.3113e-6>1e-6停止，Raw/BFS仍无差异。不是全281单图通过。
- `batch-diagnostic.json`：原配对与单图的同输入logit差异支持batch浮点因素；不是训练或机制实验。
- `fixed-batch2-v1/protocol/approval.json`：新增明确授权。
- `fixed-batch2-v1/pixel-gates.json`：固定batch2单图engine，281/281概率/门控差0、Raw/BFS XOR0，包括原末尾singleton；state/BN不变，无梯度，全eval。
- `fixed-batch2-v1/http-gate/`：首轮真实HTTP/1.1共281图，mask PNG/canonical/overlay/字段通过；进程停止未执行finally，**缺退出态快照**，不伪称该项通过。
- `fixed-batch2-v1/http-gate-state-v2/`：独立新轮281图均通过、概率/门控差0；在最后一次前向立即保存`after-last-forward.json`，确认完整state不变、eval/无梯度。不是重做/改写旧研究，不计新科学观察。
- `fixed-batch2-v1/kotlin-public-fixtures-v1/`、`react-wire-gate.json`：将真实HTTP保存响应经JDK HTTP、Kotlin严格契约、H2 SQL/私有blob、重建repository及实际React契约函数回放281条。无额外模型前向，**不是浏览器或真实医院/MySQL验收**。
- JUnit及Node日志在同目录；旧失败证据/源码快照和887项旧输入保护清单保留。临时18099 QA服务已停止，token不进入源代码或浏览器。

## 端点与权限

浏览器页面：`/medcollab/research/segmentation`（SPA base以Vite配置为准）。需要已有平台登录。新client不复用旧API重试/刷新/日志helper；任何401/403/404不切换入口，POST网络结果不明确时只提示刷新历史，不自动重发。

默认网关base `http://localhost:8088/metric/research`；显式构建`VITE_RESEARCH_DIRECT_METRIC=true`用metric `/research`。metric亦提供`/metric/research`别名，便于直连校验；所有别名使用同一服务端校验，不能依赖网关保护。

- `POST /segment`：严格JSON `{imageDataUrl}`，仅原始PNG/JPEG Data URL，不带owner/hospital/patient。无压缩/缩放。质量FAIL/LIMITED仍HTTP200并保存；下游失败返回安全错误和已保存的失败`result`，不补mask。
- `GET /results`、`GET|HEAD /results/{id}`：仅上传者且验证所属医院的历史/元数据。
- `GET|HEAD /artifacts/{id}`：同样先owner AND hospital join，再查私有文件；返回`Cache-Control: private, no-store`。Range当前忽略并返回完整200，不承诺206/断点续传。不透明ID不是权限。
- `GET /test-patients`：只返回本医院显式配置的获批既有虚构记录；为空合法，仍可未关联使用。
- `PUT /results/{id}/patient`：严格`{patientId:uuid|null}`，关联/解绑/改绑写审计、不推理、不改变源/模型/工件或授予分享。
- `DELETE /results/{id}`：上传者手动删除新副本，成功204后不可再读。删除与完成使用同一owned-row锁；失败初始入库与中途写文件有补偿清理。SQL/文件系统仍非全局原子事务，崩溃/磁盘故障可能留下pending或完整性异常，需人工恢复，不自动重推理。

无/过期/坏JWT为401；同医院其他用户和跨医院用户为404 `RESEARCH_RESULT_NOT_FOUND`。伪造owner/hospital等未知请求字段400；坏ID400；已授权但缺失/损坏/符号链接工件409 `ARTIFACT_INTEGRITY_ERROR`。身份服务不可用503，绝不按本地claim猜医院。旧本地影像/PDF读取也拒绝私有科研目录，不能用LOCAL_FILE绕过新资源权限。

私有Python `POST /api/v1/research/segment`仅供metric：`X-Research-Service-Token`，请求为snake_case `{image_data_url}`；额外字段拒绝，不接受LOCAL_FILE/URL/业务身份。返回内存PNG与来源、无服务器路径，不持有用户历史。MoE模式的旧`/segment`、`/segment/batch`、`/models/current`均拒绝，旧UNet模式不受影响。

## 显式本地配置

不要直接运行全栈quick-start来替代验收，也不要误指向真实医院数据库。正常启动会按既有逻辑初始化旧表；新科研flag开启时另建`research_results`、`research_artifacts`、`research_association_events`。应先确认隔离测试数据库、账号和存储目录。

Python：使用已具备Torch2.15.0/NumPy2.4.6/Pillow11.3.0的本机验证环境，或另外准备相符环境；不修改冻结研究环境来掩盖依赖缺口。`SEGMENTATION_SERVICE_CONFIG_FILE=configs/research-e3-seed42/app.toml`、`PYTORCH_ENABLE_MPS_FALLBACK=0`、`SEGMENTATION_RESEARCH_ENABLED=true`、`SEGMENTATION_RESEARCH_INTERNAL_TOKEN`为私有随机值（至少32字符）。仅监听loopback，配置指向已认证的新包。任意环境/包/执行条件变化都需重新验证，不能以health当readiness。

metric：`METRIC_RESEARCH_SEGMENTATION_ENABLED=true`，`METRIC_RESEARCH_INTERNAL_TOKEN`与Python对应；`METRIC_RESEARCH_SEGMENTATION_BASE_URL`、`METRIC_RESEARCH_AUTH_URL`、`METRIC_RESEARCH_PATIENT_URL`默认本机8099/8081/8082，只允许loopback HTTP或HTTPS；`METRIC_RESEARCH_STORAGE_DIR`为专用规范真实路径，不能有符号链接祖先或复用非空其他目录。默认`.data/metric-research`，不要放入reports/静态目录。目录700、文件600（POSIX）。

`METRIC_RESEARCH_TEST_PATIENTS`格式为`医院ID:患者UUID,医院ID:患者UUID`；必须由人确认是有权关联的既有虚构测试记录。**当前没有已批准的实际UUID列表，不得从姓名/病历号推断或批量开放普通患者。** 不配置时绑定被拒绝；未关联历史不受影响。不要把任何JWT/密码/internal token写入Git或聊天。

## 验收仍未覆盖的项目

- 真实平台A上传者/H1、B非上传者/H1、C非上传者/H2的账号及活跃医院、冻结/失效/服务不可用矩阵。
- 真实8083和8088完整路径（含GET/HEAD/Range、关联、删除）、实际MySQL进程重启后历史恢复；现有H2/loopback夹具不代替它们。
- 浏览器B1–B4：原尺寸buffer、50/100/200%与[y,x]坐标、切换/登出旧像素清除、保存空mask与缺失mask区别。Node26测试/构建不算浏览器通过。
- 获批虚构患者列表的真实绑定/解绑/改绑及无推理/哈希不变审计。缺少允许列表时必须保持拒绝。

这些项目完成前不宣称全25项验收通过，不自动提交/推送/PR/合并或做医院部署。
