import { lazy, Suspense, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Check, ChevronDown,
  CircleAlert, CircleHelp, Clock3, ExternalLink, Filter, Globe2, LayoutDashboard,
  LoaderCircle, Menu, MoreHorizontal, Plus, Radio, RefreshCw, RotateCcw, Search,
  Send, Server, ShieldCheck, X, XCircle, Zap,
} from 'lucide-react'
import { api, type Delivery, type DeliveryAttempt, type DeliveryStatus, type Endpoint } from './lib/api'
import './App.css'

const DeliveryTrendChart = lazy(() => import('./components/DeliveryTrendChart'))
type Section = 'Overview' | 'Endpoints' | 'Events' | 'Deliveries'
const navItems: { label: Section; icon: typeof LayoutDashboard }[] = [
  { label: 'Overview', icon: LayoutDashboard },
  { label: 'Endpoints', icon: Globe2 },
  { label: 'Events', icon: Zap },
  { label: 'Deliveries', icon: Activity },
]

const formatTime = (value: string) => new Intl.DateTimeFormat('en', {
  month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
}).format(new Date(value))
const shortId = (value: string) => value.slice(0, 8)

function StatusBadge({ status }: { status: DeliveryStatus }) {
  const icon = status === 'succeeded' ? <Check size={12} />
    : status === 'failed' ? <X size={12} />
      : status === 'retrying' ? <RotateCcw size={12} />
        : status === 'processing' ? <LoaderCircle size={12} className="spin" />
          : <Clock3 size={12} />
  return <span className={`status-badge status-${status}`}>{icon}{status}</span>
}

function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-state"><div className="empty-icon"><Activity size={19} /></div><strong>{title}</strong><p>{detail}</p></div>
}

function ErrorState({ error, retry }: { error: Error; retry: () => void }) {
  return <div className="error-state" role="alert"><CircleAlert size={18} /><span>{error.message}</span><button className="text-button" onClick={retry}>Try again</button></div>
}

function DeliveryTable({ deliveries, onSelect }: { deliveries: Delivery[]; onSelect: (id: string) => void }) {
  if (!deliveries.length) return <EmptyState title="No deliveries yet" detail="Publish an event to see delivery activity here." />
  return <div className="table-scroll"><table className="delivery-table">
    <thead><tr><th>Event</th><th>Endpoint</th><th>Status</th><th>Attempts</th><th>Response</th><th>Created</th><th /></tr></thead>
    <tbody>{deliveries.map((delivery) => <tr key={delivery.id} onClick={() => onSelect(delivery.id)} tabIndex={0}
      onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') onSelect(delivery.id) }}>
      <td><div className="event-cell"><span className={`event-mark ${delivery.status === 'failed' ? 'mark-red' : ''}`}><Zap size={14} /></span><span><strong>{delivery.event_type ?? `event.${shortId(delivery.event_id)}`}</strong><small className="mono">evt_{shortId(delivery.event_id)}</small></span></div></td>
      <td><span className="endpoint-name"><Globe2 size={13} />{delivery.endpoint_name ?? shortId(delivery.endpoint_id)}</span></td>
      <td><StatusBadge status={delivery.status} /></td>
      <td><span className="attempt-count">{delivery.attempt_count}<span>{delivery.attempt_count === 1 ? ' attempt' : ' attempts'}</span></span></td>
      <td>{delivery.response_status ? <span className={delivery.response_status < 300 ? 'response-good' : 'response-bad'}>{delivery.response_status} <small>{delivery.response_duration_ms ?? '—'}ms</small></span> : <span className="muted">—</span>}</td>
      <td className="time-cell">{formatTime(delivery.created_at)}</td><td><button className="row-open" aria-label="View delivery details"><ArrowRight size={15} /></button></td>
    </tr>)}</tbody>
  </table></div>
}

function MetricCard({ title, value, icon, detail, color, loading }: {
  title: string; value?: number; icon: ReactNode; detail: string; color: string; loading: boolean
}) {
  return <div className="metric-card"><div className="metric-top"><span>{title}</span><span className={`metric-icon metric-${color}`}>{icon}</span></div>
    {loading ? <div className="metric-skeleton" /> : <strong className="metric-value">{(value ?? 0).toLocaleString()}</strong>}
    <div className="metric-detail">{color === 'green' ? <ArrowUpRight size={14} /> : color === 'red' ? <ArrowDownRight size={14} /> : <span className="detail-dot" />}{detail}</div>
  </div>
}

