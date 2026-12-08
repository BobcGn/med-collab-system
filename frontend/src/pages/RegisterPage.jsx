import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Descriptions, Form, Input, Select, Space } from 'antd'
import { authApi } from '../lib/api'
import { useRouter } from '../lib/routeContext'
import { activeOptions, roleLabel, trimToEmpty } from '../lib/display'
import { buildLoginPrefillSearch } from '../lib/loginHelpers'
import { toDepartmentOptions, toHospitalOptions } from '../lib/options'
import { AppLink } from '../components/shared'

export default function RegisterPage() {
  const { navigate } = useRouter()
  const [form] = Form.useForm()
  const [loading, setLoading] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [registerSuccess, setRegisterSuccess] = useState(false)
  const [registeredAccount, setRegisteredAccount] = useState(null)
  const [copySuccess, setCopySuccess] = useState(false)
  const [copyError, setCopyError] = useState(false)
  const [hospitals, setHospitals] = useState([])
  const [departments, setDepartments] = useState([])
  const [directoryError, setDirectoryError] = useState('')

  const role = Form.useWatch('role', form) || 'doctor'
  const hospitalId = Form.useWatch('hospitalId', form)

  const hospitalOptions = useMemo(() => toHospitalOptions(hospitals), [hospitals])
  const departmentOptions = useMemo(() => toDepartmentOptions(departments), [departments])

  useEffect(() => {
    let active = true
    authApi.getAllHospitals()
      .then((result) => {
        if (active) {
          setHospitals(activeOptions(result))
        }
      })
      .catch((error) => {
        console.error('加载医院列表失败:', error)
        if (active) {
          setDirectoryError('医院列表加载失败，请稍后刷新重试。')
        }
      })

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!hospitalId || role === 'admin') {
      setDepartments([])
      return
    }

    let active = true
    authApi.getHospitalDepartments(hospitalId)
      .then((result) => {
        if (active) {
          setDepartments(activeOptions(result))
        }
      })
      .catch((error) => {
        console.error('加载科室列表失败:', error)
        if (active) {
          setDirectoryError('科室列表加载失败，请重新选择医院或稍后重试。')
        }
      })

    return () => {
      active = false
    }
  }, [hospitalId, role])

  const handleFinish = async (values) => {
    setLoading(true)
    setErrorMessage('')

    try {
      const response = await authApi.register({
        role: values.role,
        hospitalId: values.role === 'admin' ? null : trimToEmpty(values.hospitalId),
        deptCode: values.role === 'admin' ? null : trimToEmpty(values.deptCode),
        fullName: trimToEmpty(values.fullName),
        password: values.password,
      })

      const username = response?.user?.username || ''
      const serialNumber = username.startsWith('ADMIN-')
        ? username.slice('ADMIN-'.length)
        : username.split('-').pop() || username

      setRegisteredAccount({
        role: response?.user?.role || values.role,
        username,
        serialNumber,
        hospitalId: response?.user?.hospitalId || trimToEmpty(values.hospitalId),
        deptCode: response?.user?.deptCode || trimToEmpty(values.deptCode),
      })
      setRegisterSuccess(true)
    } catch (error) {
      setErrorMessage(error.message || '注册失败，请稍后重试。')
    } finally {
      setLoading(false)
    }
  }

  const copySerialNumber = async () => {
    try {
      await navigator.clipboard.writeText(registeredAccount?.serialNumber || '')
      setCopySuccess(true)
      setCopyError(false)
      window.setTimeout(() => setCopySuccess(false), 1500)
    } catch (error) {
      console.error('复制失败:', error)
      setCopyError(true)
    }
  }

  const navigateToLoginWithAccount = () => {
    const query = buildLoginPrefillSearch(registeredAccount)
    navigate(`/login${query ? `?${query}` : ''}`, { replace: true })
  }

  if (registerSuccess) {
    return (
      <div className="auth-page">
        <div className="auth-card">
          <div className="auth-header">
            <div className="shell-kicker">Registration Complete</div>
            <h2>账号已创建</h2>
            <p>请记录以下登录信息。返回登录页后将自动为你填入可登录的账号信息。</p>
          </div>
          <div className="serial-display">{registeredAccount?.serialNumber}</div>
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label="完整账号">{registeredAccount?.username || '-'}</Descriptions.Item>
            <Descriptions.Item label="角色">{roleLabel(registeredAccount?.role)}</Descriptions.Item>
            <Descriptions.Item label="所属医院">{registeredAccount?.hospitalId || '-'}</Descriptions.Item>
            <Descriptions.Item label="所属科室">{registeredAccount?.deptCode || '-'}</Descriptions.Item>
          </Descriptions>
          {copyError ? <Alert className="state-block" type="error" showIcon title="复制失败，请手动选中序列号复制。" /> : null}
          <Space style={{ marginTop: 16 }}>
            <Button onClick={copySerialNumber}>{copySuccess ? '已复制' : '复制序列号'}</Button>
            <Button type="primary" onClick={navigateToLoginWithAccount}>前往登录</Button>
          </Space>
        </div>
      </div>
    )
  }

  return (
    <div className="auth-page">
      <div className="auth-card auth-card-wide">
        <div className="auth-header">
          <div className="shell-kicker">Create Account</div>
          <h2>创建平台账号</h2>
          <p>管理员和医护用户都可以通过当前表单注册。</p>
        </div>

        {directoryError ? <Alert className="state-block" type="error" showIcon title={directoryError} /> : null}
        {errorMessage ? <Alert className="state-block" type="error" showIcon title={errorMessage} /> : null}

        <Form
          form={form}
          layout="vertical"
          requiredMark
          initialValues={{ role: 'doctor', fullName: '', hospitalId: '', deptCode: '', password: '', confirmPassword: '' }}
          onFinish={handleFinish}
          onValuesChange={(changed) => {
            if ('role' in changed || 'hospitalId' in changed) {
              form.setFieldValue('deptCode', '')
            }
          }}
        >
          <Form.Item name="role" label="角色" rules={[{ required: true, message: '请选择角色' }]}>
            <Select
              options={[
                { value: 'admin', label: '管理员' },
                { value: 'doctor', label: '医生' },
                { value: 'nurse', label: '护士' },
                { value: 'receptionist', label: '前台' },
              ]}
            />
          </Form.Item>

          <Form.Item
            name="fullName"
            label="姓名"
            rules={[{ required: true, message: '请输入姓名' }]}
          >
            <Input placeholder="请输入姓名" />
          </Form.Item>

          {role !== 'admin' ? (
            <>
              <Form.Item
                name="hospitalId"
                label="所属医院"
                rules={[{ required: true, message: '请选择医院' }]}
              >
                <Select
                  placeholder="请选择医院"
                  options={hospitalOptions}
                />
              </Form.Item>

              <Form.Item
                name="deptCode"
                label={role === 'receptionist' ? '所属科室（可选）' : '所属科室'}
                rules={[
                  {
                    required: role === 'doctor' || role === 'nurse',
                    message: '请选择科室',
                  },
                ]}
              >
                <Select
                  placeholder={role === 'receptionist' ? '无需选择' : '请选择科室'}
                  options={departmentOptions}
                />
              </Form.Item>
            </>
          ) : null}

          <Form.Item
            name="password"
            label="密码"
            rules={[
              { required: true, message: '请输入密码' },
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
            label="确认密码"
            dependencies={['password']}
            rules={[
              { required: true, message: '请再次输入密码' },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue('password') === value) {
                    return Promise.resolve()
                  }
                  return Promise.reject(new Error('两次输入的密码不一致'))
                },
              }),
            ]}
          >
            <Input.Password placeholder="再次输入密码" autoComplete="new-password" />
          </Form.Item>

          <Space>
            <Button type="primary" htmlType="submit" loading={loading}>
              注册
            </Button>
            <AppLink to="/login" className="text-link">返回登录</AppLink>
          </Space>
        </Form>
      </div>
    </div>
  )
}
