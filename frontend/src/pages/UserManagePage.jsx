import { useEffect, useMemo, useState } from 'react'
import { Alert, App as AntApp, Button, Card, Descriptions, Form, Input, Popconfirm, Select, Space, Table } from 'antd'
import { authApi } from '../lib/api'
import { ADMIN_ROLE, DOCTOR_ROLE, NURSE_ROLE, RECEPTIONIST_ROLE } from '../lib/constants'
import { parseCollectionResponse } from '../lib/collection'
import { activeOptions, formatDateTime, roleLabel, trimToEmpty } from '../lib/display'
import { resolveDepartmentLabel, resolveHospitalLabel, toDepartmentOptions, toHospitalOptions } from '../lib/options'
import { Modal } from '../components/shared'

export function createEmptyUserForm() {
  return {
    hospitalId: '',
    deptCode: '',
    fullName: '',
    password: '',
    role: DOCTOR_ROLE,
    username: '',
    userSeq: '',
  }
}

export default function UserManagePage() {
  const { message } = AntApp.useApp()
  const [form] = Form.useForm()
  const [resetForm] = Form.useForm()
  const [users, setUsers] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [formLoading, setFormLoading] = useState(false)
  const [formError, setFormError] = useState('')
  const [searchKeyword, setSearchKeyword] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [pagination, setPagination] = useState({
    page: 0,
    size: 10,
    total: 0,
    totalPages: 1,
  })
  const [hospitals, setHospitals] = useState([])
  const [departments, setDepartments] = useState([])
  const [modal, setModal] = useState({ type: '', payload: null })

  const formRole = Form.useWatch('role', form) || DOCTOR_ROLE
  const formHospitalId = Form.useWatch('hospitalId', form)

  const hospitalOptions = useMemo(() => toHospitalOptions(hospitals), [hospitals])
  const departmentOptions = useMemo(() => toDepartmentOptions(departments), [departments])

  useEffect(() => {
    authApi.getAllHospitals()
      .then((result) => setHospitals(activeOptions(result)))
      .catch((fetchError) => {
        console.error('加载医院列表失败:', fetchError)
        message.error('医院列表加载失败，医院选择可能不完整。')
      })
  }, [message])

  useEffect(() => {
    if (!formHospitalId || formRole === ADMIN_ROLE) {
      setDepartments([])
      return
    }

    authApi.getHospitalDepartments(formHospitalId)
      .then((result) => setDepartments(activeOptions(result)))
      .catch((fetchError) => {
        console.error('加载科室列表失败:', fetchError)
        message.error('科室列表加载失败，科室选择可能不完整。')
      })
  }, [formHospitalId, formRole, message])

  const loadUsers = async (page = pagination.page) => {
    setLoading(true)
    setError('')
    try {
      const params = {
        page,
        size: pagination.size,
      }
      if (roleFilter) {
        params.role = roleFilter
      }

      const result = await authApi.getAllUsers(params)
      const parsed = parseCollectionResponse(result, 'users', pagination.size)
      setUsers(parsed.items)
      setPagination((current) => ({
        ...current,
        page,
        total: parsed.total,
        totalPages: parsed.totalPages,
      }))
    } catch (fetchError) {
      setError(fetchError.message || '获取用户列表失败。')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadUsers(0)
  }, [roleFilter])

  const userColumns = [
    { title: '姓名', dataIndex: 'fullName', key: 'fullName', render: (v) => v || '-' },
    { title: '用户名', dataIndex: 'username', key: 'username', render: (v) => v || '-' },
    { title: '角色', dataIndex: 'role', key: 'role', render: (v) => roleLabel(v) },
    { title: '医院', key: 'hospital', render: (_, r) => resolveHospitalLabel(r) },
    { title: '科室', key: 'dept', render: (_, r) => resolveDepartmentLabel(r) },
    { title: '创建时间', dataIndex: 'createdAt', key: 'createdAt', render: (v) => formatDateTime(v) },
    {
      title: '操作',
      key: 'actions',
      width: 260,
      render: (_, user) => (
        <Space size={4} wrap>
          <Button size="small" onClick={() => setModal({ type: 'view', payload: user })}>查看</Button>
          <Button size="small" onClick={() => openEditModal(user)}>编辑</Button>
          <Button size="small" onClick={() => openResetModal(user)}>重置密码</Button>
          <Popconfirm
            title="确定要删除该用户吗？"
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => deleteUser(user)}
          >
            <Button size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const executeSearch = async () => {
    if (!searchKeyword.trim()) {
      loadUsers(0)
      return
    }

    setLoading(true)
    setError('')
    try {
      const result = await authApi.searchUsers(searchKeyword.trim())
      const parsed = parseCollectionResponse(result, 'users', pagination.size)
      setUsers(parsed.items)
      setPagination((current) => ({
        ...current,
        page: 0,
        total: parsed.total,
        totalPages: parsed.totalPages,
      }))
    } catch (fetchError) {
      setError(fetchError.message || '搜索失败。')
    } finally {
      setLoading(false)
    }
  }

  const openCreateModal = () => {
    setFormError('')
    setModal({ type: 'create', payload: null })
    form.setFieldsValue(createEmptyUserForm())
  }

  const openEditModal = (user) => {
    setFormError('')
    setModal({ type: 'edit', payload: user })
    form.setFieldsValue({
      hospitalId: user.hospitalId || '',
      deptCode: user.deptCode || '',
      fullName: user.fullName || '',
      password: '',
      role: user.role || DOCTOR_ROLE,
      username: user.username || '',
      userSeq: user.userSeq || '',
    })
  }

  const openResetModal = (user) => {
    setFormError('')
    setModal({ type: 'reset-password', payload: user })
    resetForm.resetFields()
  }

  const closeModal = () => {
    setModal({ type: '', payload: null })
    setFormError('')
    form.resetFields()
    resetForm.resetFields()
  }

  const submitUser = async (values) => {
    setFormLoading(true)
    setFormError('')
    try {
      if (modal.type === 'edit') {
        await authApi.updateUser(modal.payload.id, {
          fullName: values.fullName,
          role: values.role,
          hospitalId: values.role === ADMIN_ROLE ? null : trimToEmpty(values.hospitalId),
          deptCode: values.role === ADMIN_ROLE ? null : trimToEmpty(values.deptCode),
        })
      } else {
        await authApi.createUser({
          hospitalId: values.role === ADMIN_ROLE ? null : values.hospitalId,
          deptCode: values.role === ADMIN_ROLE ? null : values.deptCode,
          fullName: values.fullName,
          password: values.password,
          role: values.role,
        })
      }

      await loadUsers(0)
      message.success(modal.type === 'edit' ? '用户信息已更新。' : '用户已创建。')
      closeModal()
    } catch (submitError) {
      setFormError(submitError.message || '保存用户失败。')
    } finally {
      setFormLoading(false)
    }
  }

  const submitResetPassword = async (values) => {
    setFormError('')
    setFormLoading(true)
    try {
      await authApi.resetPassword(modal.payload.id, values.newPassword)
      closeModal()
      message.success('密码重置成功。')
    } catch (submitError) {
      setFormError(submitError.message || '重置密码失败。')
    } finally {
      setFormLoading(false)
    }
  }

  const deleteUser = async (user) => {
    setFormLoading(true)
    try {
      await authApi.deleteUser(user.id)
      await loadUsers(0)
      message.success('用户已删除。')
    } catch (submitError) {
      message.error(submitError.message || '删除用户失败。')
    } finally {
      setFormLoading(false)
    }
  }

  return (
    <Card
      title="用户管理"
      extra={<Button type="primary" onClick={openCreateModal}>新增用户</Button>}
    >
      <Space wrap style={{ marginBottom: 16 }}>
        <Input
          allowClear
          placeholder="搜索姓名或用户名"
          value={searchKeyword}
          onChange={(event) => setSearchKeyword(event.target.value)}
          onPressEnter={executeSearch}
          style={{ width: 220 }}
        />
        <Select
          value={roleFilter}
          onChange={setRoleFilter}
          style={{ width: 140 }}
          options={[
            { value: '', label: '全部角色' },
            { value: DOCTOR_ROLE, label: '医生' },
            { value: NURSE_ROLE, label: '护士' },
            { value: RECEPTIONIST_ROLE, label: '前台' },
            { value: ADMIN_ROLE, label: '管理员' },
          ]}
        />
        <Button onClick={executeSearch}>搜索</Button>
        <Button onClick={() => loadUsers(0)}>刷新</Button>
      </Space>

      {error ? <Alert className="state-block" type="error" showIcon title={error} /> : null}

      <Table
        rowKey="id"
        loading={loading}
        columns={userColumns}
        dataSource={users}
        locale={{ emptyText: '暂无用户数据' }}
        pagination={{
          current: pagination.page + 1,
          pageSize: pagination.size,
          total: pagination.total,
          showSizeChanger: false,
          showTotal: (total) => `共 ${total} 条`,
          onChange: (page) => loadUsers(page - 1),
        }}
      />

      <Modal
        open={modal.type === 'create' || modal.type === 'edit'}
        title={modal.type === 'edit' ? '编辑用户' : '新增用户'}
        onClose={closeModal}
        footer={(
          <Space>
            <Button onClick={closeModal}>取消</Button>
            <Button type="primary" loading={formLoading} onClick={() => form.submit()}>保存</Button>
          </Space>
        )}
      >
        {formError ? <Alert className="state-block" type="error" showIcon title={formError} /> : null}
        <Form
          form={form}
          layout="vertical"
          requiredMark
          initialValues={createEmptyUserForm()}
          onFinish={submitUser}
          onValuesChange={(changed) => {
            if ('role' in changed || 'hospitalId' in changed) {
              form.setFieldValue('deptCode', '')
            }
          }}
        >
          <Form.Item name="role" label="角色" rules={[{ required: true, message: '请选择角色' }]}>
            <Select
              options={[
                { value: DOCTOR_ROLE, label: '医生' },
                { value: NURSE_ROLE, label: '护士' },
                { value: RECEPTIONIST_ROLE, label: '前台' },
                { value: ADMIN_ROLE, label: '管理员' },
              ]}
            />
          </Form.Item>

          {formRole !== 'admin' ? (
            <>
              <Form.Item name="hospitalId" label="医院" rules={[{ required: true, message: '请选择医院' }]}>
                <Select
                  placeholder="请选择医院"
                  options={hospitalOptions}
                />
              </Form.Item>
              <Form.Item
                name="deptCode"
                label={formRole === RECEPTIONIST_ROLE ? '科室（可选）' : '科室'}
                rules={[
                  { required: formRole === DOCTOR_ROLE || formRole === NURSE_ROLE, message: '请选择科室' },
                ]}
              >
                <Select
                  placeholder={formRole === RECEPTIONIST_ROLE ? '无需选择（可选）' : '请选择科室'}
                  options={departmentOptions}
                />
              </Form.Item>
            </>
          ) : null}

          <Form.Item name="fullName" label="姓名" rules={[{ required: true, message: '请输入姓名' }]}>
            <Input placeholder="请输入姓名" />
          </Form.Item>

          {modal.type === 'create' ? (
            <Form.Item
              name="password"
              label="初始密码"
              rules={[
                { required: true, message: '请输入初始密码' },
                { min: 8, message: '密码至少 8 位' },
              ]}
            >
              <Input.Password placeholder="至少 8 位" autoComplete="new-password" />
            </Form.Item>
          ) : null}
        </Form>
      </Modal>

      <Modal open={modal.type === 'view'} title="用户详情" onClose={closeModal}>
        {modal.payload ? (
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label="姓名">{modal.payload.fullName || '-'}</Descriptions.Item>
            <Descriptions.Item label="用户名">{modal.payload.username || '-'}</Descriptions.Item>
            <Descriptions.Item label="角色">{roleLabel(modal.payload.role)}</Descriptions.Item>
            <Descriptions.Item label="医院">{resolveHospitalLabel(modal.payload)}</Descriptions.Item>
            <Descriptions.Item label="科室">{resolveDepartmentLabel(modal.payload)}</Descriptions.Item>
            <Descriptions.Item label="创建时间">{formatDateTime(modal.payload.createdAt)}</Descriptions.Item>
          </Descriptions>
        ) : null}
      </Modal>

      <Modal
        open={modal.type === 'reset-password'}
        title="重置密码"
        onClose={closeModal}
        footer={(
          <Space>
            <Button onClick={closeModal}>取消</Button>
            <Button type="primary" loading={formLoading} onClick={() => resetForm.submit()}>确认重置</Button>
          </Space>
        )}
      >
        {formError ? <Alert className="state-block" type="error" showIcon title={formError} /> : null}
        <Form form={resetForm} layout="vertical" requiredMark onFinish={submitResetPassword}>
          <Form.Item
            name="newPassword"
            label="新密码"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 8, message: '密码至少 8 位' },
            ]}
          >
            <Input.Password placeholder="至少 8 位" autoComplete="new-password" />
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
    </Card>
  )
}
