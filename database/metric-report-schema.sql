-- ============================================================
-- metric-service 建库建表脚本（TiDB 7.x / MySQL 8.x）
--
-- 用途：本地开发与验收环境的初始化。
-- 注意：脚本会 DROP 并重建 analysis 库；生产环境必须删除 DROP DATABASE 行。
--
-- 与代码对齐的要点：
-- - status 使用 VARCHAR(20)，不使用 ENUM/TEXT DEFAULT（MySQL 8 严格模式限制）；
-- - UUID 主键沿用 CHAR(36)（基础业务表）与 VARCHAR(36)（reference/research 表）；
-- - 时间列使用 DATETIME(6)，created_at/upload_time 带默认值；
-- - payload 使用 LONGTEXT，避免 JSON 序列化器对字段顺序/格式做二次约束；
-- - research_* 表仅在 METRIC_RESEARCH_SEGMENTATION_ENABLED=true 时被服务使用，
--   但脚本会一并创建，便于本地一次性初始化。
-- ============================================================

DROP DATABASE IF EXISTS analysis;
CREATE DATABASE IF NOT EXISTS analysis
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;
USE analysis;

-- 先删除引用方，再删除被引用表，便于注释掉 DROP DATABASE 后单独重跑
DROP TABLE IF EXISTS `formal_report_links`;
DROP TABLE IF EXISTS `reference_report_approval_events`;
DROP TABLE IF EXISTS `reference_reports`;
DROP TABLE IF EXISTS `research_artifacts`;
DROP TABLE IF EXISTS `research_association_events`;
DROP TABLE IF EXISTS `research_results`;
DROP TABLE IF EXISTS `analysis_results`;
DROP TABLE IF EXISTS `reports`;
DROP TABLE IF EXISTS `medical_images`;

