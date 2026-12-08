import { useCallback, useEffect, useMemo, useState } from 'react'
import { Alert, Button, Card, Descriptions, Form, Input, Popconfirm, Select, Space } from 'antd'
import { authApi, patientApi } from '../lib/api'
import { authStore } from '../lib/auth'
import { useRouter } from '../lib/routeContext'
import { useAuthState } from '../hooks/useAuthState'
import { usePagedPatients } from '../hooks/usePagedPatients'
import { calculateAge, formatBloodType, formatDateTime, formatGender, formatPatientStatus } from '../lib/display'
import { deriveBirthDateFromIdCard, formatBirthDateForBackend, formatDateTimeForBackend, formatDateTimeForInput, formatIdCard, formatPhoneNumber, validatePhoneNumber } from '../lib/validation'
import { resolveDoctorLabel, resolveHospitalLabel, toDoctorOptions } from '../lib/options'
import { ADMIN_ROLE, DOCTOR_ROLE, PATIENT_WRITE_ROLES } from '../lib/constants'
import { createEmptyPatientForm } from '../lib/patientForms'
import { useCurrentMedicalContext } from '../lib/currentMedicalContext'
import { Modal } from '../components/shared'
import { PatientTable, buildPatientColumns } from '../components/PatientTable'

export default function PatientManagePage() {
  const { location } = useRouter()
  const searchParams = new URLSearchParams(location.search)
  const auth = useAuthState()
  const isAdmin = auth.user?.role === ADMIN_ROLE
  const isDoctor = auth.user?.role === DOCTOR_ROLE
  const canModifyOrCreate = PATIENT_WRITE_ROLES.includes(auth.user?.role)
  const canDelete = isAdmin
  const {
    currentHospital,
    currentDoctor,
    loadCurrentUserInfo,
  } = useCurrentMedicalContext()
  const [form] = Form.useForm()
  const [statusForm] = Form.useForm()
  const [formLoading, setFormLoading] = useState(false)
  const [formError, setFormError] = useState('')
  const [searchKeyword, setSearchKeyword] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [modal, setModal] = useState({ type: '', payload: null })
  const [doctorList, setDoctorList] = useState([])
  const [doctorListError, setDoctorListError] = useState('')

  const {
    patients,
    loading,
    error,
    pagination,
    loadPatients,
    searchPatients,
    setError,
  } = usePagedPatients({ statusFilter })

  const watchedHospitalId = Form.useWatch('hospitalId', form)
  const watchedDepartment = Form.useWatch('department', form)

  const attendingDoctorOptions = useMemo(
    () => toDoctorOptions(doctorList),
    [doctorList],
  )

  const loadDoctorOptions = useCallback(async (hospitalId, department) => {
    if (!hospitalId || !department) {
      setDoctorList([])
      setDoctorListError('')
      return []
    }

    setDoctorListError('')
    try {
      const result = await authApi.getDepartmentDoctors(hospitalId, department)
      const list = Array.isArray(result) ? result : []
      setDoctorList(list)
      return list
    } catch (fetchError) {
      setDoctorList([])
      setDoctorListError('主治医生列表加载失败，请检查医院与科室后重试。')
      console.error('加载主治医生列表失败:', fetchError)
      return []
    }
  }, [])

  useEffect(() => {
    const hospitalId = watchedHospitalId || currentHospital?.id || ''
    const department = watchedDepartment || currentDoctor?.deptCode || ''
    loadDoctorOptions(hospitalId, department)
  }, [watchedHospitalId, watchedDepartment, currentHospital?.id, currentDoctor?.deptCode, loadDoctorOptions])

  useEffect(() => {
    const action = searchParams.get('action')
    const id = searchParams.get('id')
    if (action !== 'edit' || !id) {
      return
    }

    patientApi.getPatientById(id)
      .then((patient) => openEditPatient(patient))
      .catch((fetchError) => {
        setError(fetchError.message || '加载患者信息失败。')
      })
  }, [location.search])

  const executeSearch = () => searchPatients(searchKeyword)

  const openCreatePatient = async () => {
    setFormError('')
    const baseForm = await loadCurrentUserInfo()

    const hospitalId = baseForm.hospitalId || currentHospital?.id || ''
    const department = baseForm.department || currentDoctor?.deptCode || ''
    const doctors = await loadDoctorOptions(hospitalId, department)

    const selfDoctorId = auth.user?.id || ''
    const preferredDoctorId = isDoctor
      ? selfDoctorId
      : doctors.some((doctor) => (doctor.userId || doctor.id) === baseForm.doctorId)
        ? baseForm.doctorId
        : (doctors[0]?.userId || doctors[0]?.id || '')

    form.resetFields()
    form.setFieldsValue({
      ...createEmptyPatientForm(),
      ...baseForm,
      doctorId: preferredDoctorId,
    })
    setModal({ type: 'create', payload: null })
  }

  const openEditPatient = async (patient) => {
    const baseForm = await loadCurrentUserInfo()
    form.setFieldsValue({
      ...baseForm,
      name: patient.name || '',
      gender: patient.gender || 'M',
      birthDate: patient.birthDate ? patient.birthDate.replace(/-/g, '/') : '',
      bloodType: patient.bloodType || 'Unknown',
      phone: patient.phone || '',
      idCard: patient.idCard || '',
      doctorId: patient.doctorId || baseForm.doctorId,
      hospitalId: patient.hospitalId || baseForm.hospitalId,
      patientId: patient.patientId || '',
      department: patient.department || baseForm.department,
      attendingDoctorId: patient.attendingDoctorId || patient.doctorId || baseForm.attendingDoctorId,
      attendingDoctorName: patient.attendingDoctorName || baseForm.attendingDoctorName,
      chiefComplaint: patient.chiefComplaint || '',
      heightCm: patient.heightCm ? `${patient.heightCm}` : '',
      weightKg: patient.weightKg ? `${patient.weightKg}` : '',
      allergies: patient.allergies || '',
      medicalHistory: patient.medicalHistory || '',
      familyHistory: patient.familyHistory || '',
      firstVisitDate: patient.firstVisitDate ? formatDateTimeForInput(patient.firstVisitDate) : '',
    })
    setModal({ type: 'edit', payload: patient })
  }

  const patientColumns = buildPatientColumns({
    showHospital: true,
    extraColumns: [
      {
        title: '操作',
        key: 'actions',
        width: 240,
        render: (_, patient) => (
          <Space size={4} wrap>
            <Button size="small" onClick={() => setModal({ type: 'view', payload: patient })}>
              查看
            </Button>
            {canModifyOrCreate ? (
              <Button size="small" onClick={() => openEditPatient(patient)}>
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

  const closeModal = async () => {
    setModal({ type: '', payload: null })
    setFormError('')
    form.resetFields()
    statusForm.resetFields()
  }

  const submitPatient = async (values) => {
    setFormLoading(true)
    setFormError('')

    try {
      const snapshotUser = authStore.getCurrentUser() || {}
      const hospitalId = (values.hospitalId || currentHospital?.id || snapshotUser.hospitalId || '').trim()
      const department = (values.department || currentDoctor?.deptCode || snapshotUser.deptCode || '').trim()
      // 医生建档时后端只接受本人作为主治医生
      const attendingDoctorId = (
        isDoctor
          ? (auth.user?.id || '')
          : (values.doctorId || values.attendingDoctorId || '')
      ).trim()

      if (!hospitalId) {
        throw new Error('无法确定所属医院，请重新登录后再试。')
      }
      if (!department) {
        throw new Error('无法确定所属科室，请重新登录后再试。')
      }
      if (!attendingDoctorId) {
        throw new Error('无法确定主治医生，请重新登录后再试。')
      }

      const payload = {
        hospitalId,
        patientId: values.patientId.trim(),
        name: values.name.trim(),
        gender: values.gender,
        birthDate: values.birthDate ? formatBirthDateForBackend(values.birthDate) : null,
        phone: `${values.phone || ''}`.replace(/\D/g, ''),
        idCard: values.idCard ? values.idCard.replace(/\s/g, '') : null,
        department,
        attendingDoctorId,
        chiefComplaint: values.chiefComplaint ? values.chiefComplaint.trim() || null : null,
        heightCm: values.heightCm ? Number(values.heightCm) : null,
        weightKg: values.weightKg ? Number(values.weightKg) : null,
        bloodType: values.bloodType || 'Unknown',
        status: 'Active',
        allergies: values.allergies ? values.allergies.trim() || null : null,
        medicalHistory: values.medicalHistory ? values.medicalHistory.trim() || null : null,
        familyHistory: values.familyHistory ? values.familyHistory.trim() || null : null,
        firstVisitDate: values.firstVisitDate ? formatDateTimeForBackend(values.firstVisitDate) : null,
      }

      if (modal.type === 'edit') {
        await patientApi.updatePatient(modal.payload.id, payload)
      } else {
        await patientApi.createPatient(payload)
      }

      await loadPatients(0)
      await closeModal()
    } catch (submitError) {
      setFormError(submitError.message || '保存患者失败。')
    } finally {
      setFormLoading(false)
    }
  }

  const submitStatus = async (values) => {
    setFormLoading(true)
    setFormError('')
    try {
      await patientApi.updateStatus(modal.payload.id, values.status)
      await loadPatients(pagination.page)
      await closeModal()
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

  const patientIdDisabled = modal.type === 'edit'

  return (
    <Card
      title="患者管理"
      extra={canModifyOrCreate ? (
        <Button type="primary" onClick={openCreatePatient}>新增患者</Button>
      ) : null}
    >
      <Space wrap style={{ marginBottom: 16 }}>
        <Input
          allowClear
          placeholder="搜索患者姓名或患者编号"
          value={searchKeyword}
          onChange={(event) => setSearchKeyword(event.target.value)}
          onPressEnter={executeSearch}
          style={{ width: 240 }}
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

      <Modal
        open={modal.type === 'create' || modal.type === 'edit'}
        title={modal.type === 'edit' ? '编辑患者' : '新增患者'}
        onClose={closeModal}
        wide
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
          initialValues={createEmptyPatientForm()}
          onFinish={submitPatient}
        >
          <div className="form-grid two-column">
            <Form.Item name="name" label="患者姓名" rules={[{ required: true, message: '请输入患者姓名' }]}>
              <Input placeholder="请输入患者姓名" />
            </Form.Item>
            <Form.Item name="gender" label="性别" rules={[{ required: true, message: '请选择性别' }]}>
              <Select
                options={[
                  { value: 'M', label: '男' },
                  { value: 'F', label: '女' },
                ]}
              />
            </Form.Item>
            <Form.Item name="idCard" label="身份证号">
              <Input
                disabled={patientIdDisabled}
                placeholder="输入后自动生成出生日期"
                onChange={(event) => {
                  const idCard = formatIdCard(event.target.value)
                  form.setFieldsValue({
                    idCard,
                    birthDate: deriveBirthDateFromIdCard(idCard),
                  })
                }}
              />
            </Form.Item>
            <Form.Item name="birthDate" label="出生日期">
              <Input readOnly placeholder="由身份证号自动生成" />
            </Form.Item>
            <Form.Item
              name="phone"
              label="联系电话"
              rules={[
                { required: true, message: '请输入联系电话' },
                {
                  validator(_, value) {
                    if (!value || validatePhoneNumber(value)) {
                      return Promise.resolve()
                    }
                    return Promise.reject(new Error('请输入有效的 11 位手机号'))
                  },
                },
              ]}
            >
              <Input
                placeholder="请输入 11 位手机号"
                onChange={(event) => {
                  form.setFieldValue('phone', formatPhoneNumber(event.target.value))
                }}
              />
            </Form.Item>
            <Form.Item name="bloodType" label="血型">
              <Select
                disabled={patientIdDisabled}
                options={[
                  { value: 'Unknown', label: '未知' },
                  { value: 'A', label: 'A 型' },
                  { value: 'B', label: 'B 型' },
                  { value: 'O', label: 'O 型' },
                  { value: 'AB', label: 'AB 型' },
                ]}
              />
            </Form.Item>
            <Form.Item
              name="patientId"
              label="患者编号"
              rules={[{ required: true, message: '请输入患者编号' }]}
            >
              <Input disabled={patientIdDisabled} placeholder="例如 MRN-20261207-0001" />
            </Form.Item>
            <Form.Item label="所属医院">
              <Input value={currentHospital?.name || form.getFieldValue('hospitalId') || ''} readOnly />
            </Form.Item>
            <Form.Item label="科室">
              <Input value={currentDoctor?.deptName || currentDoctor?.deptCode || form.getFieldValue('department') || ''} readOnly />
            </Form.Item>
            <Form.Item
              name="doctorId"
              label="主治医生"
              rules={[{ required: true, message: '请选择主治医生' }]}
              extra={doctorListError || (isDoctor ? '医生建档时主治医生固定为本人' : undefined)}
              validateStatus={doctorListError ? 'warning' : undefined}
            >
              <Select
                disabled={isDoctor}
                placeholder={attendingDoctorOptions.length ? '请选择主治医生' : '当前科室暂无可选医生'}
                options={attendingDoctorOptions}
                showSearch
                optionFilterProp="label"
                notFoundContent="当前科室暂无可选医生"
              />
            </Form.Item>
          </div>

          <Form.Item name="chiefComplaint" label="主诉">
            <Input.TextArea rows={2} placeholder="请填写主诉" />
          </Form.Item>

          <div className="form-grid two-column">
            <Form.Item name="firstVisitDate" label="首次就诊时间">
              <Input type="datetime-local" />
            </Form.Item>
            <Form.Item name="heightCm" label="身高 (cm)">
              <Input type="number" />
            </Form.Item>
            <Form.Item name="weightKg" label="体重 (kg)">
              <Input type="number" />
            </Form.Item>
          </div>

          <Form.Item name="allergies" label="过敏史">
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item name="medicalHistory" label="既往病史">
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item name="familyHistory" label="家族病史">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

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
            <Descriptions.Item label="所属医院">{resolveHospitalLabel(modal.payload)}</Descriptions.Item>
            <Descriptions.Item label="状态">{formatPatientStatus(modal.payload.status)}</Descriptions.Item>
            <Descriptions.Item label="入院时间">{formatDateTime(modal.payload.admissionDate)}</Descriptions.Item>
            <Descriptions.Item label="更新时间">{formatDateTime(modal.payload.updatedAt)}</Descriptions.Item>
          </Descriptions>
        ) : null}
      </Modal>

      <Modal
        open={modal.type === 'status'}
        title="更改患者状态"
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
    </Card>
  )
}
