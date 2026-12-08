import MetricPatientSelectorPage from './MetricPatientSelectorPage'
import { useRouter } from '../lib/routeContext'

export default function AnalysisResultManagePage() {
  const { navigate } = useRouter()

  return (
    <MetricPatientSelectorPage
      title="分析结果管理"
      onPatientClick={(patient) => navigate(`/metric/analyses/detail?patientId=${encodeURIComponent(patient.id)}&patientName=${encodeURIComponent(patient.name)}`)}
    />
  )
}
