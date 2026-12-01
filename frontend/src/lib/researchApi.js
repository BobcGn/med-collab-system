import { authStore } from './auth.js'
import { getGatewayOrigin, getMetricApiOrigin } from './runtimeConfig.js'
import {
  assertResearchDataUrl,
  assertResearchId,
  assertResearchPatients,
  assertResearchResult,
  ResearchContractError,
} from './researchContract.js'

// Separate from api.js: no response/header logging, refresh, retry or gateway fallback.
export const getResearchSessionKey = () => JSON.stringify([authStore.getToken(), authStore.getCurrentUser()])

export function getResearchApiBase() {
  const direct = import.meta.env?.VITE_RESEARCH_DIRECT_METRIC === 'true'
  const origin = direct ? getMetricApiOrigin() : getGatewayOrigin()
  return `${origin.replace(/\/+$/, '')}${direct ? '/research' : '/metric/research'}`
}

export class ResearchApiError extends Error {
  constructor(message, { status = null, code = 'RESEARCH_REQUEST_FAILED', payload = null, ambiguous = false } = {}) {
    super(message)
    this.name = 'ResearchApiError'
    this.status = status
    this.code = code
    this.payload = payload
    this.result = payload && Object.hasOwn(payload, 'result') ? payload.result : null
    this.ambiguous = ambiguous
  }
}

const abortError = () => new DOMException('科研请求已取消，登录状态或当前页面已改变。', 'AbortError')

// Dependency injection is only for dependency-free Node transport tests; runtime always uses authStore.
export function createResearchApi({
  sessionKey = getResearchSessionKey(),
  getSession = getResearchSessionKey,
  getToken = () => authStore.getToken(),
  subscribeAuth = (listener) => authStore.subscribe(listener),
  fetchImpl = (...args) => fetch(...args),
  baseUrl = null,
} = {}) {
  const request = async (path, { method = 'GET', body, signal, binary = false, validate } = {}) => {
    const controller = new AbortController()
    const current = () => getSession() === sessionKey
    const guard = () => {
      if (controller.signal.aborted || !current()) throw abortError()
    }
    const abort = () => controller.abort()
    const unsubscribe = subscribeAuth(() => { if (!current()) abort() })
    signal?.addEventListener('abort', abort, { once: true })
    if (signal?.aborted) abort()
    const writing = method !== 'GET'
    let responseStatus = null
    try {
      guard()
      const token = getToken()
      guard()
      if (!token) {
        throw new ResearchApiError('请先使用平台账号登录。', { status: 401, code: 'UNAUTHORIZED' })
      }
      const response = await fetchImpl(`${baseUrl || getResearchApiBase()}${path}`, {
        method,
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: binary ? 'image/png, image/jpeg' : 'application/json',
          ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
        signal: controller.signal,
        cache: 'no-store',
        credentials: 'omit',
        redirect: 'error',
      })
      guard()
      responseStatus = response.status
      if (!response.ok) {
        let payload = null
        try { payload = await response.json() } catch (_error) { /* Preserve HTTP failure, never convert to []. */ }
        guard()
        throw new ResearchApiError(
          typeof payload?.message === 'string' ? payload.message : '科研服务请求失败。',
          {
            status: response.status,
            code: typeof payload?.code === 'string' ? payload.code : 'RESEARCH_HTTP_ERROR',
            payload,
          },
        )
      }
      if (method === 'DELETE') {
        if (response.status !== 204) {
          throw new ResearchApiError('删除响应不符合契约，请刷新科研历史核对。', {
            status: response.status, code: 'RESEARCH_CONTRACT_MISMATCH', ambiguous: true,
          })
        }
        return null
      }
      const payload = binary ? await response.blob() : await response.json()
      guard()
      return validate ? validate(payload) : payload
    } catch (error) {
      if (controller.signal.aborted || !current() || error.name === 'AbortError') throw abortError()
      if (error instanceof ResearchApiError) throw error
      if (error instanceof ResearchContractError) {
        throw new ResearchApiError(error.message, { status: responseStatus, code: error.code, ambiguous: writing })
      }
      throw new ResearchApiError(
        writing
          ? '未收到可确认的服务响应；请求可能已创建或更改记录。请刷新科研历史核对，不会自动重发。'
          : '无法读取科研服务响应，请检查连接后手动刷新。',
        { status: responseStatus, code: 'RESEARCH_NETWORK_OR_RESPONSE_ERROR', ambiguous: writing },
      )
    } finally {
      unsubscribe()
      signal?.removeEventListener('abort', abort)
    }
  }
  return {
    segment(imageDataUrl, options = {}) {
      assertResearchDataUrl(imageDataUrl)
      return request('/segment', { ...options, method: 'POST', body: { imageDataUrl }, validate: assertResearchResult })
    },
    getResults(options = {}) {
      return request('/results', {
        ...options,
        validate: (results) => {
          if (!Array.isArray(results)) throw new ResearchContractError('results array')
          const ids = new Set()
          results.forEach((result) => {
            assertResearchResult(result)
            if (ids.has(result.id)) throw new ResearchContractError('duplicate result id')
            ids.add(result.id)
          })
          return results
        },
      })
    },
    getResult(id, options = {}) {
      assertResearchId(id)
      return request(`/results/${id}`, {
        ...options,
        validate: (result) => {
          assertResearchResult(result)
          if (result.id !== id) throw new ResearchContractError('requested result id')
          return result
        },
      })
    },
    getTestPatients(options = {}) {
      return request('/test-patients', { ...options, validate: assertResearchPatients })
    },
    associate(id, patientId, options = {}) {
      assertResearchId(id)
      if (patientId !== null) assertResearchId(patientId)
      return request(`/results/${id}/patient`, {
        ...options, method: 'PUT', body: { patientId },
        validate: (result) => {
          assertResearchResult(result)
          if (result.id !== id || result.patientId !== patientId) throw new ResearchContractError('association result id/patientId')
          return result
        },
      })
    },
    deleteResult(id, options = {}) {
      assertResearchId(id)
      return request(`/results/${id}`, { ...options, method: 'DELETE' })
    },
    getArtifact(id, options = {}) {
      assertResearchId(id)
      return request(`/artifacts/${id}`, { ...options, binary: true })
    },
  }
}
