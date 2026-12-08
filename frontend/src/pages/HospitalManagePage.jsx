import { useEffect, useMemo, useState } from 'react'
import { Alert, App as AntApp, Button, Card, Descriptions, Form, Input, Popconfirm, Select, Space, Table, Tabs } from 'antd'
import { authApi } from '../lib/api'
import { activeOptions } from '../lib/display'
import { toHospitalOptions } from '../lib/options'
import { Modal } from '../components/shared'

export default function HospitalManagePage() {
  const { message } = AntApp.useApp()
  const [activeTab, setActiveTab] = useState('hospitals')
  const [hospitals, setHospitals] = useState([])
  const [departments, setDepartments] = useState([])
  const [hospitalSearch, setHospitalSearch] = useState('')
  const [departmentSearch, setDepartmentSearch] = useState('')
  const [departmentHospitalId, setDepartmentHospitalId] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [formLoading, setFormLoading] = useState(false)
  const [formError, setFormError] = useState('')
  const [modal, setModal] = useState({ type: '', payload: null })
  const [hospitalForm] = Form.useForm()
  const [departmentForm] = Form.useForm()

  const hospitalOptions = useMemo(() => toHospitalOptions(hospitals), [hospitals])

  const loadHospitals = async () => {
    setLoading(true)
    setError('')
    try {
      const result = await authApi.getAllHospitals()
      setHospitals(activeOptions(result))
    } catch (fetchError) {
      setError(fetchError.message || '获取医院列表失败。')
    } finally {
      setLoading(false)
    }
  }

  const loadDepartments = async (hospitalId = departmentHospitalId) => {
    if (!hospitalId) {
      setDepartments([])
      return
    }

    setLoading(true)
    setError('')
    try {
      const result = await authApi.getHospitalDepartments(hospitalId)
      setDepartments(activeOptions(result))
    } catch (fetchError) {
      setError(fetchError.message || '获取科室列表失败。')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadHospitals()
  }, [])

  const filteredHospitals = hospitals.filter((hospital) => {
    if (!hospitalSearch.trim()) {
      return true
    }
    return hospital.name?.includes(hospitalSearch.trim()) || hospital.id?.includes(hospitalSearch.trim())
  })

  const filteredDepartments = departments.filter((department) => {
    if (!departmentSearch.trim()) {
      return true
    }
    return department.name?.includes(departmentSearch.trim()) || department.id?.includes(departmentSearch.trim())
  })

  const closeModal = () => {
    setModal({ type: '', payload: null })
    setFormError('')
    hospitalForm.resetFields()
    departmentForm.resetFields()
  }

  const openHospitalModal = (type, payload = null) => {
    setFormError('')
    setModal({ type, payload })
    if (type === 'edit-hospital') {
      hospitalForm.setFieldsValue({ id: payload.id, name: payload.name })
    } else {
      hospitalForm.resetFields()
    }
  }

  const openDepartmentModal = (type, payload = null) => {
    setFormError('')
    setModal({ type, payload })
    if (type === 'edit-department') {
      departmentForm.setFieldsValue({
        id: payload.id,
        hospitalId: payload.hospitalId,
        name: payload.name,
      })
    } else {
      departmentForm.setFieldsValue({ id: '', hospitalId: departmentHospitalId, name: '' })
    }
  }

  const submitHospital = async (values) => {
    setFormLoading(true)
    setFormError('')
    try {
      if (modal.type === 'edit-hospital') {
        await authApi.updateHospital(modal.payload.id, { name: values.name })
      } else {
        await authApi.createHospital({ id: values.id, name: values.name })
      }
      await loadHospitals()
      message.success(modal.type === 'edit-hospital' ? '医院已更新。' : '医院已创建。')
      closeModal()
    } catch (submitError) {
      setFormError(submitError.message || '保存医院失败。')
    } finally {
      setFormLoading(false)
    }
  }

  const submitDepartment = async (values) => {
    setFormLoading(true)
    setFormError('')
    try {
      if (modal.type === 'edit-department') {
        await authApi.updateDepartment(modal.payload.id, { name: values.name })
      } else {
        await authApi.createDepartment({
          id: values.id,
          hospitalId: values.hospitalId,
          name: values.name,
        })
      }
      await loadDepartments(values.hospitalId || departmentHospitalId)
      message.success(modal.type === 'edit-department' ? '科室已更新。' : '科室已创建。')
      closeModal()
    } catch (submitError) {
      setFormError(submitError.message || '保存科室失败。')
    } finally {
      setFormLoading(false)
    }
  }

  const hospitalColumns = [
    { title: 'ID', dataIndex: 'id', key: 'id' },
    { title: '名称', dataIndex: 'name', key: 'name' },
    {
      title: '操作',
      key: 'actions',
      width: 220,
      render: (_, hospital) => (
        <Space size={4} wrap>
          <Button size="small" onClick={() => setModal({ type: 'view-hospital', payload: hospital })}>查看</Button>
          <Button size="small" onClick={() => openHospitalModal('edit-hospital', hospital)}>编辑</Button>
          <Popconfirm
            title={`确定删除医院「${hospital.name}」吗？`}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => deleteItem('delete-hospital', hospital)}
          >
            <Button size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const departmentColumns = [
    { title: 'ID', dataIndex: 'id', key: 'id' },
    {
      title: '医院',
      key: 'hospital',
      render: (_, d) => hospitals.find((hospital) => hospital.id === d.hospitalId)?.name || d.hospitalId,
    },
    { title: '名称', dataIndex: 'name', key: 'name' },
    {
      title: '操作',
      key: 'actions',
      width: 220,
      render: (_, department) => (
        <Space size={4} wrap>
          <Button size="small" onClick={() => setModal({ type: 'view-department', payload: department })}>查看</Button>
          <Button size="small" onClick={() => openDepartmentModal('edit-department', department)}>编辑</Button>
          <Popconfirm
            title={`确定删除科室「${department.name}」吗？`}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => deleteItem('delete-department', department)}
          >
            <Button size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const deleteItem = async (type, item) => {
    setFormLoading(true)
    try {
      if (type === 'delete-hospital') {
        await authApi.deleteHospital(item.id)
        await loadHospitals()
        message.success('医院已删除。')
      } else {
        await authApi.deleteDepartment(item.id)
        await loadDepartments()
        message.success('科室已删除。')
      }
    } catch (submitError) {
      message.error(submitError.message || '删除失败。')
    } finally {
      setFormLoading(false)
    }
  }

  return (
    <Card title="医院与科室管理">
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          {
            key: 'hospitals',
            label: '医院管理',
            children: (
              <>
                <Space wrap style={{ marginBottom: 16 }}>
                  <Input
                    allowClear
                    placeholder="搜索医院名称或 ID"
                    value={hospitalSearch}
                    onChange={(event) => setHospitalSearch(event.target.value)}
                    style={{ width: 220 }}
                  />
                  <Button onClick={loadHospitals}>刷新</Button>
                  <Button type="primary" onClick={() => openHospitalModal('create-hospital')}>新增医院</Button>
                </Space>
                {error ? <Alert className="state-block" type="error" showIcon title={error} /> : null}
                <Table
                  rowKey="id"
                  loading={loading}
                  dataSource={filteredHospitals}
                  locale={{ emptyText: '暂无医院数据' }}
                  pagination={false}
                  columns={hospitalColumns}
                />
              </>
            ),
          },
          {
            key: 'departments',
            label: '科室管理',
            children: (
              <>
                <Space wrap style={{ marginBottom: 16 }}>
                  <Select
                    value={departmentHospitalId || undefined}
                    onChange={(hospitalId) => {
                      setDepartmentHospitalId(hospitalId)
                      loadDepartments(hospitalId)
                    }}
                    placeholder="请选择医院"
                    style={{ width: 220 }}
                    options={hospitalOptions}
                  />
                  <Input
                    allowClear
                    placeholder="搜索科室名称或 ID"
                    value={departmentSearch}
                    onChange={(event) => setDepartmentSearch(event.target.value)}
                    style={{ width: 220 }}
                  />
                  <Button onClick={() => loadDepartments()}>刷新</Button>
                  <Button
                    type="primary"
                    disabled={!departmentHospitalId}
                    onClick={() => openDepartmentModal('create-department')}
                  >
                    新增科室
                  </Button>
                </Space>
                {error ? <Alert className="state-block" type="error" showIcon title={error} /> : null}
                <Table
                  rowKey="id"
                  loading={loading}
                  dataSource={departmentHospitalId ? filteredDepartments : []}
                  locale={{ emptyText: departmentHospitalId ? '暂无科室数据' : '请先选择医院' }}
                  pagination={false}
                  columns={departmentColumns}
                />
              </>
            ),
          },
        ]}
      />

      <Modal
        open={modal.type === 'create-hospital' || modal.type === 'edit-hospital'}
        title={modal.type === 'edit-hospital' ? '编辑医院' : '新增医院'}
        onClose={closeModal}
        footer={(
          <Space>
            <Button onClick={closeModal}>取消</Button>
            <Button type="primary" loading={formLoading} onClick={() => hospitalForm.submit()}>保存</Button>
          </Space>
        )}
      >
        {formError ? <Alert className="state-block" type="error" showIcon title={formError} /> : null}
        <Form form={hospitalForm} layout="vertical" requiredMark onFinish={submitHospital}>
          {modal.type === 'create-hospital' ? (
            <Form.Item name="id" label="医院 ID" rules={[{ required: true, message: '请输入医院 ID' }]}>
              <Input placeholder="例如 H004" />
            </Form.Item>
          ) : null}
          <Form.Item name="name" label="医院名称" rules={[{ required: true, message: '请输入医院名称' }]}>
            <Input placeholder="请输入医院名称" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={modal.type === 'create-department' || modal.type === 'edit-department'}
        title={modal.type === 'edit-department' ? '编辑科室' : '新增科室'}
        onClose={closeModal}
        footer={(
          <Space>
            <Button onClick={closeModal}>取消</Button>
            <Button type="primary" loading={formLoading} onClick={() => departmentForm.submit()}>保存</Button>
          </Space>
        )}
      >
        {formError ? <Alert className="state-block" type="error" showIcon title={formError} /> : null}
        <Form form={departmentForm} layout="vertical" requiredMark onFinish={submitDepartment}>
          {modal.type === 'create-department' ? (
            <Form.Item name="id" label="科室 ID" rules={[{ required: true, message: '请输入科室 ID' }]}>
              <Input placeholder="例如 D005" />
            </Form.Item>
          ) : null}
          <Form.Item name="hospitalId" label="所属医院" rules={[{ required: true, message: '请选择医院' }]}>
            <Select
              placeholder="请选择医院"
              options={hospitalOptions}
            />
          </Form.Item>
          <Form.Item name="name" label="科室名称" rules={[{ required: true, message: '请输入科室名称' }]}>
            <Input placeholder="请输入科室名称" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal open={modal.type === 'view-hospital'} title="医院详情" onClose={closeModal}>
        {modal.payload ? (
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label="ID">{modal.payload.id}</Descriptions.Item>
            <Descriptions.Item label="名称">{modal.payload.name}</Descriptions.Item>
          </Descriptions>
        ) : null}
      </Modal>

      <Modal open={modal.type === 'view-department'} title="科室详情" onClose={closeModal}>
        {modal.payload ? (
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label="ID">{modal.payload.id}</Descriptions.Item>
            <Descriptions.Item label="所属医院">
              {hospitals.find((hospital) => hospital.id === modal.payload.hospitalId)?.name || modal.payload.hospitalId}
            </Descriptions.Item>
            <Descriptions.Item label="名称">{modal.payload.name}</Descriptions.Item>
          </Descriptions>
        ) : null}
      </Modal>
    </Card>
  )
}
