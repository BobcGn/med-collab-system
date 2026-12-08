import { useEffect, useState } from 'react'
import { Alert, App as AntApp, Empty, Input, Pagination, Select, Space, Spin } from 'antd'
import { metricApi } from '../lib/api'
import { useRouter } from '../lib/routeContext'
import { formatDateTime } from '../lib/display'
import { MissingContextGuard } from '../components/MissingContextGuard'

export default function ReportListPage() {
  const { message } = AntApp.useApp()
  const { goBack, location } = useRouter()
  const query = new URLSearchParams(location.search)
  const patientName = query.get('patientName') || ''
  const hasContext = Boolean(patientName)
  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [reportTypeFilter, setReportTypeFilter] = useState('')
  const [searchKeyword, setSearchKeyword] = useState('')
  const [page, setPage] = useState(0)
  const [activeReportId, setActiveReportId] = useState('')
  const pageSize = 5

  useEffect(() => {
    if (!hasContext) {
      return undefined
    }

    let active = true
    setLoading(true)
    metricApi.getReportsByPatientName(patientName)
      .then((result) => {
        if (!active) {
          return
        }
        const rawList = Array.isArray(result) ? result : result?.reports || []
        setReports(rawList.map((report) => ({
          id: report.id,
          reportTitle: `${report.patientName || patientName} ${report.reportType || '报表'}`,
          reportType: report.reportType || '未分类',
          reportDate: report.generatedAt || report.createdAt,
          reportContent: report.errorMessage || report.filePath || '暂无报表内容预览',
          status: report.status || 'unknown',
          statusText: {
            completed: '已完成',
            generated: '已生成',
            pending: '处理中',
            failed: '失败',
          }[report.status] || report.status || '未知状态',
          filePath: report.filePath || '',
          fileName: report.filePath ? report.filePath.split('/').pop() : '',
        })))
      })
      .catch((fetchError) => {
        if (active) {
          setError(fetchError.message || '加载报表失败。')
          setReports([])
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [patientName])

  const filteredReports = reports.filter((report) => {
    const matchesType = reportTypeFilter ? report.reportType === reportTypeFilter : true
    const keyword = searchKeyword.trim().toLowerCase()
    const matchesKeyword = keyword
      ? `${report.reportTitle} ${report.reportContent}`.toLowerCase().includes(keyword)
      : true
    return matchesType && matchesKeyword
  })

  const pagedReports = filteredReports.slice(page * pageSize, page * pageSize + pageSize)
  const totalPages = Math.max(1, Math.ceil(filteredReports.length / pageSize))

  const openReportFile = async (report, disposition) => {
    if (!report.filePath) {
      return
    }

    setActiveReportId(report.id)
    try {
      const { blob, fileName } = await metricApi.getReportFile(report.id, disposition)
      const blobUrl = URL.createObjectURL(blob)
      if (disposition === 'attachment') {
        const link = document.createElement('a')
        link.href = blobUrl
        link.download = fileName || report.fileName || `${report.reportTitle}.pdf`
        document.body.appendChild(link)
        link.click()
        link.remove()
      } else {
        window.open(blobUrl, '_blank', 'noopener,noreferrer')
      }
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000)
    } catch (fetchError) {
      message.error(fetchError.message || '获取报表文件失败。')
    } finally {
      setActiveReportId('')
    }
  }

  if (!hasContext) {
    return (
      <MissingContextGuard
        message="缺少患者信息，无法加载报表"
        detail="报表列表需要通过患者进入，请从患者列表选择患者后重试。"
      />
    )
  }

  return (
    <div className="page-grid">
      <section className="panel">
        <div className="section-header">
          <div>
            <h2>报表列表</h2>
            <p>患者：{patientName}</p>
          </div>
          <button type="button" className="button button-secondary" onClick={goBack}>
            返回
          </button>
        </div>

        <Space wrap style={{ marginBottom: 16 }}>
          <Input
            allowClear
            placeholder="搜索报表标题或内容"
            value={searchKeyword}
            onChange={(event) => {
              setSearchKeyword(event.target.value)
              setPage(0)
            }}
            style={{ width: 280 }}
          />
          <Select
            value={reportTypeFilter}
            onChange={(value) => {
              setReportTypeFilter(value)
              setPage(0)
            }}
            style={{ width: 160 }}
            options={[
              { value: '', label: '全部类型' },
              ...[...new Set(reports.map((report) => report.reportType).filter(Boolean))]
                .map((reportType) => ({ value: reportType, label: reportType })),
            ]}
          />
        </Space>

        <Spin spinning={loading} />
        {error ? <Alert className="state-block" type="error" showIcon title={error} /> : null}

        {!loading && !error ? (
          filteredReports.length === 0 ? (
            <Empty description="暂无报表数据" />
          ) : (
            <>
              <div className="result-stack">
                {pagedReports.map((report) => (
                  <article key={report.id} className="result-card">
                    <div className="result-card-top">
                      <div>
                        <h3>{report.reportTitle}</h3>
                        <p>{formatDateTime(report.reportDate)}</p>
                      </div>
                      <span className={`result-status ${report.status}`}>{report.statusText}</span>
                    </div>
                    <p className="result-summary-text">{report.reportContent}</p>
                    <div className="table-actions">
                      <button type="button" className="button button-secondary small" disabled={!report.filePath || activeReportId === report.id} onClick={() => openReportFile(report, 'inline')}>
                        预览
                      </button>
                      <button type="button" className="button button-primary small" disabled={!report.filePath || activeReportId === report.id} onClick={() => openReportFile(report, 'attachment')}>
                        下载
                      </button>
                    </div>
                  </article>
                ))}
              </div>
              <Pagination
                current={page + 1}
                pageSize={pageSize}
                total={filteredReports.length}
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
