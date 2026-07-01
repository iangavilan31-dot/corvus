import { VisionAnalysis } from '../../types/corvus'

interface Props {
  analysis: VisionAnalysis | null
}

export function AnalysisPanel({ analysis }: Props) {
  return (
    <div className="panel panel-analysis">
      <div className="panel-header">
        <span className="panel-icon">◉</span>
        <span className="panel-title">Environmental Analysis</span>
      </div>
      <div className="panel-body">
        {!analysis ? (
          <div style={{ color: 'var(--text-dim)', fontFamily: 'var(--font-mono)', fontSize: 10, padding: '8px 0' }}>
            No analysis yet — trigger scan or wait for interval
          </div>
        ) : (
          <>
            <div className="analysis-section">
              <div className="analysis-label">Current Activity</div>
              <div className="analysis-value">{analysis.user_activity}</div>
            </div>

            <div className="analysis-section">
              <div className="analysis-label">Context</div>
              <div className="analysis-value" style={{ fontSize: 12 }}>{analysis.context}</div>
            </div>

            {analysis.hands.detected && (
              <div className="analysis-section">
                <div className="analysis-label">Hands ({analysis.hands.count})</div>
                <div className="analysis-value" style={{ fontSize: 12 }}>{analysis.hands.activity}</div>
              </div>
            )}

            {analysis.objects.length > 0 && (
              <div className="analysis-section">
                <div className="analysis-label">Detected Objects</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 2, marginTop: 4 }}>
                  {analysis.objects.map((obj, i) => (
                    <div key={i} className="object-chip">
                      <span>{obj.name}</span>
                      <div className="confidence-bar" style={{ width: 30 }}>
                        <div className="confidence-fill" style={{ width: `${(obj.confidence ?? 0.9) * 100}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {analysis.suggestions.length > 0 && (
              <div className="analysis-section">
                <div className="analysis-label">CORVUS Notes</div>
                {analysis.suggestions.map((s, i) => (
                  <div key={i} className="suggestion-item">→ {s}</div>
                ))}
              </div>
            )}

            <div className="analysis-section">
              <div className="analysis-label">Mood Detected</div>
              <div className="analysis-value" style={{ color: 'var(--green)', fontSize: 12 }}>
                {analysis.mood}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
