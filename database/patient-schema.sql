-- ============================================================
-- patient-service 建库建表脚本（TiDB 7.x / MySQL 8.x）
--
-- 用途：本地开发与验收环境的初始化。
-- 注意：脚本会 DROP 并重建 patient 库；生产环境必须删除 DROP DATABASE 行。
--
-- 与代码对齐的要点：
-- - gender / blood_type / status 使用 VARCHAR，避免 ENUM 大小写与新增取值限制；
--   status 以小写形式存储（active/discharged/deceased），与 PatientEntity 一致；
-- - 时间列使用 DATETIME(6)，updated_at 由应用维护，不使用 ON UPDATE。
-- ============================================================

DROP DATABASE IF EXISTS patient;
CREATE DATABASE IF NOT EXISTS patient
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;
USE patient;

DROP TABLE IF EXISTS `patients`;
CREATE TABLE `patients` (
    -- 主键 & 多租户
    id CHAR(36) NOT NULL COMMENT '系统内患者UUID',
    hospital_id VARCHAR(50) NOT NULL COMMENT '所属医院编码，如 BJH',

    -- 医院内部标识
    patient_id VARCHAR(50) NOT NULL COMMENT '医院病历号（HIS 系统ID）',

    -- 基础身份信息
    name VARCHAR(100) NOT NULL COMMENT '患者姓名',
    gender VARCHAR(1) NOT NULL COMMENT '性别: M/F',
    birth_date DATE COMMENT '出生日期',
    phone VARCHAR(20) COMMENT '手机号（应用层加密存储）',
    id_card VARCHAR(30) COMMENT '身份证号（应用层加密存储）',

    -- 医疗关键信息
    department VARCHAR(50) NOT NULL COMMENT '就诊科室，如 放射科、心内科',
    attending_doctor_id VARCHAR(36) NOT NULL COMMENT '主治医生ID，关联 user.id',
    allergies TEXT COMMENT '过敏史，JSON数组格式',
    medical_history TEXT COMMENT '既往病史',
    family_history TEXT COMMENT '家族病史',
    chief_complaint TEXT COMMENT '主诉（当前症状）',
    height_cm SMALLINT UNSIGNED COMMENT '身高（厘米）',
    weight_kg DECIMAL(5,2) COMMENT '体重（公斤）',
    blood_type VARCHAR(16) DEFAULT 'Unknown' COMMENT '血型: A/B/O/AB/Unknown',

    -- 系统与流程字段
    status VARCHAR(16) NOT NULL DEFAULT 'active' COMMENT '状态: active/discharged/deceased',
    first_visit_date DATETIME(6) COMMENT '首次就诊时间',
    last_visit_date DATETIME(6) COMMENT '最近就诊时间',

    -- 软删除 & 时间戳
    is_deleted TINYINT(1) NOT NULL DEFAULT 0,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) DEFAULT NULL,

    -- 约束与索引
    PRIMARY KEY (id),
    UNIQUE KEY uk_hospital_patient (hospital_id, patient_id),
    KEY idx_hospital (hospital_id),
    KEY idx_attending_doctor (attending_doctor_id),
    KEY idx_status (status),
    KEY idx_last_visit (last_visit_date),
    KEY idx_deleted (is_deleted)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
