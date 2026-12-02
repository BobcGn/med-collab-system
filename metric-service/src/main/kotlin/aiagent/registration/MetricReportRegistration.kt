package aiagent.registration

import aiagent.tools.GeneratedReportPayload
import com.example.database.repository.MetricReportRegistrationRepository
import com.example.database.repository.ReferenceReportDraft
import java.util.UUID

/**
 * 登记已经通过受控流水线校验的分析结果与正式报告，并生成版本化参考报告。
 */
internal fun interface MetricReportRegistration {
    suspend fun register(payload: GeneratedReportPayload, actorUserId: String?)
}

/**
 * 生产接线：单个事务内 upsert analysis_results、reports，并插入 reference_reports 草稿。
 */
internal object DatabaseMetricReportRegistration : MetricReportRegistration {
    private val repository by lazy { MetricReportRegistrationRepository() }

    override suspend fun register(payload: GeneratedReportPayload, actorUserId: String?) {
        val canonical = ReferencePayloadCodec.canonical(payload)
        val draft = ReferenceReportDraft(
            id = UUID.randomUUID().toString(),
            analysisId = payload.analysisId.ifBlank { payload.analysis.id },
            hospitalId = payload.analysis.hospitalId,
            patientId = payload.analysis.patientId,
            patientName = payload.analysis.patientName,
            intendedUse = payload.intendedUse,
            reportType = payload.report.reportType,
            payloadJson = canonical,
            payloadSha256 = ReferencePayloadCodec.sha256(canonical),
            schemaVersion = 1,
            createdBy = actorUserId,
        )
        repository.registerAnalysisAndReport(payload.analysis, payload.report, draft)
    }
}
