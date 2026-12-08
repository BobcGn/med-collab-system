-- ============================================================
-- auth-service 建库建表脚本（TiDB 7.x / MySQL 8.x）
--
-- 用途：本地开发与验收环境的初始化。
-- 注意：脚本会 DROP 并重建 med_auth 库；生产环境必须删除 DROP DATABASE 行，
-- 或改用带版本管理的迁移工具。
--
-- 类型约定：
-- - 时间列使用 DATETIME(6)，与应用层 Exposed datetime 一致；
-- - updated_at 由应用维护，不使用 ON UPDATE CURRENT_TIMESTAMP；
-- - 不使用 TEXT/BLOB/JSON 作为带默认值的列（MySQL 8 严格模式限制）。
-- ============================================================

DROP DATABASE IF EXISTS med_auth;
CREATE DATABASE IF NOT EXISTS med_auth
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;
USE med_auth;

-- 医院表
DROP TABLE IF EXISTS `hospital`;
CREATE TABLE `hospital` (
    id VARCHAR(20) NOT NULL COMMENT '医院编码，如 BJH',
    name VARCHAR(100) NOT NULL COMMENT '医院名称',
    is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否启用',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) DEFAULT NULL,
    PRIMARY KEY (id),
    KEY idx_hospital_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 科室表
DROP TABLE IF EXISTS `department`;
CREATE TABLE `department` (
    id VARCHAR(20) NOT NULL COMMENT '科室编码，如 RAD',
    hospital_id VARCHAR(20) NOT NULL COMMENT '所属医院编码',
    name VARCHAR(100) NOT NULL COMMENT '科室名称',
    is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否启用',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) DEFAULT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY unique_dept_per_hospital (id, hospital_id) COMMENT '同一医院下科室ID唯一',
    KEY idx_dept_hospital (hospital_id),
    KEY idx_dept_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 用户表
-- username 为应用层计算属性，不落库（见 UserEntity.kt）：
-- ADMIN-{userSeq} / DR|NR|RC-{hospitalId}[-{deptCode}]-{userSeq}
DROP TABLE IF EXISTS `user`;
CREATE TABLE `user` (
    id CHAR(36) NOT NULL COMMENT 'UUIDv4',
    hospital_id VARCHAR(20) DEFAULT NULL COMMENT '医院编码，如 BJH（管理员可为 NULL）',
    dept_code VARCHAR(20) DEFAULT NULL COMMENT '科室编码，如 RAD（管理员可为 NULL）',
    user_seq VARCHAR(20) NOT NULL COMMENT '序列号，如 00123',
    full_name VARCHAR(100) NOT NULL COMMENT '用户真实姓名',
    password_hash VARCHAR(255) NOT NULL COMMENT 'SHA-256 摘要',
    role VARCHAR(50) NOT NULL DEFAULT 'doctor' COMMENT '角色: admin, doctor, nurse, receptionist',
    is_deleted TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否删除（软删除）',
    is_frozen TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否冻结',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) DEFAULT NULL,
    PRIMARY KEY (id),
    KEY idx_hospital_dept (hospital_id, dept_code),
    KEY idx_deleted (is_deleted),
    KEY idx_frozen (is_frozen),
    KEY idx_role (role)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
