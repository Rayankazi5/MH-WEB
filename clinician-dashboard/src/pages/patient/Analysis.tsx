import { useEffect, useState } from 'react'
import { api, type Explanation } from '../../services/api'
import { useShell } from './Shell'

const KEYWORDS = [
  { key: 'sleep',    label: 'Sleep & Eating', icon: '🌙' },
  { key: 'mood',     label: 'Mood',           icon: '🌤️' },
  { key: 'anxiety',  label: 'Worries',        icon: '💭' },
  { key: 'energy',   label: 'Motivation',     icon: '⚡' },
  { key: 'thoughts', label: 'Thoughts',       icon: '🌀' },
  { key: 'social',   label: 'Relationships',  icon: '🤝' },
  { key: 'overall', label: 'Overall', icon: '🗓️' },
]

type ChatEntry = { label: string; response: string; askTherapist?: boolean; scope?: string | null }

const LEVEL_TEXT: Record<string, string> = { low: 'Low', mild: 'Mild', elevated: 'Elevated', high: 'High' }
const AREA_CLR: Record<string, string> = { anxious: '#FB923C', obsessive: '#F87171', trauma: '#60A5FA', interpersonal: '#4ADE80' }

// Names only what the patient reported: "self", "others" and/or "hopeless"
function supportMessage(reasons: string[]): string {
  const targets = [reasons.includes('self') && 'yourself', reasons.includes('others') && 'someone else'].filter(Boolean)
  const parts: string[] = []
  if (reasons.includes('hopeless')) parts.push('been feeling hopeless')
  if (targets.length) parts.push(`had thoughts of harming ${targets.join(' or ')}`)
  const told = parts.length ? `You told us you've ${parts.join(' and ')}. ` : ''
  return `${told}Please contact your clinician or a crisis line — iCall 9152987821 · Vandrevala 1860-2662-345.`
}

