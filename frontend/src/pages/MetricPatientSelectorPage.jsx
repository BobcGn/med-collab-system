import { useState } from 'react'
import { Alert, Button, Card, Input, Select, Space } from 'antd'
import { usePagedPatients } from '../hooks/usePagedPatients'
import { PatientTable, buildPatientColumns } from '../components/PatientTable'

export default function MetricPatientSelectorPage({ title, onPatientClick }) {
  const [searchKeyword, setSearchKeyword] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const {
    patients,
    loading,
    error,
    pagination,
    loadPatients,
    searchPatients,
  } = usePagedPatients({ statusFilter })

  const columns = buildPatientColumns({
    onView: onPatientClick,
    viewText: '选择',
  })

  return (
    <Card
      title={title}
      extra={(
        <Space wrap>
          <Input
            allowClear
            placeholder="搜索患者..."
            value={searchKeyword}
            onChange={(event) => setSearchKeyword(event.target.value)}
            onPressEnter={() => searchPatients(searchKeyword)}
            style={{ width: 200 }}
          />
          <Select
            value={statusFilter}
            onChange={setStatusFilter}
            style={{ width: 128 }}
            options={[
              { value: '', label: '全部状态' },
              { value: 'Active', label: '激活' },
              { value: 'Discharged', label: '出院' },
              { value: 'Deceased', label: '死亡' },
            ]}
          />
          <Button onClick={() => searchPatients(searchKeyword)}>搜索</Button>
          <Button onClick={() => loadPatients(0)}>刷新</Button>
        </Space>
      )}
    >
      {error ? <Alert className="state-block" type="error" showIcon title={error} /> : null}
      <PatientTable
        patients={patients}
        columns={columns}
        loading={loading}
        pagination={pagination}
        onPageChange={loadPatients}
      />
    </Card>
  )
}
