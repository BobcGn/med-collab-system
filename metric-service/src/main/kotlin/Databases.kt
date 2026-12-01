package com.example

import database.table.AnalysisResults
import database.table.FormalReportLinks
import database.table.MedicalImages
import database.table.ReferenceReportApprovalEvents
import database.table.ReferenceReports
import database.table.Reports
import database.table.ResearchArtifacts
import database.table.ResearchAssociationEvents
import database.table.ResearchResults
import com.example.research.ResearchSettings
import io.ktor.server.application.*
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.transactions.transaction
import utils.ensureMySqlDatabaseExists
import utils.isMySqlJdbcUrl
import utils.toTiDbCompatibleJdbcUrl

fun Application.configureDatabases() {
    val configuredDatabaseUrl = environment.config.property("database.mysql.url").getString()
    val databaseUrl = toTiDbCompatibleJdbcUrl(configuredDatabaseUrl)
    val databaseUser = environment.config.property("database.mysql.user").getString()
    val databasePassword = environment.config.property("database.mysql.password").getString()
    val databaseDriver = environment.config.property("database.mysql.driver").getString()

    if (databaseUrl != configuredDatabaseUrl) {
        log.info("Metric service applied TiDB JDBC compatibility parameters")
    }

    if (isMySqlJdbcUrl(databaseUrl)) {
        val databaseName = ensureMySqlDatabaseExists(
            databaseUrl = databaseUrl,
            databaseUser = databaseUser,
            databasePassword = databasePassword,
            databaseDriver = databaseDriver,
        )
        log.info("Metric service database ready: {}", databaseName)
    }

    val database = Database.connect(
        url = databaseUrl,
        user = databaseUser,
        password = databasePassword,
        driver = databaseDriver
    )

    transaction(database) {
        SchemaUtils.createMissingTablesAndColumns(
            MedicalImages,
            AnalysisResults,
            Reports,
            ReferenceReports,
            ReferenceReportApprovalEvents,
            FormalReportLinks,
        )
        if (ResearchSettings.fromEnvironment().enabled) {
            SchemaUtils.createMissingTablesAndColumns(ResearchResults, ResearchArtifacts, ResearchAssociationEvents)
        }
    }

    log.info("Metric service database initialized with {}", databaseDriver)
}
