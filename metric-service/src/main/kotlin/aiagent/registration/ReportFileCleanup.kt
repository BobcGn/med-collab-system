package aiagent.registration

import com.example.isDescendantPath
import com.example.resolveProjectSubdirectory
import org.slf4j.LoggerFactory
import java.nio.file.Files
import java.nio.file.Path

private val logger = LoggerFactory.getLogger("aiagent.registration.ReportFileCleanup")

/**
 * 登记失败时删除本次刚生成的报告文件。
 *
 * 只允许删除项目 reports 目录内的文件；任何目录外路径、空路径或删除异常都只记录日志，不抛出。
 */
internal fun deleteGeneratedReportFile(filePath: String?) {
    if (filePath.isNullOrBlank()) {
        return
    }

    try {
        val reportsRoot = resolveProjectSubdirectory("reports")
        val candidate = Path.of(filePath).toAbsolutePath().normalize()
        if (!isDescendantPath(candidate, reportsRoot)) {
            logger.warn("Refusing to delete a report outside the reports directory: {}", candidate)
            return
        }

        if (Files.deleteIfExists(candidate)) {
            logger.info("Deleted orphan report after registration failure: {}", candidate)
        }
    } catch (error: Exception) {
        logger.warn("Failed to delete orphan report {}: {}", filePath, error.message)
    }
}
