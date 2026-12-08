const resolveBrowserHost = () => window.location.hostname || 'localhost'
const resolveHttpProtocol = () => window.location.protocol || 'http:'
const resolveWsProtocol = () => (resolveHttpProtocol() === 'https:' ? 'wss:' : 'ws:')

const buildOrigin = (protocol, port) => `${protocol}//${resolveBrowserHost()}:${port}`

const normalizeConfiguredOrigin = (origin, fallbackProtocol) => {
  if (!origin) {
    return null
  }

  if (origin.startsWith('http://') || origin.startsWith('https://') || origin.startsWith('ws://') || origin.startsWith('wss://')) {
    return origin
  }

  return `${fallbackProtocol}//${origin}`
}

export const getGatewayOrigin = () => {
  return normalizeConfiguredOrigin(import.meta.env.VITE_GATEWAY_ORIGIN, resolveHttpProtocol())
    || buildOrigin(resolveHttpProtocol(), import.meta.env.VITE_GATEWAY_PORT || 8088)
}

// WebSocket 统一走网关代理；如需显式覆盖，可设置 VITE_GATEWAY_WS_ORIGIN。
export const getGatewayWsOrigin = () => {
  return normalizeConfiguredOrigin(import.meta.env.VITE_GATEWAY_WS_ORIGIN, resolveWsProtocol())
    || getGatewayOrigin().replace(/^http/i, 'ws')
}