export default function PatientAnalysis() {
  const { c } = useShell()

  const [explanation, setExplanation] = useState<Explanation | null>(null)
  const [openArea, setOpenArea] = useState<string | null>(null)
  const [moodPoints, setMoodPoints] = useState<number[]>([])
  // From the server: 'none' (no check-in yet), 'ok', 'attention', or 'safety' (a safety answer)
  const [verdict, setVerdict] = useState<'none' | 'ok' | 'attention' | 'safety'>('none')
  const verdictOk = verdict === 'ok'
  const [safetyReasons, setSafetyReasons] = useState<string[]>([])
  const [xaiOpen, setXaiOpen] = useState(false)

  const [explored, setExplored] = useState<Set<string>>(new Set())
  const [chat, setChat] = useState<ChatEntry[]>([])
  const [loading, setLoading] = useState(false)
  const [ventText, setVentText] = useState('')
  const [ventLoading, setVentLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.patient.explain().then(setExplanation).catch(() => {})
    api.patient.history().then(data => {
      const mood = data
        .filter(d => d.domain === 'depressive')
        .slice(-7)
        .map(d => Math.round((1 - d.score) * 100))
      if (mood.length > 0) setMoodPoints(mood)
    }).catch(() => {})
    api.patient.wellbeing().then(w => {
      setSafetyReasons(w.safety_reasons ?? [])
      setVerdict(w.risk.reason === 'safety' ? 'safety' : w.risk.label === 'No data' ? 'none' : w.risk.label === 'Low' ? 'ok' : 'attention')
    }).catch(() => {})
  }, [])

  const handleKeyword = async (key: string, label: string) => {
    if (loading || explored.has(key)) return
    setLoading(true)
    setError('')
    try {
      const r = await api.patient.insight({ keyword: key })
      setChat(prev => [...prev, { label, response: r.response, askTherapist: r.ask_therapist, scope: r.scope }])
      setExplored(prev => new Set([...prev, key]))
    } catch {
      setError('Could not load insight. Try again in a moment.')
    } finally {
      setLoading(false)
    }
  }

  const handleVent = async () => {
    if (!ventText.trim() || ventLoading) return
    setVentLoading(true)
    setError('')
    try {
      const r = await api.patient.insight({ free_text: ventText.trim() })
      setChat(prev => [...prev, { label: 'Your thoughts', response: r.response, askTherapist: r.ask_therapist, scope: r.scope }])
      setVentText('')
    } catch {
      setError('Could not process your message.')
    } finally {
      setVentLoading(false)
    }
  }

  // Chart only real mood data — with fewer than 2 check-ins there is nothing to plot
  const hasTrend = moodPoints.length >= 2
  const chartData = hasTrend ? moodPoints : [0, 0]
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].slice(0, chartData.length)
  const hi = Math.max(...chartData), lo = Math.min(...chartData)
  const ny = (v: number) => 90 - ((v - lo) / (hi - lo + 1)) * 76
  const W = 310
  const pts = chartData.map((v, i) => `${(i / Math.max(chartData.length - 1, 1)) * (W - 40) + 20},${ny(v)}`).join(' ')

  return (
    <div style={{ paddingTop: 6 }}>
      <h2 style={{ fontFamily: "'Cormorant Garamond', serif", fontSize: 28, fontWeight: 500, color: c.txt, marginBottom: 4 }}>
        AI Analysis
      </h2>
      <p style={{ color: c.txt3, fontSize: 13, marginBottom: 18 }}>Your behavioural data at a glance</p>

      {/* Mood chart */}
      <div className="arx-card">
        <div style={{ color: c.txt3, fontSize: 10, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '.06em', marginBottom: 12 }}>
          Mood Trend
        </div>
        {!hasTrend && (
          <p style={{ color: c.txt3, fontSize: 13, margin: '8px 0 4px' }}>
            Your mood trend appears after two or more check-ins.
          </p>
        )}
        {hasTrend && <svg width="100%" viewBox="0 0 310 105" style={{ overflow: 'visible' }}>
          <defs>
            <linearGradient id="arxGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={c.pri} stopOpacity={0.3} />
              <stop offset="100%" stopColor={c.pri} stopOpacity={0} />
            </linearGradient>
          </defs>
          {[25, 50, 75].map(y => (
            <line key={y} x1={10} y1={105 - y} x2={300} y2={105 - y} stroke={c.bdr} strokeWidth={1} />
          ))}
          <polygon points={`20,95 ${pts} ${(chartData.length - 1) / Math.max(chartData.length - 1, 1) * (W - 40) + 20},95`} fill="url(#arxGrad)" />
          <polyline points={pts} fill="none" stroke={c.pri} strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" />
          {chartData.map((v, i) => (
            <circle key={i} cx={(i / Math.max(chartData.length - 1, 1)) * (W - 40) + 20} cy={ny(v)} r={4} fill={c.pri} stroke={c.surf} strokeWidth={2} />
          ))}
          {days.map((d, i) => (
            <text key={d} x={(i / Math.max(days.length - 1, 1)) * (W - 40) + 20} y={104} textAnchor="middle" fontSize={9} fill={c.txt3} fontFamily="Nunito, sans-serif">{d}</text>
          ))}
        </svg>}
      </div>

      {/* Verdict */}
      <div style={{
        background: verdictOk ? 'rgba(74,222,128,.08)' : verdict === 'safety' ? 'rgba(248,113,113,.1)' : 'rgba(251,146,60,.08)',
        border: `1px solid ${verdictOk ? 'rgba(74,222,128,.2)' : 'rgba(251,146,60,.22)'}`,
        borderRadius: 20, padding: '16px 18px', marginBottom: 14,
        display: 'flex', gap: 14, alignItems: 'center',
      }}>
        <div style={{
          width: 42, height: 42, borderRadius: 13, flexShrink: 0,
          background: verdictOk ? 'rgba(74,222,128,.15)' : 'rgba(251,146,60,.15)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 20,
        }}>
          {verdictOk ? '✅' : verdict === 'safety' ? '🆘' : verdict === 'none' ? '📋' : '📊'}
        </div>
        <div>
          <div style={{ fontWeight: 700, color: verdictOk ? '#4ADE80' : verdict === 'safety' ? '#F87171' : verdict === 'none' ? '#9CA3AF' : '#FB923C', fontSize: 14, marginBottom: 2 }}>
            {{ none: 'No check-ins yet', ok: 'Patterns Stable', attention: 'Patterns Need Attention', safety: 'Please reach out for support' }[verdict]}
          </div>
          <div style={{ color: c.txt2, fontSize: 13 }}>
            {{
              none: 'Complete a check-in to see your patterns here.',
              ok: 'Your behavioural signals are within a healthy range. Keep it up.',
              attention: 'Some areas show elevated concern. Check insights below for details.',
              safety: supportMessage(safetyReasons),
            }[verdict]}
          </div>
        </div>
      </div>

      {/* XAI: why each area scored what it did */}
      {explanation && explanation.areas.length > 0 && (
        <div className="arx-card" style={{ padding: 0, overflow: 'hidden', marginBottom: 14 }}>
          <button onClick={() => setXaiOpen(!xaiOpen)} style={{
            width: '100%', padding: '18px 20px', background: 'transparent', border: 'none',
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            cursor: 'pointer', color: c.txt, fontSize: 14, fontWeight: 700,
            fontFamily: "'Nunito', sans-serif",
          }}>
            <span>🔍 Why your areas look this way (XAI)</span>
            <span style={{ color: c.pri, display: 'inline-block', transform: xaiOpen ? 'rotate(180deg)' : 'none', transition: 'transform .2s' }}>▾</span>
          </button>
          {xaiOpen && (
            <div style={{ padding: '0 20px 20px', borderTop: `1px solid ${c.bdr}` }}>
              <p style={{ color: c.txt3, fontSize: 12, marginTop: 12, marginBottom: 14, lineHeight: 1.6 }}>
                From your latest check-in. Each area is 0–100 (higher = more strain). Tap an area to see exactly
                which answers added to it.{explanation.confidence !== null && ` Confidence: ${explanation.confidence}%.`}
              </p>
              {explanation.areas.map(a => {
                const clr = AREA_CLR[a.area] ?? c.pri
                const open = openArea === a.area
                return (
                  <div key={a.area} style={{ marginBottom: 12 }}>
                    <button onClick={() => setOpenArea(open ? null : a.area)} aria-expanded={open} style={{
                      width: '100%', background: 'transparent', border: 'none', padding: 0, cursor: 'pointer',
                      textAlign: 'left', fontFamily: "'Nunito', sans-serif",
                    }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4, gap: 8 }}>
                        <span style={{ color: c.txt2, fontSize: 12 }}>
                          {open ? '▾' : '▸'} {a.label}
                          {a.guidance === 'therapist' && (
                            <span style={{ marginLeft: 8, fontSize: 10, fontWeight: 700, color: '#60A5FA', background: 'rgba(96,165,250,.12)', borderRadius: 8, padding: '2px 7px' }}>
                              🩺 Ask your therapist
                            </span>
                          )}
                        </span>
                        <span style={{ color: clr, fontSize: 12, fontWeight: 700, whiteSpace: 'nowrap' }}>{a.score} · {LEVEL_TEXT[a.level]}</span>
                      </div>
                      <div className="arx-prog">
                        <div className="arx-prog-fill" style={{ width: `${a.score}%`, background: clr }} />
                      </div>
                    </button>
                    {open && (
                      <div style={{ padding: '10px 2px 4px', fontSize: 12, color: c.txt2 }}>
                        {a.drivers.length === 0 && a.other_points === 0 && (
                          <p style={{ margin: '0 0 8px', color: c.txt3 }}>Nothing added to this area — every related answer was “Never”.</p>
                        )}
                        {a.drivers.map(d => (
                          <div key={d.item} style={{ display: 'grid', gridTemplateColumns: '1fr 56px', gap: 8, alignItems: 'center', marginBottom: 6 }}>
                            <div>
                              <div>{d.label}{d.answer && <span style={{ color: c.txt3 }}> — {d.answer}</span>}</div>
                              <div style={{ height: 4, borderRadius: 2, background: c.bdr, marginTop: 3 }}>
                                <div style={{ height: 4, borderRadius: 2, width: `${Math.min(100, d.points)}%`, background: clr }} />
                              </div>
                            </div>
                            <span style={{ textAlign: 'right', color: clr, fontWeight: 700 }}>+{d.points.toFixed(1)}</span>
                          </div>
                        ))}
                        {a.other_points > 0 && (
                          <div style={{ display: 'flex', justifyContent: 'space-between', color: c.txt3, marginBottom: 6 }}>
                            <span>Other answers</span><span>+{a.other_points.toFixed(1)}</span>
                          </div>
                        )}
                        {a.helping.length > 0 && (
                          <p style={{ margin: '6px 0', color: '#4ADE80' }}>✓ Going well: {a.helping.join(', ')}</p>
                        )}
                        {a.not_measured > 0 && (
                          <p style={{ margin: '6px 0', color: c.txt3 }}>{a.not_measured} related signal{a.not_measured > 1 ? 's' : ''} not measured this time (e.g. no journal entry).</p>
                        )}
                        {a.guidance === 'therapist' && (
                          <p style={{ margin: '8px 0 0', color: '#60A5FA' }}>
                            🩺 We won't give general tips here — {a.guidance_reason ?? 'this is one for your therapist'}.
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}
              <p style={{ color: c.txt3, fontSize: 11, marginTop: 10, lineHeight: 1.5 }}>
                The numbers add up exactly to each area's score. This is guidance, not a diagnosis.
              </p>
            </div>
          )}
        </div>
      )}

      {/* Insight keyword chips */}
      <div style={{ color: c.txt3, fontSize: 10, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '.07em', marginBottom: 12 }}>
        Explore Insights
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginBottom: 18 }}>
        {KEYWORDS.map(k => {
          const done = explored.has(k.key)
          return (
            <button key={k.key} onClick={() => handleKeyword(k.key, k.label)}
              disabled={loading || done} style={{
                display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4,
                padding: '12px 8px', borderRadius: 16, cursor: done || loading ? 'default' : 'pointer',
                background: done ? `${c.pri}15` : c.surf,
                border: `1px solid ${done ? c.pri + '50' : c.bdr}`,
                transition: 'all .2s', fontFamily: "'Nunito', sans-serif",
              }}>
              <span style={{ fontSize: 18 }}>{k.icon}</span>
              <span style={{ fontSize: 11, fontWeight: 700, color: done ? c.pri : c.txt3 }}>
                {k.label}{done ? ' ✓' : ''}
              </span>
            </button>
          )
        })}
      </div>

      {loading && (
        <div style={{ textAlign: 'center', padding: '1rem 0', color: c.txt3, fontSize: 14 }}>
          Generating insight…
        </div>
      )}

      {/* Chat responses */}
      {chat.map((entry, i) => (
        <div key={i} className="arx-card" style={{ marginBottom: 12 }}>
          <div style={{ color: c.txt3, fontSize: 10, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '.06em', marginBottom: 8 }}>
            {entry.label}
          </div>
          <p style={{ margin: 0, color: c.txt2, fontSize: 13, lineHeight: 1.7, whiteSpace: 'pre-line' }}>{entry.response}</p>
          {entry.askTherapist && entry.scope !== 'crisis' && (
            <div style={{ marginTop: 10, fontSize: 12, fontWeight: 700, color: '#60A5FA', background: 'rgba(96,165,250,.1)', borderRadius: 10, padding: '8px 10px' }}>
              🩺 Ask your therapist — this is something to talk through with them.
            </div>
          )}
        </div>
      ))}

      {error && <p style={{ color: '#F87171', fontSize: 13, marginBottom: 10 }}>{error}</p>}

      {/* Vent section — unlocks after first insight */}
      {explored.size >= 1 && (
        <div style={{ marginTop: 8, background: `${c.pri}08`, border: `1px solid ${c.pri}22`, borderRadius: 20, padding: '18px 16px' }}>
          <div style={{ fontWeight: 700, color: c.txt, fontSize: 14, marginBottom: 4 }}>Anything on your mind?</div>
          <p style={{ color: c.txt3, fontSize: 13, lineHeight: 1.6, marginBottom: 12 }}>
            Share freely — you'll get a gentle, data-grounded reflection back.
          </p>
          <textarea className="arx-input" value={ventText} onChange={e => setVentText(e.target.value)}
            placeholder="Write freely…" rows={4} style={{ marginBottom: 10 }} />
          <button disabled={!ventText.trim() || ventLoading} onClick={handleVent} style={{
            width: '100%', padding: 12,
            background: `linear-gradient(135deg, ${c.pri}, ${c.priDim})`,
            color: '#fff', border: 'none', borderRadius: 14,
            fontSize: 14, fontWeight: 700, cursor: 'pointer',
            opacity: !ventText.trim() || ventLoading ? 0.5 : 1,
            fontFamily: "'Nunito', sans-serif",
          }}>
            {ventLoading ? 'Reflecting…' : 'Share thoughts'}
          </button>
        </div>
      )}
    </div>
  )
}
