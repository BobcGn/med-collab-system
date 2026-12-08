import { useState } from 'react'
import { Alert, Button, Card, Descriptions, Form, Input, Popconfirm, Select, Space } from 'antd'
import { patientApi } from '../lib/api'
import { useRouter } from '../lib/routeContext'
import { useAuthState } from '../hooks/useAuthState'
import { usePagedPatients } from '../hooks/usePagedPatients'
import { calculateAge, formatBloodType, formatDateTime, formatGender, formatPatientStatus } from '../lib/display'
import { resolveDoctorLabel } from '../lib/options'
import { ADMIN_ROLE, PATIENT_WRITE_ROLES } from '../lib/constants'
import { Modal } from '../components/shared'
import { PatientTable, buildPatientColumns } from '../components/PatientTable'

export default function PatientListPage() {
  const { navigate } = useRouter()
  const auth = useAuthState()
  const canModifyOrCreate = PATIENT_WRITE_ROLES.includes(auth.user?.role)
  const canDelete = auth.user?.role === ADMIN_ROLE
  const [formLoading, setFormLoading] = useState(false)
  const [formError, setFormError] = useState('')
  const [searchKeyword, setSearchKeyword] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [modal, setModal] = useState({ type: '', payload: null })
  const [statusForm] = Form.useForm()

  const {
    patients,
    loading,
    error,
    pagination,
    loadPatients,
    searchPatients,
    setError,
  } = usePagedPatients({ statusFilter })

  const executeSearch = () => searchPatients(searchKeyword)

  const patientColumns = buildPatientColumns({
    showHospital: false,
    extraColumns: [
      {
        title: '操作',
        key: 'actions',
        width: 230,
        render: (_, patient) => (
          <Space size={4} wrap>
            <Button size="small" onClick={() => setModal({ type: 'view', payload: patient })}>
              查看
            </Button>
            {canModifyOrCreate ? (
              <Button size="small" onClick={() => navigate(`/patients?action=edit&id=${encodeURIComponent(patient.id)}`)}>
                编辑
              </Button>
            ) : null}
            {canModifyOrCreate ? (
              <Button size="small" onClick={() => {
                statusForm.setFieldsValue({ status: patient.status || 'Active' })
                setModal({ type: 'status', payload: patient })
              }}>
                状态
              </Button>
            ) : null}
            {canDelete ? (
              <Popconfirm
                title={`确定删除患者「${patient.name}」吗？`}
                okText="删除"
                cancelText="取消"
                okButtonProps={{ danger: true }}
                onConfirm={() => deletePatient(patient)}
              >
                <Button size="small" danger>删除</Button>
              </Popconfirm>
            ) : null}
          </Space>
        ),
      },
    ],
  })

  const closeModal = () => {
    setModal({ type: '', payload: null })
    setFormError('')
    statusForm.resetFields()
  }

  const submitStatus = async (values) => {
    setFormLoading(true)
    setFormError('')
    try {
      await patientApi.updateStatus(modal.payload.id, values.status)
      await loadPatients(pagination.page)
      closeModal()
    } catch (submitError) {
      setFormError(submitError.message || '更新状态失败。')
    } finally {
      setFormLoading(false)
    }
  }

  const deletePatient = async (patient) => {
    setFormLoading(true)
    try {
      await patientApi.deletePatient(patient.id)
      await loadPatients(0)
    } catch (submitError) {
      setError(submitError.message || '删除患者失败。')
    } finally {
      setFormLoading(false)
    }
  }

  return (
    <>
      <Card
        title="患者列表"
        extra={<Button type="primary" onClick={() => navigate('/patients')}>管理患者</Button>}
      >
        <Space wrap style={{ marginBottom: 16 }}>
          <Input
            allowClear
            placeholder="搜索患者..."
            value={searchKeyword}
            onChange={(event) => setSearchKeyword(event.target.value)}
            onPressEnter={executeSearch}
            style={{ width: 220 }}
          />
          <Select
            value={statusFilter}
            onChange={setStatusFilter}
            style={{ width: 140 }}
            options={[
              { value: '', label: '全部状态' },
              { value: 'Active', label: '激活' },
              { value: 'Discharged', label: '出院' },
              { value: 'Deceased', label: '死亡' },
            ]}
          />
          <Button onClick={executeSearch}>搜索</Button>
          <Button onClick={() => loadPatients(0)}>刷新</Button>
        </Space>

        {error ? <Alert className="state-block" type="error" showIcon title={error} /> : null}

        <PatientTable
          patients={patients}
          columns={patientColumns}
          loading={loading}
          pagination={pagination}
          onPageChange={loadPatients}
        />
      </Card>

      <Modal open={modal.type === 'view'} title="患者详情" onClose={closeModal}>
        {modal.payload ? (
          <Descriptions column={{ xs: 1, sm: 2 }} size="small" bordered>
            <Descriptions.Item label="病历号">{modal.payload.patientId || modal.payload.id}</Descriptions.Item>
            <Descriptions.Item label="患者姓名">{modal.payload.name || '-'}</Descriptions.Item>
            <Descriptions.Item label="性别">{formatGender(modal.payload.gender)}</Descriptions.Item>
            <Descriptions.Item label="年龄">{modal.payload.age || calculateAge(modal.payload.birthDate)}</Descriptions.Item>
            <Descriptions.Item label="血型">{formatBloodType(modal.payload.bloodType)}</Descriptions.Item>
            <Descriptions.Item label="联系电话">{modal.payload.phone || '-'}</Descriptions.Item>
            <Descriptions.Item label="主治医生">
              {resolveDoctorLabel(modal.payload)}
            </Descriptions.Item>
            <Descriptions.Item label="状态">{formatPatientStatus(modal.payload.status)}</Descriptions.Item>
            <Descriptions.Item label="创建时间">{formatDateTime(modal.payload.createdAt)}</Descriptions.Item>
          </Descriptions>
        ) : null}
      </Modal>

      <Modal
        open={modal.type === 'status'}
        title="更改状态"
        onClose={closeModal}
        footer={(
          <Space>
            <Button onClick={closeModal}>取消</Button>
            <Button type="primary" loading={formLoading} onClick={() => statusForm.submit()}>确认更改</Button>
          </Space>
        )}
      >
        {formError ? <Alert className="state-block" type="error" showIcon title={formError} /> : null}
        <Form form={statusForm} layout="vertical" requiredMark onFinish={submitStatus}>
          <Form.Item name="status" label="新状态" rules={[{ required: true, message: '请选择状态' }]}>
            <Select
              options={[
                { value: 'Active', label: '激活' },
                { value: 'Discharged', label: '出院' },
                { value: 'Deceased', label: '死亡' },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}
