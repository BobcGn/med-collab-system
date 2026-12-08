import MetricPatientSelectorPage from './MetricPatientSelectorPage'
import { useRouter } from '../lib/routeContext'

export default function MedicalImageManagePage() {
  const { navigate } = useRouter()

  return (
    <MetricPatientSelectorPage
      title="医学影像管理"
      onPatientClick={(patient) => navigate(`/metric/images/chat?patientId=${encodeURIComponent(patient.id)}&patientName=${encodeURIComponent(patient.name)}`)}
    />
  )
}
