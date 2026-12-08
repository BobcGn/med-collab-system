---
id: auth-service
type: module-design
status: draft
title: 身份、组织与通知边界
parent: med-collab-architecture
---

# 身份、组织与通知边界

## 职责

拥有账号与登录/刷新、用户角色和冻结/删除状态、医院与科室目录及通知连接。Ktor 接入业务 service，再由 repository/entity/table 持久化；通知会话及历史目前位于进程内存。

## 边界与限制

服务是身份事实的归属处，不拥有患者临床记录、影像分析或模型。跨模块依赖由 `med-collab-architecture` 统一描述。

当前密码摘要为 SHA-256；JWT 校验不等于每次请求重新检查账号实时状态，token 也不承载完整医院授权上下文。组织管理有部分管理员校验，但公开注册仍接受 admin，通用用户更新、他人密码重置和删除等部分入口仅要求 JWT，不能据专用管理检查推定完整资源授权。通知当前也没有医院分区，进程内发送成功不等于可靠送达。

[API 参考](API.md)区分实际路由、管理员检查和源码声明的响应；未实现的 token 验证、用户名更新等缺口不能按 DTO 或注释宣称已可用。

这些是源码观察，不是安全设计的认可。用户已确认平台将面向医院，授权、凭据治理、账号状态与通知隔离必须在上线验证中单独审查，不能依赖客户端隐藏入口。此规格没有声明身份系统已达到生产安全标准。

## 2026-12 授权模型修订（draft → 已实现）

- 公开 `POST /register` 仅接受 `doctor/nurse/receptionist`；只有当系统内不存在任何有效管理员时，才允许通过公开注册创建首个 `admin`（初始化例外）。管理员账号统一由 `POST /users`（仅管理员）创建。
- 管理员判定：`role == admin` 且 `isFrozen == false`；已删除用户由仓储层排除。
- 写接口授权：`PUT /users/{id}`、`DELETE /users/{id}`、`DELETE /users/batch`、`PUT /users/{id}/password` 仅管理员；`PUT /users/{id}/info` 本人可改姓名，`role` 仅管理员可改；禁止删除/冻结自己。
- 读接口范围：非管理员对 `GET /users`、`/users/search`、`/users/{id}`、`/users/doctors|nurses|receptionists/*`、`/users/hospital/*`、`POST /users/batch`、`GET /statistics` 强制收敛到本院；跨院参数返回 403，批量结果按本院过滤。
- JWT claims：`role/fullName` 以及存在时的 `hospitalId/deptCode`；刷新时按数据库当前值重签。
- `/refresh` 拒绝已冻结用户，缺少 Authorization 返回 401。
- `POST /resolve-account` 保持公开（登录页前置依赖），响应仅保留必要身份字段；限流仍是部署侧待办。
- `hasPermission/canAccessUserData/canPerformAction/validateUserStatus` 为已实现未接线辅助函数，路由层以显式检查为准。

## 2026-12 分页响应

- `GET /users` 返回 `UserPageResponse { users, total, page, size }`，`total` 使用与列表相同的 role/hospital 过滤条件；搜索与批量接口保持不变。
