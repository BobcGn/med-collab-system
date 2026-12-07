import { Button, Table, Tag } from 'antd'
import {
  calculateAge,
  formatBloodType,
  formatDateTime,
  formatGender,
  formatPatientStatus,
} from '../lib/display'

const STATUS_COLOR = {
  Active: 'green',
  Discharged: 'default',
  Deceased: 'red',
}

export function buildPatientColumns({ onView, viewText = '查看', showHospital = false, extraColumns = [] }) {
  const columns = [
    {
      title: '患者姓名',
      dataIndex: 'name',
      key: 'name',
      render: (name) => name || '-',
    },
    {
      title: '性别',
      dataIndex: 'gender',
      key: 'gender',
      width: 72,
      render: (gender) => formatGender(gender),
    },
    {
      title: '年龄',
      dataIndex: 'age',
      key: 'age',
      width: 72,
      render: (age, record) => age || calculateAge(record.birthDate),
    },
    {
      title: '血型',
      dataIndex: 'bloodType',
      key: 'bloodType',
      width: 84,
      render: (value) => formatBloodType(value),
    },
    {
      title: '主治医生',
      key: 'doctor',
      render: (_, record) => record.attendingDoctorName || record.attendingDoctorId || record.doctorId || '-',
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 96,
      render: (status) => (
        <Tag color={STATUS_COLOR[status] || 'default'}>{formatPatientStatus(status)}</Tag>
      ),
    },
    {
      title: '最近就诊',
      dataIndex: 'lastVisitDate',
      key: 'lastVisitDate',
      render: (value) => formatDateTime(value),
    },
  ]

  if (showHospital) {
    columns.splice(5, 0, {
      title: '所属医院',
      key: 'hospital',
      render: (_, record) => record.hospitalName || record.hospitalId || '-',
    })
  }

  columns.push(...extraColumns)

  if (onView) {
    columns.push({
      title: '操作',
      key: 'actions',
      width: 96,
      render: (_, record) => (
        <Button type="link" size="small" onClick={() => onView(record)}>
          {viewText}
        </Button>
      ),
    })
  }

  return columns
}

export function PatientTable({ patients, columns, loading, pagination, onPageChange, rowKey = 'id' }) {
  return (
    <Table
      rowKey={(record) => record[rowKey] || record.id || record.patientId}
      loading={loading}
      columns={columns}
      dataSource={patients}
      locale={{ emptyText: '暂无患者数据' }}
      pagination={{
        current: (pagination?.page ?? 0) + 1,
        pageSize: pagination?.size ?? 10,
        total: pagination?.total ?? patients.length,
        showSizeChanger: false,
        showTotal: (total) => `共 ${total} 条`,
        onChange: (page) => onPageChange?.(page - 1),
      }}
    />
  )
}
