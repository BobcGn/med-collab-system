import { useCallback, useEffect, useRef, useState } from 'react'
import { patientApi } from '../lib/api'
import { parseCollectionResponse } from '../lib/collection'

const DEFAULT_PAGE_SIZE = 10

export function usePagedPatients({ statusFilter = '', pageSize = DEFAULT_PAGE_SIZE } = {}) {
  const [patients, setPatients] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [pagination, setPagination] = useState({
    page: 0,
    size: pageSize,
    total: 0,
    totalPages: 1,
  })

  const requestIdRef = useRef(0)

  const loadPatients = useCallback(async (page = 0) => {
    const requestId = requestIdRef.current + 1
    requestIdRef.current = requestId

    setLoading(true)
    setError('')
    try {
      const params = { page, size: pageSize }
      if (statusFilter) {
        params.status = statusFilter
      }

      const result = await patientApi.getPatients(params)
      if (requestIdRef.current !== requestId) {
        return
      }

      const parsed = parseCollectionResponse(result, 'patients', pageSize)
      setPatients(parsed.items)
      setPagination((current) => ({
        ...current,
        page,
        size: pageSize,
        total: parsed.total,
        totalPages: parsed.totalPages,
      }))
    } catch (fetchError) {
      if (requestIdRef.current !== requestId) {
        return
      }
      setError(fetchError.message || '获取患者列表失败。')
      setPatients([])
    } finally {
      if (requestIdRef.current === requestId) {
        setLoading(false)
      }
    }
  }, [pageSize, statusFilter])

  const searchPatients = useCallback(async (keyword) => {
    const trimmed = `${keyword || ''}`.trim()
    if (!trimmed) {
      await loadPatients(0)
      return
    }

    const requestId = requestIdRef.current + 1
    requestIdRef.current = requestId

    setLoading(true)
    setError('')
    try {
      const result = await patientApi.searchPatients({
        keyword: trimmed,
        page: 0,
        size: pageSize,
        ...(statusFilter ? { status: statusFilter } : {}),
      })
      if (requestIdRef.current !== requestId) {
        return
      }

      const parsed = parseCollectionResponse(result, 'patients', pageSize)
      setPatients(parsed.items)
      setPagination((current) => ({
        ...current,
        page: 0,
        size: pageSize,
        total: parsed.total,
        totalPages: parsed.totalPages,
      }))
    } catch (fetchError) {
      if (requestIdRef.current !== requestId) {
        return
      }
      setError(fetchError.message || '搜索失败。')
      setPatients([])
    } finally {
      if (requestIdRef.current === requestId) {
        setLoading(false)
      }
    }
  }, [loadPatients, pageSize, statusFilter])

  useEffect(() => {
    loadPatients(0)
  }, [statusFilter])

  return {
    patients,
    loading,
    error,
    pagination,
    loadPatients,
    searchPatients,
    setError,
  }
}
