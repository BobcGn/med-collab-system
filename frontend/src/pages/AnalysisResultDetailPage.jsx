import { useEffect, useState } from 'react'
import { Alert, Descriptions, Empty, Input, Pagination, Select, Space, Spin } from 'antd'
import { metricApi, patientApi } from '../lib/api'
import { useRouter } from '../lib/routeContext'
import { calculateAge, formatBloodType, formatDateTime, formatGender, formatPatientStatus } from '../lib/display'
import { resolveDoctorLabel } from '../lib/options'
import { normalizeAnalysisResult } from '../lib/metricAnalysis'
import { MissingContextGuard } from '../components/MissingContextGuard'

export default function AnalysisResultDetailPage() {
  const { goBack, location } = useRouter()
  const query = new URLSearchParams(location.search)
  const patientId = query.get('patientId') || ''
  const patientName = query.get('patientName') || ''
  const hasContext = Boolean(patientId || patientName)
  const [patient, setPatient] = useState(null)
  const [results, setResults] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [searchKeyword, setSearchKeyword] = useState('')
  const [analysisTypeFilter, setAnalysisTypeFilter] = useState('')
  const [page, setPage] = useState(0)
  const [expandedId, setExpandedId] = useState('')
  const pageSize = 5

  useEffect(() => {
    if (!hasContext) {
      return undefined
    }

    let active = true

    const loadData = async () => {
      setLoading(true)
      setError('')
      try {
        const [patientResult, analysisResult] = await Promise.all([
          patientId ? patientApi.getPatientById(patientId).catch(() => null) : Promise.resolve(null),
          patientName ? metricApi.getAnalysisResultsByPatientName(patientName) : Promise.resolve([]),
        ])

        if (!active) {
          return
        }

        setPatient(patientResult)
        const rawList = Array.isArray(analysisResult) ? analysisResult : analysisResult?.analyses || []
        setResults(rawList.map(normalizeAnalysisResult))
      } catch (fetchError) {
        if (active) {
          setError(fetchError.message || '加载分析结果失败。')
          setResults([])
        }
      } finally {
        if (active) {
          setLoading(false)
        }
      }
    }

    loadData()

    return () => {
      active = false
    }
  }, [patientId, patientName])

  const filteredResults = results.filter((item) => {
    const matchesType = analysisTypeFilter ? item.analysisType === analysisTypeFilter : true
    const keyword = searchKeyword.trim().toLowerCase()
    const matchesSearch = keyword
      ? `${item.result} ${item.doctorDiagnosis || ''} ${item.detailSearchText || ''}`.toLowerCase().includes(keyword)
      : true
    return matchesType && matchesSearch
  })

  const pagedResults = filteredResults.slice(page * pageSize, page * pageSize + pageSize)
  const totalPages = Math.max(1, Math.ceil(filteredResults.length / pageSize))

  if (!hasContext) {
    return (
      <MissingContextGuard
        message="缺少患者信息，无法加载分析结果"
        detail="分析结果详情需要通过患者进入，请从患者列表选择患者后重试。"
      />
    )
  }

  return (
    <div className="page-grid">
      <section className="panel">
        <div className="section-header">
          <div>
            <h2>分析结果详情</h2>
            <p>患者：{patientName}</p>
          </div>
          <button type="button" className="button button-secondary" onClick={goBack}>
            返回
          </button>
        </div>
        <Descriptions column={{ xs: 1, sm: 2, lg: 4 }} size="small" bordered>
          <Descriptions.Item label="病历号">{patientId || patient?.patientId || patient?.id || '-'}</Descriptions.Item>
          <Descriptions.Item label="姓名">{patient?.name || patientName || '-'}</Descriptions.Item>
          <Descriptions.Item label="性别">{formatGender(patient?.gender)}</Descriptions.Item>
          <Descriptions.Item label="年龄">{patient?.age || calculateAge(patient?.birthDate)}</Descriptions.Item>
          <Descriptions.Item label="血型">{formatBloodType(patient?.bloodType)}</Descriptions.Item>
          <Descriptions.Item label="主治医生">
            {resolveDoctorLabel(patient)}
          </Descriptions.Item>
          <Descriptions.Item label="状态">{formatPatientStatus(patient?.status)}</Descriptions.Item>
          <Descriptions.Item label="最近就诊">{formatDateTime(patient?.lastVisitDate)}</Descriptions.Item>
        </Descriptions>
      </section>

      <section className="panel">
        <Space wrap style={{ marginBottom: 16 }}>
          <Input
            allowClear
            placeholder="搜索分析摘要、诊断或指标"
            value={searchKeyword}
            onChange={(event) => {
              setSearchKeyword(event.target.value)
              setPage(0)
            }}
            style={{ width: 280 }}
          />
          <Select
            value={analysisTypeFilter}
            onChange={(value) => {
              setAnalysisTypeFilter(value)
              setPage(0)
            }}
            style={{ width: 160 }}
            options={[
              { value: '', label: '全部类型' },
              ...[...new Set(results.map((item) => item.analysisType).filter(Boolean))]
                .map((item) => ({ value: item, label: item })),
            ]}
          />
        </Space>

        <Spin spinning={loading} />
        {error ? <Alert className="state-block" type="error" showIcon title={error} /> : null}

        {!loading && !error ? (
          filteredResults.length === 0 ? (
            <Empty description="暂无分析结果" />
          ) : (
            <>
              <div className="result-stack">
                {pagedResults.map((item) => (
                  <article key={item.id} className="result-card">
                    <div className="result-card-top">
                      <div>
                        <h3>{item.analysisType}</h3>
                        <p>{formatDateTime(item.analysisDate)}</p>
                      </div>
                      <span className={`result-status ${item.status}`}>{item.statusText}</span>
                    </div>
                    <p className="result-summary-text">{item.result}</p>
                    <div className="result-metadata">
                      <span>置信度：{item.confidence != null ? `${item.confidence}%` : '未提供'}</span>
                      <span>医生诊断：{item.doctorDiagnosis || '暂无'}</span>
                    </div>
                    <button
                      type="button"
                      className="button button-secondary small"
                      onClick={() => setExpandedId((current) => current === item.id ? '' : item.id)}
                    >
                      {expandedId === item.id ? '收起详情' : '展开详情'}
                    </button>
                    {expandedId === item.id ? (
                      <div className="result-detail-grid">
                        {item.detailItems.length > 0 ? (
                          item.detailItems.map((detail) => (
                            <div key={`${item.id}-${detail.label}-${detail.value}`} className="metric-card">
                              <span>{detail.label}</span>
                              <strong>{detail.value}</strong>
                            </div>
                          ))
                        ) : (
                          <pre className="report-preview">{item.rawMetricsText || '暂无结构化指标。'}</pre>
                        )}
                      </div>
                    ) : null}
                  </article>
                ))}
              </div>
              <Pagination
                current={page + 1}
                pageSize={pageSize}
                total={filteredResults.length}
                showSizeChanger={false}
                onChange={(next) => setPage(next - 1)}
                style={{ marginTop: 16, textAlign: 'right' }}
              />
            </>
          )
        ) : null}
      </section>
    </div>
  )
}
