---
id: frontend
type: module-design
status: draft
title: 协作客户端与人工确认边界
parent: med-collab-architecture
---

# 协作客户端与人工确认边界

## 职责

React SPA 提供账号、组织、患者与影像工作入口，展示结构化分析/报告、维护会话消息，并发起确认分析和登记报告。真实工具链以本模块 package.json 为准，不使用 Vue。

## 边界

展示服务端事实，不在浏览器推断分割结论、重算医学指标或将自由文本伪装成正式结果。业务访问仍由服务端授权，隐藏菜单或携带 hospitalId 不构成数据权限证明。通信拓扑由 `med-collab-architecture` 统一描述。

当前确认分析调用 analyses API；报告登记是另一次请求；PDF 可能在确认前已经生成。“已确认”是现有业务状态，不表示有已核实资质的医生完成签署。会话保存并不等同于 Agent 运行恢复。

独立登录页`/research/segmentation`仅消费新科研接口，真实PNG以原尺寸canvas和canonical raster hash核验，科研/ULTRASOUND/px/px²及未校准null语义不得转换成临床指标。上传先于可选虚构测试档案关联，历史与所有权由服务端负责；具体独立通信、空态与像素契约归`research-segmentation-client`。

旧客户端当前存在 token 本地存储、WebSocket query token 和可能记录认证/身份的调试日志，不能宣称凭据治理、日志脱敏已完善。旧结果转换未完整保留顶层科研用途和区域像素字段，集合/概率展示也未全面验收；空值守卫和构建成功不等于完整科研审计链，不能丢失用途后赋予临床含义。尚无浏览器测试框架；独立科研页有Node纯函数/传输回归，但不代替浏览器坐标、真实登录及资源权限验收；涉及消费者契约改动至少执行本模块 build，构建成功仍不能证明业务授权或医学正确性。

## 2026-12 角色门控与网关入口修订

- 角色常量统一到 `lib/constants.js`（admin/doctor/nurse/receptionist + 临床角色/患者写角色集合）。
- `/registration` 仅 `receptionist/admin`；Metric 页面与科研页仅 `doctor/admin`；删除按钮仅 `admin`；医生建档时主治医生固定为本人。
- 移除 metric 请求在网关 403 时直连 8083 的回退；科研 API 固定经网关。
- 通知与 AI WebSocket 统一经网关 `/ws/*` 代理；移除按服务端口直连的默认配置。
