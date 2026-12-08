import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Card, Form, Input, Select, Space } from 'antd'
import { authApi, patientApi } from '../lib/api'
import { useRouter } from '../lib/routeContext'
import { useAuthState } from '../hooks/useAuthState'
import { activeOptions } from '../lib/display'
import { toDepartmentOptions, toDoctorOptions, toHospitalOptions } from '../lib/options'

export default function RegistrationPage() {
  const { navigate } = useRouter()
  const auth = useAuthState()
  const user = auth.user
  const [form] = Form.useForm()
  const [hospitals, setHospitals] = useState([])
  const [departments, setDepartments] = useState([])
  const [doctors, setDoctors] = useState([])
  const [submitting, setSubmitting] = useState(false)
  const [success, setSuccess] = useState(null)
  const [error, setError] = useState('')

  const hospitalId = Form.useWatch('hospitalId', form)
  const department = Form.useWatch('department', form)

  const hospitalOptions = useMemo(() => toHospitalOptions(hospitals), [hospitals])
  const departmentOptions = useMemo(() => toDepartmentOptions(departments), [departments])
  const doctorOptions = useMemo(() => toDoctorOptions(doctors), [doctors])

  useEffect(() => {
    authApi.getAllHospitals()
      .then((result) => setHospitals(activeOptions(result)))
      .catch(() => setError('加载医院列表失败'))
  }, [])

  useEffect(() => {
    if (!hospitalId) {
      setDepartments([])
      setDoctors([])
      return
    }

    let active = true
    authApi.getHospitalDepartments(hospitalId)
      .then((result) => {
        if (active) {
          setDepartments(activeOptions(result))
        }
      })
      .catch(() => {
        if (active) {
          setError('加载科室列表失败')
        }
      })

    return () => {
      active = false
    }
  }, [hospitalId])

  useEffect(() => {
    if (!hospitalId || !department) {
      setDoctors([])
      return
    }

    let active = true
    authApi.getDepartmentDoctors(hospitalId, department)
      .then((result) => {
        if (active) {
          setDoctors(Array.isArray(result) ? result : [])
        }
      })
      .catch(() => {
        if (active) {
          setError('加载医生列表失败')
        }
      })

    return () => {
      active = false
    }
  }, [hospitalId, department])

  const handleSubmit = async (values) => {
    setError('')
    setSubmitting(true)
    try {
      const now = new Date()
      const dateStr = `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}${String(now.getDate()).padStart(2, '0')}`
      const randomStr = String(Math.floor(Math.random() * 10000)).padStart(4, '0')
      const patientId = `MRN-${dateStr}-${randomStr}`

      const payload = {
        hospitalId: values.hospitalId,
        patientId,
        name: values.name.trim(),
        gender: values.gender,
        birthDate: values.birthDate || null,
        phone: values.phone ? values.phone.replace(/\D/g, '') || null : null,
        idCard: values.idCard ? values.idCard.replace(/\s/g, '') || null : null,
        department: values.department,
        attendingDoctorId: values.doctorId,
      }

      await patientApi.createPatient(payload)

      const doctor = doctors.find((d) => d.id === values.doctorId || d.userId === values.doctorId)
      const doctorUserId = doctor?.userId || values.doctorId

      authApi.sendNotification({
        userId: doctorUserId,
        title: '新患者登记',
        content: `前台 ${user?.fullName || ''} 为您登记了新患者：${values.name}（病历号：${patientId}）`,
        type: 'patient_registration',
      }).catch((notifyErr) => {
        console.warn('通知医生失败（不影响登记）:', notifyErr)
      })

      setSuccess({
        patientId,
        name: values.name.trim(),
        doctorName: doctor?.fullName || doctor?.name || '已选医生',
      })
      form.resetFields()
      form.setFieldsValue({ hospitalId: user?.hospitalId || '', department: user?.deptCode || '' })
    } catch (err) {
      setError(err.message || '登记失败，请重试')
    } finally {
      setSubmitting(false)
    }
  }

  if (success) {
    return (
      <Card title="登记成功">
        <Alert
          type="success"
          showIcon
          title={(
            <>
              患者 <strong>{success.name}</strong>（病历号：{success.patientId}）已成功登记，
              已通知医生 <strong>{success.doctorName}</strong>。
            </>
          )}
        />
        <Space style={{ marginTop: 16 }}>
          <Button type="primary" onClick={() => setSuccess(null)}>继续登记</Button>
          <Button onClick={() => navigate('/patients/list')}>查看患者列表</Button>
        </Space>
      </Card>
    )
  }

  return (
    <Card title="患者登记" extra={<span className="text-secondary">为就诊患者创建档案，登记后将通知对应医生</span>}>
      {error ? <Alert className="state-block" type="error" showIcon title={error} /> : null}

      <Form
        key={`${user?.hospitalId || ''}-${user?.deptCode || ''}`}
        form={form}
        layout="vertical"
        requiredMark
        initialValues={{
          name: '',
          gender: 'M',
          birthDate: '',
          phone: '',
          idCard: '',
          hospitalId: user?.hospitalId || '',
          department: user?.deptCode || '',
          doctorId: '',
        }}
        onFinish={handleSubmit}
        onValuesChange={(changed) => {
          if ('hospitalId' in changed) {
            form.setFieldsValue({ department: '', doctorId: '' })
          }
          if ('department' in changed) {
            form.setFieldValue('doctorId', '')
          }
        }}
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

          <Form.Item name="birthDate" label="出生日期">
            <Input type="date" />
          </Form.Item>

          <Form.Item name="phone" label="联系电话">
            <Input placeholder="请输入 11 位手机号" />
          </Form.Item>

          <Form.Item name="idCard" label="身份证号">
            <Input placeholder="请输入身份证号（选填）" />
          </Form.Item>

          <Form.Item name="hospitalId" label="所属医院" rules={[{ required: true, message: '请选择医院' }]}>
            <Select
              placeholder="请选择医院"
              options={hospitalOptions}
            />
          </Form.Item>

          <Form.Item name="department" label="所属科室" rules={[{ required: true, message: '请选择科室' }]}>
            <Select
              placeholder={hospitalId ? '请选择科室' : '请先选择医院'}
              disabled={!hospitalId}
              options={departmentOptions}
            />
          </Form.Item>

          <Form.Item name="doctorId" label="主治医生" rules={[{ required: true, message: '请选择主治医生' }]}>
            <Select
              placeholder={department ? '请选择医生' : '请先选择科室'}
              disabled={!department}
              options={doctorOptions}
            />
          </Form.Item>
        </div>

        <Button type="primary" htmlType="submit" loading={submitting}>
          确认登记
        </Button>
      </Form>
    </Card>
  )
}
