package com.example.database.repository

import dto.AnalysisResultDto
import dto.ReportDto
import org.jetbrains.exposed.sql.transactions.transaction

/**
 * 在同一次数据库事务中登记分析与正式报告。
 *
 * 该仓库只接受流水线已经通过校验的结构化载荷；它不重跑身份、像素、用途或质量门禁校验。
 */
class MetricReportRegistrationRepository {
    private val analysisRepository = AnalysisRepository()
    private val reportRepository = ReportRepository()

    suspend fun registerAnalysisAndReport(
        analysis: AnalysisResultDto.AnalysisResultComplete,
        report: ReportDto.ReportComplete,
    ): Pair<String, String> {
        return try {
            transaction {
                val analysisId = analysisRepository.upsertResult(analysis)
                val reportId = reportRepository.upsertReport(report)
                analysisId to reportId
            }
        } catch (e: Exception) {
            throw Exception("登记分析与正式报告失败: ${e.message}")
        }
    }
}
