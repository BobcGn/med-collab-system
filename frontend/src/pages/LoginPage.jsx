import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Form, Input, Radio, Select, Space } from 'antd'
import { authApi } from '../lib/api'
import { authStore } from '../lib/auth'
import { useRouter } from '../lib/routeContext'
import { activeOptions, roleLabel, trimToEmpty } from '../lib/display'
import { ADMIN_ROLE, DOCTOR_ROLE, NURSE_ROLE, RECEPTIONIST_ROLE } from '../lib/constants'
import { SERIAL_PATTERN, buildLoginUsername, getLoginErrorMessage, isFullAccountIdentifier } from '../lib/loginHelpers'
import { toDepartmentOptions, toHospitalOptions } from '../lib/options'
import { AppLink } from '../components/shared'

export default function LoginPage({ redirectTo }) {
  const { location, navigate } = useRouter()
  const [form] = Form.useForm()
  const [loading, setLoading] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [resolvedAccount, setResolvedAccount] = useState(null)
  const [resolving, setResolving] = useState(false)
  const [resolveError, setResolveError] = useState('')
  const [hospitals, setHospitals] = useState([])
  const [departments, setDepartments] = useState([])
  const [directoryError, setDirectoryError] = useState('')

  const identifier = Form.useWatch('identifier', form) ?? ''
  const role = Form.useWatch('role', form) ?? DOCTOR_ROLE
  const hospitalId = Form.useWatch('hospitalId', form) ?? ''
  const deptCode = Form.useWatch('deptCode', form) ?? ''

  const hospitalOptions = useMemo(() => toHospitalOptions(hospitals), [hospitals])
  const departmentOptions = useMemo(() => toDepartmentOptions(departments), [departments])

  useEffect(() => {
    const params = new URLSearchParams(location.search)
    const requestedRole = params.get('role')
    const nextRole = [ADMIN_ROLE, DOCTOR_ROLE, NURSE_ROLE, RECEPTIONIST_ROLE].includes(requestedRole) ? requestedRole : DOCTOR_ROLE
    const serialNumber = trimToEmpty(params.get('serialNumber'))
    const nextHospitalId = trimToEmpty(params.get('hospitalId'))
    const nextDeptCode = trimToEmpty(params.get('deptCode'))

    if (!params.has('role') && !serialNumber && !nextHospitalId && !nextDeptCode) {
      return
    }

    form.setFieldsValue({
      identifier: serialNumber || form.getFieldValue('identifier') || '',
      role: nextRole,
      hospitalId: nextRole === ADMIN_ROLE ? '' : nextHospitalId,
      deptCode: nextRole === ADMIN_ROLE ? '' : nextDeptCode,
    })
  }, [location.search, form])

  useEffect(() => {
    const currentIdentifier = trimToEmpty(identifier)
    if (!isFullAccountIdentifier(currentIdentifier)) {
      setResolvedAccount(null)
      setResolveError('')
      setResolving(false)
      return
    }

    let active = true
    setResolvedAccount(null)
    setResolving(true)
    setResolveError('')

    const timer = setTimeout(() => {
      authApi.resolveAccount(currentIdentifier)
        .then((result) => {
          if (!active) {
            return
          }
          setResolvedAccount(result)
          form.setFieldsValue({
            role: result.role || form.getFieldValue('role'),
            hospitalId: result.hospitalId || '',
            deptCode: result.deptCode || '',
          })
        })
        .catch((error) => {
          if (!active) {
            return
          }
          setResolvedAccount(null)
          setResolveError(
            error?.status === 404
              ? '未找到该账号，请检查完整用户名或用户 ID。'
              : error?.message || '账号解析失败，请稍后重试。'
          )
        })
        .finally(() => {
          if (active) {
            setResolving(false)
          }
        })
    }, 300)

    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [identifier, form])

  const handleIdentifierChange = (event) => {
    setErrorMessage('')
    const trimmed = event.target.value.trim()
    if (!isFullAccountIdentifier(trimmed)) {
      setResolvedAccount(null)
      setResolveError('')
    }
  }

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
    if (!hospitalId) {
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
  }, [hospitalId])

  const knownIdentifier = trimToEmpty(identifier)
  const serialNumber = SERIAL_PATTERN.test(knownIdentifier) ? knownIdentifier : ''
  const loginUsernamePreview = resolvedAccount?.username
    || buildLoginUsername({ role, hospitalId, deptCode, serialNumber })
  const accountLocked = Boolean(resolvedAccount) || resolving

  const handleSubmit = async (values) => {
    setErrorMessage('')

    const submittedIdentifier = trimToEmpty(values.identifier)
    let username = ''

    if (isFullAccountIdentifier(submittedIdentifier)) {
      if (!resolvedAccount) {
        setErrorMessage(resolving ? '正在匹配账号，请稍候。' : '请检查完整用户名或用户 ID。')
        return
      }
      username = resolvedAccount.username
    } else {
      if (!SERIAL_PATTERN.test(submittedIdentifier)) {
        setErrorMessage('请输入 6 位序列号，或粘贴管理员提供的完整用户名/用户 ID。')
        return
      }
      if (values.role !== ADMIN_ROLE && !trimToEmpty(values.hospitalId)) {
        setErrorMessage('请输入 6 位序列号，并选择医院。')
        return
      }
      if ((values.role === DOCTOR_ROLE || values.role === NURSE_ROLE) && !trimToEmpty(values.deptCode)) {
        setErrorMessage('请输入 6 位序列号，并选择科室。')
        return
      }
      username = buildLoginUsername({
        role: values.role,
        hospitalId: values.hospitalId,
        deptCode: values.deptCode,
        serialNumber: submittedIdentifier,
      })
    }

    if (!username) {
      setErrorMessage('账号信息不完整，请检查后重试。')
      return
    }

    setLoading(true)
    try {
      const result = await authApi.login({
        username,
        password: values.password,
      })

      authStore.setToken(result.token)
      authStore.setCurrentUser(result.user)

      const userRole = result.user?.role
      const redirectMap = {
        admin: redirectTo || '/dashboard',
        doctor: redirectTo || '/patients/list',
        nurse: redirectTo || '/patients/list',
        receptionist: redirectTo || '/registration',
      }
      navigate(redirectMap[userRole] || redirectTo || '/dashboard', { replace: true })
    } catch (error) {
      setErrorMessage(getLoginErrorMessage(error))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-header">
          <div className="shell-kicker">React Client</div>
          <h2>医工协同创新平台</h2>
          <p>请输入账号信息以继续访问平台。</p>
        </div>

        <Form
          form={form}
          layout="vertical"
          requiredMark={false}
          initialValues={{
            identifier: '',
            role: DOCTOR_ROLE,
            hospitalId: '',
            deptCode: '',
            password: '',
          }}
          onFinish={handleSubmit}
        >
          <Form.Item
            name="identifier"
            label="账号 / 序列号"
            rules={[{ required: true, message: '请输入 6 位序列号，或完整用户名 / 用户 ID' }]}
          >
            <Input
              placeholder="6 位序列号，或粘贴完整用户名 / 用户 ID"
              autoComplete="username"
              onChange={handleIdentifierChange}
            />
          </Form.Item>

          <Form.Item name="role" label="身份选择">
            <Radio.Group
              optionType="button"
              buttonStyle="solid"
              disabled={accountLocked}
              options={[
                { value: ADMIN_ROLE, label: '管理员' },
                { value: DOCTOR_ROLE, label: '医生' },
                { value: NURSE_ROLE, label: '护士' },
                { value: RECEPTIONIST_ROLE, label: '前台' },
              ]}
            />
          </Form.Item>

          {role !== ADMIN_ROLE ? (
            <>
              <Form.Item
                name="hospitalId"
                label="所属医院"
                rules={[{ required: true, message: '请选择医院' }]}
              >
                <Select
                  placeholder="请选择医院"
                  disabled={accountLocked}
                  options={hospitalOptions}
                />
              </Form.Item>
              <Form.Item
                name="deptCode"
                label={role === DOCTOR_ROLE ? '所属科室' : '所属科室（可选）'}
                rules={[{ required: role === DOCTOR_ROLE, message: '请选择科室' }]}
              >
                <Select
                  placeholder={role === DOCTOR_ROLE ? '请选择科室' : '无需选择'}
                  disabled={accountLocked}
                  options={departmentOptions}
                />
              </Form.Item>
            </>
          ) : null}

          <Form.Item
            name="password"
            label="密码"
            rules={[{ required: true, message: '请输入密码' }]}
          >
            <Input.Password placeholder="请输入密码" autoComplete="current-password" />
          </Form.Item>

          {resolving ? <Alert className="state-block" type="info" showIcon title="正在匹配账号..." /> : null}
          {directoryError ? <Alert className="state-block" type="error" showIcon title={directoryError} /> : null}
          {resolveError ? <Alert className="state-block" type="error" showIcon title={resolveError} /> : null}
          {resolvedAccount ? (
            <Alert
              className="state-block"
              type="info"
              showIcon
              title={`已自动匹配：${roleLabel(resolvedAccount.role)} · ${resolvedAccount.hospitalName || resolvedAccount.hospitalId || '无医院'} · ${resolvedAccount.deptName || resolvedAccount.deptCode || '无科室'} · 序列号 ${resolvedAccount.userSeq}`}
            />
          ) : null}
          {!resolvedAccount && serialNumber && (!hospitalId || ((role === DOCTOR_ROLE || role === NURSE_ROLE) && !deptCode)) ? (
            <Alert className="state-block" type="info" showIcon title="6 位序列号需要配合医院/科室登录，请选择后再提交。" />
          ) : null}

          <Alert
            className="state-block"
            type="info"
            title={(
              <span>
                当前登录账号：<code className="inline-code">{loginUsernamePreview || '请输入 6 位序列号，或粘贴完整用户名/用户 ID'}</code>
              </span>
            )}
          />

          {errorMessage ? <Alert className="state-block" type="error" showIcon title={errorMessage} /> : null}

          <Space>
            <Button type="primary" htmlType="submit" loading={loading}>
              登录
            </Button>
            <AppLink to="/register" className="text-link">还没有账号？立即注册</AppLink>
          </Space>
        </Form>
      </div>
    </div>
  )
}
