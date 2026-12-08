package com.example

import io.ktor.server.application.*
import io.ktor.server.websocket.*
import kotlin.time.Duration.Companion.seconds

fun main(args: Array<String>) {
    io.ktor.server.netty.EngineMain.main(args)
}

fun Application.module() {
    // 0. 初始化服务配置（加载环境变量和配置文件）
    ServiceConfig.initConfig(environment.config)

    // WebSocket 代理需要服务端 WebSockets 插件
    install(WebSockets) {
        pingPeriod = 20.seconds
        timeout = 20.seconds
        maxFrameSize = Long.MAX_VALUE
        masking = false
    }

    // 1. 配置HTTP(CORS等)
    configureHTTP()

    // 2. 配置JSON序列化
    configureSerialization()

    // 3. 配置JWT认证
    configureSecurity()

    // 4. 配置路由转发
    configureRouting()

    // 5. 配置监控指标
    configureMonitoring()
}