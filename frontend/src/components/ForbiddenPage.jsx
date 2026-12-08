import { Button, Result, Space } from 'antd'
import { useRouter } from '../lib/routeContext'
import { useAuthState } from '../hooks/useAuthState'
import { roleLabel } from '../lib/display'

export default function ForbiddenPage({ pathname }) {
  const { navigate } = useRouter()
  const auth = useAuthState()

  return (
    <Result
      status="403"
      title="无权访问该页面"
      subTitle={`当前角色（${roleLabel(auth.user?.role)}）没有访问 ${pathname || '该页面'} 的权限。`}
      extra={(
        <Space>
          <Button type="primary" onClick={() => navigate('/dashboard')}>返回工作台</Button>
          <Button onClick={() => navigate('/help')}>查看帮助</Button>
        </Space>
      )}
    />
  )
}
