package com.example.database.repository

import dto.AnalysisResultDto
import dto.ReportDto
import org.jetbrains.exposed.sql.transactions.transaction

/**
 * 在同一次数据库事务中登记分析、正式报告与参考报告草稿。
 *
 * 该仓库只接受流水线已经通过校验的结构化载荷；它不重跑身份、像素、用途或质量门禁校验。
 */
internal class MetricReportRegistrationRepository {
    private val analysisRepository = AnalysisRepository()
    private val reportRepository = ReportRepository()
    private val referenceReportRepository = ReferenceReportRepository()

    suspend fun registerAnalysisAndReport(
        analysis: AnalysisResultDto.AnalysisResultComplete,
        report: ReportDto.ReportComplete,
        reference: ReferenceReportDraft? = null,
        includeReport: Boolean = true,
    ): Pair<String, String> {
        return try {
            transaction {
                val analysisId = analysisRepository.upsertResult(analysis)
                val reportId = if (includeReport) reportRepository.upsertReport(report) else ""
                reference?.let { referenceReportRepository.insertDraft(it.copy(analysisId = analysisId)) }
                analysisId to reportId
            }
        } catch (e: Exception) {
            throw Exception("登记分析与正式报告失败: ${e.message}")
        }
    }
}
