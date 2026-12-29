const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8001'

export type DeliveryStatus = 'queued' | 'processing' | 'retrying' | 'succeeded' | 'failed'

export interface DashboardStats {
  total_deliveries: number
  successful_deliveries: number
  failed_deliveries: number
  pending_deliveries: number
  success_rate: number
}

export interface HealthStatus {
  status: 'ready'
}

export interface TrendPoint {
  date: string
  total: number
  succeeded: number
  failed: number
}

export interface Endpoint {
  id: string
  name: string
  url: string
  created_at: string
}

export interface EventRecord {
  id: string
  event_type: string
  payload: Record<string, unknown>
  created_at: string
}

export interface Delivery {
  id: string
  event_id: string
  endpoint_id: string
  event_type?: string
  endpoint_name?: string
  endpoint_url?: string
  status: DeliveryStatus
  attempt_count: number
  retry_count: number
  response_status: number | null
  response_duration_ms: number | null
  last_error: string | null
  created_at: string
  updated_at: string
  next_attempt_at: string | null
}

export interface DeliveryAttempt {
  id: string
  delivery_id: string
  attempt_number: number
  response_status: number | null
  response_duration_ms: number | null
  error_message: string | null
  started_at: string | null
  created_at: string
  finished_at: string | null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  })

  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null
    throw new Error(body?.detail ?? `Relay API returned ${response.status}`)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export const api = {
  health: () => request<HealthStatus>('/health/ready'),
  stats: () => request<DashboardStats>('/api/v1/dashboard/stats'),
  trend: () => request<TrendPoint[]>('/api/v1/dashboard/trend?days=14'),
  endpoints: () => request<Endpoint[]>('/api/v1/endpoints?limit=100'),
  events: () => request<EventRecord[]>('/api/v1/events?limit=50'),
  deliveries: (params: URLSearchParams) =>
    request<Delivery[]>(`/api/v1/deliveries?${params.toString()}`),
  deliveryDetails: (id: string) =>
    request<Delivery>(`/api/v1/deliveries/${id}/details`),
  attempts: (id: string) =>
    request<DeliveryAttempt[]>(`/api/v1/deliveries/${id}/attempts`),
  createEndpoint: (input: Pick<Endpoint, 'name' | 'url'>) =>
    request<Endpoint>('/api/v1/endpoints', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  publishEvent: (input: {
    event_type: string
    payload: Record<string, unknown>
    endpoint_ids: string[]
  }) =>
    request<EventRecord>('/api/v1/events', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  replay: (id: string) =>
    request<Delivery>(`/api/v1/deliveries/${id}/replay`, { method: 'POST' }),
}
