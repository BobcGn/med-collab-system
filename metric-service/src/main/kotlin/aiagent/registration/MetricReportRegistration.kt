package aiagent.registration

import aiagent.tools.GeneratedReportPayload
import com.example.database.repository.MetricReportRegistrationRepository

/**
 * 登记已经通过受控流水线校验的分析结果与正式报告。
 */
internal fun interface MetricReportRegistration {
    suspend fun register(payload: GeneratedReportPayload)
}

/**
 * 生产接线：单个事务内同时 upsert analysis_results 与 reports。
 */
internal object DatabaseMetricReportRegistration : MetricReportRegistration {
    private val repository by lazy { MetricReportRegistrationRepository() }

    override suspend fun register(payload: GeneratedReportPayload) {
        repository.registerAnalysisAndReport(payload.analysis, payload.report)
    }
}
