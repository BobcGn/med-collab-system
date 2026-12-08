import { Button, Result, Space } from 'antd'
import { useRouter } from '../lib/routeContext'

export function MissingContextGuard({ message, detail }) {
  const { goBack, navigate } = useRouter()

  return (
    <Result
      status="warning"
      title={message || '页面参数不完整'}
      subTitle={detail || '请从患者列表重新进入该页面。'}
      extra={(
        <Space>
          <Button type="primary" onClick={() => goBack()}>返回上一页</Button>
          <Button onClick={() => navigate('/patients/list')}>患者列表</Button>
        </Space>
      )}
    />
  )
}
