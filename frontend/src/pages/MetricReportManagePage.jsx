import MetricPatientSelectorPage from './MetricPatientSelectorPage'
import { useRouter } from '../lib/routeContext'

export default function MetricReportManagePage() {
  const { navigate } = useRouter()

  return (
    <MetricPatientSelectorPage
      title="Metric 报表管理"
      onPatientClick={(patient) => navigate(`/metric/reports/list?patientId=${encodeURIComponent(patient.id)}&patientName=${encodeURIComponent(patient.name)}`)}
    />
  )
}
