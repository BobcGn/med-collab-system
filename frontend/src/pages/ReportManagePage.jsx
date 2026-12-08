import { Alert, Button, Card, Col, Row } from 'antd'
import { useRouter } from '../lib/routeContext'

export default function ReportManagePage() {
  const { navigate } = useRouter()

  const entries = [
    {
      key: 'metric-reports',
      title: 'Metric 报表管理',
      description: '按患者选择后查看或下载已生成的影像分析报表。',
      action: '进入报表管理',
      type: 'primary',
      path: '/metric/reports',
    },
    {
      key: 'image-analysis',
      title: '影像分析与报表生成',
      description: '从医学影像管理进入分析会话，确认结构化结果后生成报表。',
      action: '打开影像管理',
      type: 'default',
      path: '/metric/images',
    },
    {
      key: 'analysis-results',
      title: '分析结果管理',
      description: '查看已确认的结构化分析结果，追溯报表的数据来源。',
      action: '查看分析结果',
      type: 'default',
      path: '/metric/analyses',
    },
  ]

  return (
    <Card title="报表管理" extra={<span className="text-secondary">报表由影像分析结果驱动</span>}>
      <Alert
        className="state-block"
        type="info"
        showIcon
        title="报表必须基于已验证的结构化分析结果生成，本页仅提供进入各环节的入口。"
      />
      <Row gutter={[16, 16]}>
        {entries.map((entry) => (
          <Col key={entry.key} xs={24} md={8}>
            <Card size="small" title={entry.title} className="entry-card">
              <p className="text-secondary">{entry.description}</p>
              <Button type={entry.type} onClick={() => navigate(entry.path)}>
                {entry.action}
              </Button>
            </Card>
          </Col>
        ))}
      </Row>
    </Card>
  )
}
