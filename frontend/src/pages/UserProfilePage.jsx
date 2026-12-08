import { useEffect, useState } from 'react'
import { Alert, App as AntApp, Button, Card, Descriptions, Form, Input, Space, Spin } from 'antd'
import { authApi } from '../lib/api'
import { authStore } from '../lib/auth'
import { useAuthState } from '../hooks/useAuthState'
import { formatDateTime, roleLabel } from '../lib/display'
import { resolveDepartmentLabel, resolveHospitalLabel } from '../lib/options'
import { ADMIN_ROLE } from '../lib/constants'
import { Modal } from '../components/shared'

export default function UserProfilePage() {
  const { message } = AntApp.useApp()
  const auth = useAuthState()
  const [passwordFormRef] = Form.useForm()
  const [usernameFormRef] = Form.useForm()
  const [user, setUser] = useState(auth.user)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const [changingPassword, setChangingPassword] = useState(false)
  const [changingUsername, setChangingUsername] = useState(false)
  const [passwordLoading, setPasswordLoading] = useState(false)
  const [usernameLoading, setUsernameLoading] = useState(false)

  const fetchCurrentUser = async () => {
    setLoading(true)
    setError('')

    try {
      const userData = await authApi.getCurrentUser()
      setUser(userData)
      authStore.setCurrentUser(userData)
    } catch (fetchError) {
      setError(fetchError.message || '获取用户信息失败。')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchCurrentUser()
  }, [])

  const closeModals = () => {
    setChangingPassword(false)
    setChangingUsername(false)
    setFormError('')
    passwordFormRef.resetFields()
    usernameFormRef.resetFields()
  }

  const submitPasswordChange = async (values) => {
    setFormError('')
    setPasswordLoading(true)
    try {
      await authApi.changePassword({
        oldPassword: values.oldPassword,
        newPassword: values.newPassword,
      })
      closeModals()
      message.success('密码修改成功。')
    } catch (submitError) {
      setFormError(submitError.message || '密码修改失败。')
    } finally {
      setPasswordLoading(false)
    }
  }

  const submitUsernameChange = async (values) => {
    setFormError('')
    setUsernameLoading(true)
    try {
      await authApi.changeUsername(values.newUsername)
      await fetchCurrentUser()
      closeModals()
      message.success('用户名修改成功。')
    } catch (submitError) {
      setFormError(submitError.message || '用户名修改失败。')
    } finally {
      setUsernameLoading(false)
    }
  }

  if (loading) {
    return <Spin className="state-block" />
  }

  if (error) {
    return <Alert className="state-block" type="error" showIcon title={error} />
  }

  return (
    <>
      <Card
        title="个人中心"
        extra={(
          <Space>
            <Button onClick={() => setChangingPassword(true)}>修改密码</Button>
            {user?.role === ADMIN_ROLE ? (
              <Button type="primary" onClick={() => setChangingUsername(true)}>修改用户名</Button>
            ) : null}
          </Space>
        )}
      >
        <Descriptions column={{ xs: 1, sm: 2, lg: 3 }} size="middle" bordered>
          <Descriptions.Item label="姓名">{user?.fullName || '-'}</Descriptions.Item>
          <Descriptions.Item label="用户名">{user?.username || '-'}</Descriptions.Item>
          <Descriptions.Item label="角色">{roleLabel(user?.role)}</Descriptions.Item>
          <Descriptions.Item label="医院">{resolveHospitalLabel(user)}</Descriptions.Item>
          <Descriptions.Item label="科室">{resolveDepartmentLabel(user)}</Descriptions.Item>
          <Descriptions.Item label="创建时间">{formatDateTime(user?.createdAt)}</Descriptions.Item>
        </Descriptions>
      </Card>

      <Modal
        open={changingPassword}
        title="修改密码"
        onClose={closeModals}
        footer={(
          <Space>
            <Button onClick={closeModals}>取消</Button>
            <Button type="primary" loading={passwordLoading} onClick={() => passwordFormRef.submit()}>保存</Button>
          </Space>
        )}
      >
        {formError ? <Alert className="state-block" type="error" showIcon title={formError} /> : null}
        <Form form={passwordFormRef} layout="vertical" requiredMark onFinish={submitPasswordChange}>
          <Form.Item
            name="oldPassword"
            label="旧密码"
            rules={[{ required: true, message: '请输入旧密码' }]}
          >
            <Input.Password placeholder="请输入当前密码" autoComplete="current-password" />
          </Form.Item>
          <Form.Item
            name="newPassword"
            label="新密码"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 8, message: '密码长度至少为 8 位' },
              {
                pattern: /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}$/,
                message: '至少 8 位，并包含大小写字母和数字',
              },
            ]}
          >
            <Input.Password placeholder="至少 8 位，包含大小写字母和数字" autoComplete="new-password" />
          </Form.Item>
          <Form.Item
            name="confirmPassword"
            label="确认新密码"
            dependencies={['newPassword']}
            rules={[
              { required: true, message: '请再次输入新密码' },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue('newPassword') === value) {
                    return Promise.resolve()
                  }
                  return Promise.reject(new Error('两次输入的密码不一致'))
                },
              }),
            ]}
          >
            <Input.Password placeholder="再次输入新密码" autoComplete="new-password" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={changingUsername}
        title="修改管理员用户名"
        onClose={closeModals}
        footer={(
          <Space>
            <Button onClick={closeModals}>取消</Button>
            <Button type="primary" loading={usernameLoading} onClick={() => usernameFormRef.submit()}>保存</Button>
          </Space>
        )}
      >
        {formError ? <Alert className="state-block" type="error" showIcon title={formError} /> : null}
        <Form form={usernameFormRef} layout="vertical" requiredMark onFinish={submitUsernameChange}>
          <Form.Item
            name="newUsername"
            label="新用户名"
            rules={[{ required: true, message: '请输入新用户名' }]}
          >
            <Input placeholder="请输入新用户名" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}