-- 医疗影像元数据表
CREATE TABLE `medical_images` (
    id CHAR(36) NOT NULL,
    hospital_id VARCHAR(20) NOT NULL,
    patient_id CHAR(36) NOT NULL COMMENT '关联 patient.patients.id',
    patient_name VARCHAR(100) NOT NULL COMMENT '患者姓名',
    image_type VARCHAR(20) NOT NULL COMMENT 'CT/MRI/XRAY/ULTRASOUND',
    file_path VARCHAR(512) NOT NULL COMMENT '对象存储路径，如 s3://bucket/xxx.dcm',
    file_size BIGINT,
    upload_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    status VARCHAR(20) NOT NULL DEFAULT 'uploaded' COMMENT 'uploaded/processing/completed/failed',
    is_deleted TINYINT(1) NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    KEY idx_patient (patient_id),
    KEY idx_status (status),
    KEY idx_hospital (hospital_id),
    KEY idx_deleted (is_deleted)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 模型分析结果表
CREATE TABLE `analysis_results` (
    id CHAR(36) NOT NULL,
    hospital_id VARCHAR(20) NOT NULL,
    image_id CHAR(36) NOT NULL COMMENT '关联 medical_images.id',
    patient_id CHAR(36) NOT NULL COMMENT '冗余字段，加速查询',
    patient_name VARCHAR(100) NOT NULL COMMENT '患者姓名',
    metrics JSON NOT NULL COMMENT '模型输出的结构化指标',
    status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT 'pending/running/success/failed',
    error_message TEXT,
    is_deleted TINYINT(1) NOT NULL DEFAULT 0,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    completed_at DATETIME(6) DEFAULT NULL,
    PRIMARY KEY (id),
    KEY idx_image (image_id),
    KEY idx_patient (patient_id),
    KEY idx_status (status),
    KEY idx_hospital (hospital_id),
    KEY idx_deleted (is_deleted)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 报表记录表
CREATE TABLE `reports` (
    id CHAR(36) NOT NULL,
    hospital_id VARCHAR(20) NOT NULL,
    patient_id CHAR(36) NOT NULL,
    patient_name VARCHAR(100) NOT NULL COMMENT '患者姓名',
    analysis_ids JSON NOT NULL COMMENT '关联的 analysis_results.id 列表',
    report_type VARCHAR(30) NOT NULL COMMENT 'daily/weekly/final/custom',
    file_path VARCHAR(512) COMMENT '生成的 PDF 路径',
    file_size BIGINT,
    status VARCHAR(20) NOT NULL DEFAULT 'generating' COMMENT 'generating/completed/failed',
    error_message TEXT,
    is_deleted TINYINT(1) NOT NULL DEFAULT 0,
    generated_at DATETIME(6) DEFAULT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_patient (patient_id),
    KEY idx_status (status),
    KEY idx_hospital (hospital_id),
    KEY idx_deleted (is_deleted)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 版本化参考报告（受控流水线生成，供审批与正式报告晋升）
CREATE TABLE `reference_reports` (
    id VARCHAR(36) NOT NULL,
    analysis_id VARCHAR(36) NOT NULL,
    hospital_id VARCHAR(20) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    patient_name VARCHAR(100) NOT NULL,
    intended_use VARCHAR(20) NOT NULL,
    report_type VARCHAR(30) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'draft' COMMENT 'draft/approved/rejected/formal_registered',
    payload LONGTEXT NOT NULL,
    payload_sha256 VARCHAR(64) NOT NULL,
    schema_version INT NOT NULL DEFAULT 1,
    created_by VARCHAR(36) DEFAULT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) DEFAULT NULL,
    PRIMARY KEY (id),
    KEY idx_reference_analysis (analysis_id),
    KEY idx_reference_hospital (hospital_id),
    UNIQUE KEY uk_reference_analysis_payload (analysis_id, payload_sha256)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 审批事件（append-only）
CREATE TABLE `reference_report_approval_events` (
    id VARCHAR(36) NOT NULL,
    reference_report_id VARCHAR(36) NOT NULL,
    actor_id VARCHAR(36) NOT NULL,
    actor_name VARCHAR(100) NOT NULL,
    actor_role VARCHAR(20) NOT NULL,
    hospital_id VARCHAR(20) NOT NULL,
    decision VARCHAR(20) NOT NULL,
    comment TEXT,
    content_sha256 VARCHAR(64) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_approval_reference (reference_report_id),
    CONSTRAINT fk_approval_reference
        FOREIGN KEY (reference_report_id) REFERENCES reference_reports (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 正式报告与已批准参考报告的 1:1 绑定
CREATE TABLE `formal_report_links` (
    formal_report_id VARCHAR(36) NOT NULL,
    reference_report_id VARCHAR(36) NOT NULL,
    approval_event_id VARCHAR(36) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (formal_report_id),
    UNIQUE KEY uk_formal_reference (reference_report_id),
    UNIQUE KEY uk_formal_approval (approval_event_id),
    CONSTRAINT fk_formal_reference
        FOREIGN KEY (reference_report_id) REFERENCES reference_reports (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_formal_approval
        FOREIGN KEY (approval_event_id) REFERENCES reference_report_approval_events (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 科研分割结果（仅 research 模式使用）
CREATE TABLE `research_results` (
    id VARCHAR(36) NOT NULL,
    owner_id VARCHAR(36) NOT NULL,
    hospital_id VARCHAR(20) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    payload LONGTEXT NOT NULL,
    PRIMARY KEY (id),
    KEY idx_research_owner (owner_id, hospital_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `research_artifacts` (
    id VARCHAR(36) NOT NULL,
    result_id VARCHAR(36) NOT NULL,
    kind VARCHAR(16) NOT NULL,
    mime_type VARCHAR(64) NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    bytes BIGINT NOT NULL,
    raster_sha256 VARCHAR(64) DEFAULT NULL,
    PRIMARY KEY (id),
    KEY idx_research_artifact_result (result_id),
    CONSTRAINT fk_research_artifact_result
        FOREIGN KEY (result_id) REFERENCES research_results (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `research_association_events` (
    id VARCHAR(36) NOT NULL,
    result_id VARCHAR(36) NOT NULL,
    actor_id VARCHAR(36) NOT NULL,
    previous_patient_id VARCHAR(36) DEFAULT NULL,
    patient_id VARCHAR(36) DEFAULT NULL,
    created_at VARCHAR(40) NOT NULL,
    PRIMARY KEY (id),
    KEY idx_research_assoc_result (result_id),
    CONSTRAINT fk_research_assoc_result
        FOREIGN KEY (result_id) REFERENCES research_results (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