function PageTitle({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode }) {
  return <section className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action && <div className="heading-actions">{action}</div>}</section>
}

function EndpointRow({ endpoint }: { endpoint: Endpoint }) {
  return <div className="endpoint-row"><div className="endpoint-avatar"><Globe2 size={17} /></div><div className="endpoint-row-main"><div><strong>{endpoint.name}</strong><span className="endpoint-active"><i /> Active</span></div><code>{endpoint.url}</code><small>Created {formatTime(endpoint.created_at)}</small></div><span className="method-chip">POST</span><button className="more-button" aria-label={`More options for ${endpoint.name}`}><MoreHorizontal size={18} /></button></div>
}

function InlineError({ message }: { message: string }) {
  return <div className="inline-error"><CircleAlert size={15} />{message}</div>
}

function TableSkeleton() {
  return <div className="skeleton-rows" aria-label="Loading deliveries"><i /><i /><i /><i /></div>
}

function PanelSkeleton() {
  return <div className="skeleton-panel" aria-label="Loading content"><i /><i /><i /></div>
}

function DetailItem({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return <div className="detail-item"><span>{label}</span><strong className={mono ? 'mono' : ''}>{value}</strong></div>
}

function DeliveryDrawer({ delivery, attempts, isLoading, error, replayPending, replayError, onReplay, onClose }: {
  delivery?: Delivery; attempts: DeliveryAttempt[]; isLoading: boolean; error: Error | null
  replayPending: boolean; replayError: Error | null; onReplay: () => void; onClose: () => void
}) {
  return <div className="drawer-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <aside className="detail-drawer" role="dialog" aria-modal="true" aria-label="Delivery details">
      <div className="drawer-header"><div><span className="eyebrow">DELIVERY DETAIL</span><h2>Delivery details</h2></div><button className="icon-button" onClick={onClose} aria-label="Close details"><X size={18} /></button></div>
      {isLoading ? <PanelSkeleton /> : error ? <ErrorState error={error} retry={() => window.location.reload()} /> : delivery && <>
        <div className="drawer-event-head"><div className="drawer-event-icon"><Zap size={18} /></div><div><strong>{delivery.event_type ?? `event.${shortId(delivery.event_id)}`}</strong><code>dlv_{shortId(delivery.id)}</code></div><StatusBadge status={delivery.status} /></div>
        <div className="detail-section"><h3>Delivery summary</h3><div className="detail-grid">
          <DetailItem label="Endpoint" value={delivery.endpoint_name ?? shortId(delivery.endpoint_id)} />
          <DetailItem label="HTTP response" value={delivery.response_status ? String(delivery.response_status) : 'No response'} />
          <DetailItem label="Total attempts" value={String(delivery.attempt_count)} />
          <DetailItem label="Response time" value={delivery.response_duration_ms !== null ? `${delivery.response_duration_ms} ms` : '—'} />
          <DetailItem label="Created" value={formatTime(delivery.created_at)} />
          <DetailItem label="Delivery ID" value={shortId(delivery.id)} mono />
        </div>{delivery.last_error && <div className="last-error"><CircleAlert size={15} /><span><strong>{delivery.last_error}</strong><small>Sanitized error code</small></span></div>}</div>
        <div className="detail-section attempt-section"><div className="attempt-heading"><h3>Attempt history</h3><span>{attempts.length} {attempts.length === 1 ? 'attempt' : 'attempts'}</span></div>
          {!attempts.length ? <p className="field-hint">No delivery attempts recorded yet.</p> : <div className="attempt-timeline">
            {attempts.map((attempt) => <div className="attempt-row" key={attempt.id}><div className={`attempt-marker ${attempt.error_message ? 'attempt-marker-failed' : ''}`}>{attempt.error_message ? <X size={12} /> : <Check size={12} />}</div><div className="attempt-body"><div><strong>Attempt {attempt.attempt_number}</strong><span className={attempt.error_message ? 'attempt-fail-label' : 'attempt-success-label'}>{attempt.error_message ?? 'Delivered'}</span></div><small>{attempt.finished_at ? formatTime(attempt.finished_at) : formatTime(attempt.created_at)}{attempt.response_duration_ms !== null ? ` · ${attempt.response_duration_ms}ms` : ''}</small></div><span className="attempt-code">{attempt.response_status ?? '—'}</span></div>)}
          </div>}
        </div>
        {replayError && <InlineError message={replayError.message} />}
        {delivery.status === 'failed' ? <button className="button button-dark replay-button" onClick={onReplay} disabled={replayPending}><RotateCcw size={15} />{replayPending ? 'Queueing replay…' : 'Replay delivery'}</button> : <div className="replay-note"><ShieldCheck size={15} />Manual replay is available for failed deliveries.</div>}
      </>}
    </aside>
  </div>
}

function App() {
  const queryClient = useQueryClient()
  const [section, setSection] = useState<Section>('Overview')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [selectedDelivery, setSelectedDelivery] = useState<string | null>(null)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [notice, setNotice] = useState('')
  const [eventType, setEventType] = useState('order.created')
  const [payload, setPayload] = useState('{\n  "order_id": "ord_01HZX8"\n}')
  const [selectedEndpoints, setSelectedEndpoints] = useState<string[]>([])

  const statsQuery = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 10000 })
  const healthQuery = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 10000 })
  const trendQuery = useQuery({ queryKey: ['trend'], queryFn: api.trend, refetchInterval: 30000 })
  const endpointQuery = useQuery({ queryKey: ['endpoints'], queryFn: api.endpoints, refetchInterval: 30000 })
  const eventQuery = useQuery({ queryKey: ['events'], queryFn: api.events, enabled: section === 'Events', refetchInterval: 15000 })
  const deliveryParams = useMemo(() => {
    const params = new URLSearchParams({ limit: section === 'Overview' ? '8' : '100' })
    if (search.trim()) params.set('search', search.trim())
    if (statusFilter) params.set('status', statusFilter)
    return params
  }, [search, section, statusFilter])
  const deliveryQuery = useQuery({
    queryKey: ['deliveries', deliveryParams.toString()], queryFn: () => api.deliveries(deliveryParams), refetchInterval: 10000,
  })
  const detailQuery = useQuery({ queryKey: ['delivery', selectedDelivery], queryFn: () => api.deliveryDetails(selectedDelivery!), enabled: selectedDelivery !== null, refetchInterval: 5000 })
  const attemptQuery = useQuery({ queryKey: ['attempts', selectedDelivery], queryFn: () => api.attempts(selectedDelivery!), enabled: selectedDelivery !== null, refetchInterval: 5000 })

  const refreshAll = () => void queryClient.invalidateQueries()
  const createEndpoint = useMutation({
    mutationFn: api.createEndpoint,
    onSuccess: () => {
      setNotice('Endpoint created')
      void queryClient.invalidateQueries({ queryKey: ['endpoints'] })
      window.setTimeout(() => setNotice(''), 3000)
    },
  })
  const publishEvent = useMutation({
    mutationFn: api.publishEvent,
    onSuccess: () => {
      setNotice('Event accepted — delivery queued')
      setPayload('{\n  "order_id": "ord_01HZX8"\n}')
      void queryClient.invalidateQueries()
      window.setTimeout(() => setNotice(''), 3500)
    },
  })
  const replay = useMutation({
    mutationFn: api.replay,
    onSuccess: () => {
      void queryClient.invalidateQueries()
      setNotice('Replay queued')
      window.setTimeout(() => setNotice(''), 3000)
    },
  })

  const navigate = (next: Section) => {
    setSection(next)
    setMobileNavOpen(false)
    setSearch('')
    setStatusFilter('')
  }
  const submitEvent = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    try {
      publishEvent.mutate({ event_type: eventType.trim(), payload: JSON.parse(payload) as Record<string, unknown>, endpoint_ids: selectedEndpoints })
    } catch {
      setNotice('Payload must be valid JSON')
      window.setTimeout(() => setNotice(''), 3000)
    }
  }
  const toggleEndpoint = (id: string) => setSelectedEndpoints((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id])
  const deliveryError = deliveryQuery.error as Error | null
  const endpointError = endpointQuery.error as Error | null
  const eventError = eventQuery.error as Error | null
  const deliveryRows = deliveryQuery.data ?? []

  return <div className="app-shell">
    {mobileNavOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileNavOpen(false)} />}
    <aside className={`sidebar ${mobileNavOpen ? 'sidebar-open' : ''}`}>
      <div className="brand-lockup"><div className="brand-icon"><Radio size={20} strokeWidth={2.3} /></div><div><strong>relay<span>.</span></strong><small>WEBHOOK INFRASTRUCTURE</small></div><button className="mobile-close" onClick={() => setMobileNavOpen(false)} aria-label="Close menu"><X size={18} /></button></div>
      <div className="workspace-picker"><div className="workspace-avatar">S</div><span><strong>Sandbox project</strong><small>Personal workspace</small></span><ChevronDown size={15} /></div>
      <div className="sidebar-label">WORKSPACE</div>
      <nav className="primary-nav" aria-label="Main navigation">{navItems.map(({ label, icon: Icon }) => <button key={label} className={`nav-item ${section === label ? 'nav-active' : ''}`} onClick={() => navigate(label)}>
        <Icon size={17} strokeWidth={1.8} /><span>{label}</span>{label === 'Deliveries' && statsQuery.data?.pending_deliveries ? <span className="nav-count">{statsQuery.data.pending_deliveries}</span> : null}
      </button>)}</nav>
      <div className="sidebar-label systems-label">SYSTEM</div>
      <div className="system-card"><div className="system-card-top"><span className={healthQuery.data ? 'online-dot' : 'offline-dot'} />{healthQuery.isLoading ? 'Checking services' : healthQuery.data ? 'All systems operational' : 'Service unavailable'}</div><div className="system-meta"><span>API</span><strong className={healthQuery.data ? '' : 'system-offline'}>{healthQuery.data ? 'Operational' : 'Unavailable'}</strong></div><div className="system-meta"><span>Postgres · Redis</span><strong className={healthQuery.data ? '' : 'system-offline'}>{healthQuery.data ? 'Connected' : 'Unavailable'}</strong></div></div>
      <div className="sidebar-bottom"><button className="help-link"><CircleHelp size={16} /> Documentation <ExternalLink size={12} /></button><div className="profile-row"><div className="profile-avatar">L</div><div><strong>Lohitha</strong><small>Developer plan</small></div><MoreHorizontal size={19} /></div></div>
    </aside>

    <main className="main-shell">
      <header className="topbar"><button className="mobile-menu" onClick={() => setMobileNavOpen(true)} aria-label="Open menu"><Menu size={19} /></button><div className="breadcrumbs"><span>Sandbox project</span><span className="crumb-slash">/</span><strong>{section}</strong></div>
        <div className="topbar-right"><span className="live-indicator"><i /> Demo environment</span><span className="topbar-divider" /><button className="icon-button" aria-label="Refresh data" onClick={refreshAll}><RefreshCw size={16} /></button><button className="avatar-button" aria-label="Account">L</button></div>
      </header>
      <div className="page-content">
        {statsQuery.isError && <ErrorState error={statsQuery.error as Error} retry={() => void statsQuery.refetch()} />}
        {section === 'Overview' && <>
          <section className="page-heading overview-heading"><div><div className="eyebrow"><span className="eyebrow-dot" /> DELIVERY OVERVIEW</div><h1>Good afternoon, Lohitha <span className="wave">✳</span></h1><p>Here’s what’s happening across your webhook infrastructure.</p></div>
            <div className="heading-actions"><span className="updated-note"><span className="online-dot" /> Live · refreshes every 10s</span><button className="button button-dark" onClick={() => navigate('Events')}><Plus size={16} /> Publish event</button></div>
          </section>
          <section className="metrics-grid" aria-label="Delivery statistics">
            <MetricCard title="Total deliveries" value={statsQuery.data?.total_deliveries} icon={<Activity size={17} />} detail="All time" color="teal" loading={statsQuery.isLoading} />
            <MetricCard title="Successful" value={statsQuery.data?.successful_deliveries} icon={<Check size={17} />} detail={`${statsQuery.data?.success_rate ?? 0}% success rate`} color="green" loading={statsQuery.isLoading} />
            <MetricCard title="Failed" value={statsQuery.data?.failed_deliveries} icon={<XCircle size={17} />} detail="Need your attention" color="red" loading={statsQuery.isLoading} />
            <MetricCard title="Pending" value={statsQuery.data?.pending_deliveries} icon={<Clock3 size={17} />} detail="Queued or retrying" color="amber" loading={statsQuery.isLoading} />
          </section>
          <div className="dashboard-grid">
            <section className="panel trend-panel"><div className="panel-heading"><div><h2>Delivery volume</h2><p>Webhook activity over the last 14 days</p></div><span className="chart-legend"><i /> Deliveries</span></div>
              {trendQuery.isError ? <ErrorState error={trendQuery.error as Error} retry={() => void trendQuery.refetch()} /> : <div className="chart-wrap">
                {trendQuery.isLoading ? <div className="chart-loading"><span /></div> : <Suspense fallback={<div className="chart-loading"><span /></div>}><DeliveryTrendChart data={trendQuery.data ?? []} /></Suspense>}
              </div>}
            </section>
            <section className="panel health-panel"><div className="panel-heading"><div><h2>Delivery health</h2><p>Current system performance</p></div><button className="more-button" aria-label="More health details"><MoreHorizontal size={19} /></button></div>
              <div className="health-score"><div className="score-orbit"><div><strong>{statsQuery.data?.success_rate ?? 0}<small>%</small></strong><span>success rate</span></div></div></div>
              <div className="health-rows"><div><span><i className="health-key health-success" />Successful</span><strong>{statsQuery.data?.successful_deliveries ?? 0}<small> deliveries</small></strong></div><div><span><i className="health-key health-failure" />Failed</span><strong>{statsQuery.data?.failed_deliveries ?? 0}<small> deliveries</small></strong></div><div><span><i className="health-key health-pending" />In progress</span><strong>{statsQuery.data?.pending_deliveries ?? 0}<small> deliveries</small></strong></div></div>
            </section>
          </div>
          <section className="panel activity-panel"><div className="panel-heading activity-heading"><div><h2>Recent deliveries</h2><p>A live view of your latest webhook attempts</p></div><button className="button button-light button-small" onClick={() => navigate('Deliveries')}>View all <ArrowRight size={14} /></button></div>
            {deliveryError ? <ErrorState error={deliveryError} retry={() => void deliveryQuery.refetch()} /> : deliveryQuery.isLoading ? <TableSkeleton /> : <DeliveryTable deliveries={deliveryRows} onSelect={setSelectedDelivery} />}
          </section>
        </>}

        {section === 'Deliveries' && <>
          <PageTitle eyebrow="OBSERVABILITY" title="Deliveries" description="Inspect every webhook attempt, trace failures, and replay events." action={<button className="button button-dark" onClick={() => navigate('Events')}><Plus size={16} /> Publish event</button>} />
          <section className="panel delivery-list-panel"><div className="filter-toolbar">
            <div className="search-field"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search events or endpoints" aria-label="Search events or endpoints" /></div>
            <div className="filter-select"><Filter size={15} /><select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Filter by status"><option value="">All statuses</option><option value="succeeded">Succeeded</option><option value="failed">Failed</option><option value="retrying">Retrying</option><option value="processing">Processing</option><option value="queued">Queued</option></select><ChevronDown size={14} /></div><span className="result-count">{deliveryRows.length} results</span>
          </div>{deliveryError ? <ErrorState error={deliveryError} retry={() => void deliveryQuery.refetch()} /> : deliveryQuery.isLoading ? <TableSkeleton /> : <DeliveryTable deliveries={deliveryRows} onSelect={setSelectedDelivery} />}</section>
        </>}

        {section === 'Endpoints' && <>
          <PageTitle eyebrow="DESTINATIONS" title="Endpoints" description="Manage the approved destinations receiving your webhook events." />
          <div className="endpoint-layout"><section className="panel endpoint-list-panel"><div className="panel-heading"><div><h2>Configured endpoints</h2><p>{endpointQuery.data?.length ?? 0} destinations in this workspace</p></div><span className="count-pill">{endpointQuery.data?.length ?? 0}</span></div>
            {endpointError ? <ErrorState error={endpointError} retry={() => void endpointQuery.refetch()} /> : endpointQuery.isLoading ? <PanelSkeleton /> : !endpointQuery.data?.length ? <EmptyState title="No endpoints configured" detail="Add a destination to start receiving events." /> : <div className="endpoint-list">{endpointQuery.data.map((endpoint) => <EndpointRow key={endpoint.id} endpoint={endpoint} />)}</div>}
          </section>
          <section className="panel create-endpoint-panel"><div className="form-icon"><Globe2 size={18} /></div><h2>Add an endpoint</h2><p>Destinations are limited to the approved local demo receiver.</p>
            <form onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); createEndpoint.mutate({ name: String(form.get('name') ?? ''), url: String(form.get('url') ?? '') }); event.currentTarget.reset() }} className="stack-form">
              <label>Endpoint name<input name="name" required maxLength={120} placeholder="e.g. Order service" /></label><label>Destination URL<input name="url" required type="url" placeholder="http://demo-receiver:9000/success" defaultValue="http://demo-receiver:9000/success" /></label>
              {createEndpoint.isError && <InlineError message={(createEndpoint.error as Error).message} />}<button className="button button-dark full-button" disabled={createEndpoint.isPending}><Plus size={16} />{createEndpoint.isPending ? 'Adding endpoint…' : 'Add endpoint'}</button>
            </form><div className="destination-note"><ShieldCheck size={15} /><span>Outbound requests are restricted to the approved demo origin.</span></div>
          </section></div>
        </>}

        {section === 'Events' && <>
          <PageTitle eyebrow="EVENT STREAM" title="Events" description="Publish a payload once. Relay fans it out asynchronously to your endpoints." />
          <div className="events-layout"><section className="panel event-form-panel"><div className="panel-heading"><div><h2>Publish an event</h2><p>Event delivery runs in the background</p></div><div className="async-tag"><Zap size={13} /> Async</div></div>
            <form onSubmit={submitEvent} className="stack-form"><label>Event type<input value={eventType} onChange={(event) => setEventType(event.target.value)} required maxLength={120} placeholder="order.created" /></label>
              <label>Payload <span className="label-meta">JSON</span><textarea value={payload} onChange={(event) => setPayload(event.target.value)} rows={7} spellCheck={false} /></label>
              <fieldset className="endpoint-picker"><legend>Deliver to endpoints <span>{selectedEndpoints.length} selected</span></legend>
                {endpointError ? <InlineError message={endpointError.message} /> : !endpointQuery.data?.length ? <p className="field-hint">Add an endpoint before publishing.</p> : endpointQuery.data.map((endpoint) => <label key={endpoint.id} className="endpoint-option">
                  <input type="checkbox" checked={selectedEndpoints.includes(endpoint.id)} onChange={() => toggleEndpoint(endpoint.id)} /><span className="custom-check"><Check size={12} /></span><span className="endpoint-option-icon"><Globe2 size={14} /></span><span><strong>{endpoint.name}</strong><small>{endpoint.url}</small></span>
                </label>)}
              </fieldset>{publishEvent.isError && <InlineError message={(publishEvent.error as Error).message} />}
              <button className="button button-dark full-button" disabled={publishEvent.isPending || selectedEndpoints.length === 0 || !eventType.trim()}><Send size={15} />{publishEvent.isPending ? 'Publishing…' : 'Publish event'}</button>
            </form>
          </section>
          <section className="panel event-history-panel"><div className="panel-heading"><div><h2>Recent events</h2><p>Latest events published in this workspace</p></div><span className="live-pill"><i /> LIVE</span></div>
            {eventError ? <ErrorState error={eventError} retry={() => void eventQuery.refetch()} /> : eventQuery.isLoading ? <PanelSkeleton /> : !eventQuery.data?.length ? <EmptyState title="No events published" detail="Your new events will appear here." /> : <div className="event-history-list">{eventQuery.data.map((event) => <div className="event-history-row" key={event.id}><div className="event-history-icon"><Zap size={15} /></div><div className="event-history-content"><strong>{event.event_type}</strong><small className="mono">{shortId(event.id)} · {Object.keys(event.payload).length} payload fields</small></div><time>{formatTime(event.created_at)}</time></div>)}</div>}
          </section></div>
        </>}
        <footer className="page-footer"><span><span className="brand-mini">◉</span> Relay <span>·</span> Local development environment</span><span><Server size={13} /> API <code>localhost:8001</code><span className="footer-divider" /> Auto-refresh on</span></footer>
      </div>
    </main>
    {notice && <div className="toast"><Check size={16} />{notice}</div>}
    {selectedDelivery && <DeliveryDrawer delivery={detailQuery.data} attempts={attemptQuery.data ?? []} isLoading={detailQuery.isLoading || attemptQuery.isLoading}
      error={(detailQuery.error ?? attemptQuery.error) as Error | null} replayPending={replay.isPending} replayError={replay.error as Error | null}
      onReplay={() => replay.mutate(selectedDelivery)} onClose={() => setSelectedDelivery(null)} />}
  </div>
}

export default App
