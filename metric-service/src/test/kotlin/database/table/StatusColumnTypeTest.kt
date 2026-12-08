package database.table

import org.jetbrains.exposed.sql.VarCharColumnType
import kotlin.test.Test
import kotlin.test.assertTrue

class StatusColumnTypeTest {
    @Test
    fun `status columns are varchar so MySQL strict mode accepts defaults`() {
        // MySQL 8 严格模式不接受 TEXT 列的 DEFAULT，状态列必须是 VARCHAR。
        assertTrue(MedicalImages.status.columnType is VarCharColumnType)
        assertTrue(AnalysisResults.status.columnType is VarCharColumnType)
        assertTrue(Reports.status.columnType is VarCharColumnType)
    }
}
