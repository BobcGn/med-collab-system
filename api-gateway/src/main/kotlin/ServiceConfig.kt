package com.example

import io.ktor.server.config.*

object ServiceConfig {
    private var config: ApplicationConfig? = null

    @Volatile
    private var servicesCache: Map<String, ServiceConfigItem>? = null

    fun initConfig(applicationConfig: ApplicationConfig) {
        config = applicationConfig
        servicesCache = null
    }

    val services: Map<String, ServiceConfigItem>
        get() = servicesCache ?: buildServices().also { servicesCache = it }

    private fun buildServices(): Map<String, ServiceConfigItem> = mapOf(
        "auth" to ServiceConfigItem(
            name = "认证服务",
            baseUrl = config?.config("services.auth")?.property("baseUrl")?.getString() ?: "http://localhost:8081",
            pathPrefix = config?.config("services.auth")?.property("pathPrefix")?.getString() ?: "/api/auth"
        ),
        "patient" to ServiceConfigItem(
            name = "患者服务",
            baseUrl = config?.config("services.patient")?.property("baseUrl")?.getString() ?: "http://localhost:8082",
            pathPrefix = config?.config("services.patient")?.property("pathPrefix")?.getString() ?: "/patients"
        ),
        "metric" to ServiceConfigItem(
            name = "指标服务",
            baseUrl = config?.config("services.metric")?.property("baseUrl")?.getString() ?: "http://localhost:8083",
            pathPrefix = config?.config("services.metric")?.property("pathPrefix")?.getString() ?: "/metric"
        ),
    )
}

data class ServiceConfigItem(
    val name: String,
    val baseUrl: String,
    val pathPrefix: String
)
