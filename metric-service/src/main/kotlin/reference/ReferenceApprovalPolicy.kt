package reference

import dto.ReportDto

internal fun requiresApproval(reportType: String): Boolean =
    !reportType.endsWith("_RESEARCH_REPORT")

internal fun enforceReportApproval(
    report: ReportDto.ReportComplete,
    settings: ReferenceReportSettings,
) {
    if (settings.approvalRequired && requiresApproval(report.reportType)) {
        throw ReferenceFailure(
            409,
            "APPROVAL_REQUIRED",
            "Formal report registration requires an approved reference report",
        )
    }
}
