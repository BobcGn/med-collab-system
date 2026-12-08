import { authStore } from './auth'
import { getGatewayWsOrigin } from './runtimeConfig'

const buildWsUrl = (origin, path) => {
  const token = authStore.getToken()
  const params = new URLSearchParams()

  if (token) {
    params.set('token', token)
  }

  const query = params.toString()
  return `${origin}${path}${query ? `?${query}` : ''}`
}

// 两个 WebSocket 都经网关代理，避免绕过网关认证直连微服务端口。
export const connectNotificationSocket = () => {
  return new WebSocket(buildWsUrl(getGatewayWsOrigin(), '/ws/notifications'))
}

export const connectMetricAiSocket = () => {
  return new WebSocket(buildWsUrl(getGatewayWsOrigin(), '/ws/ai-agent'))
}
