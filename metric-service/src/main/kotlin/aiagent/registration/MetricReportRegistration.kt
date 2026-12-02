package aiagent.registration

import aiagent.tools.GeneratedReportPayload
import com.example.database.repository.MetricReportRegistrationRepository
import com.example.database.repository.ReferenceReportDraft
import reference.ReferenceReportSettings
import java.util.UUID

/**
 * 登记已经通过受控流水线校验的分析结果与正式报告，并生成版本化参考报告。
 *
 * 当 `approvalRequired=true` 时只登记分析与参考报告草稿，不写正式报告行；
 * 正式报告只能由审批晋升接口创建。
 */
internal fun interface MetricReportRegistration {
    suspend fun register(payload: GeneratedReportPayload, actorUserId: String?)
}

internal object DatabaseMetricReportRegistration : MetricReportRegistration {
    private val repository by lazy { MetricReportRegistrationRepository() }
    private val settings by lazy { ReferenceReportSettings.fromEnvironment() }

    override suspend fun register(payload: GeneratedReportPayload, actorUserId: String?) {
        register(payload, actorUserId, settings)
    }

    internal suspend fun register(
        payload: GeneratedReportPayload,
        actorUserId: String?,
        settings: ReferenceReportSettings,
    ) {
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
        repository.registerAnalysisAndReport(
            analysis = payload.analysis,
            report = payload.report,
            reference = draft,
            includeReport = !settings.approvalRequired,
        )
    }
}
