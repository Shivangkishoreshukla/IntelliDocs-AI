import { Check, Cpu, Database, HardDrive, ShieldCheck } from 'lucide-react'
import PageHeading from '../components/PageHeading'

const modelSettings = [
  {
    label: 'Chat model',
    detail: 'Used to write answers from retrieved document passages.',
    value: 'gemma3:1b',
  },
  {
    label: 'Embedding model',
    detail: 'Converts text chunks and questions into local vectors.',
    value: 'all-MiniLM-L6-v2',
  },
  {
    label: 'Reranker',
    detail: 'Reorders likely passages before answer generation.',
    value: 'MiniLM cross-encoder',
  },
]

function Settings() {
  return (
    <>
      <PageHeading
        description="Review the local models and storage used by your workspace."
        eyebrow="Workspace preferences"
        title="Settings"
      />

      <div className="settings-grid">
        <section className="surface-card settings-section">
          <div className="card-heading">
            <div>
              <h3>AI models</h3>
              <p>All models run locally on this machine.</p>
            </div>
            <span className="settings-badge">
              <Check aria-hidden="true" />
              Local
            </span>
          </div>
          <div className="settings-list">
            {modelSettings.map((item) => (
              <div className="settings-row" key={item.label}>
                <div>
                  <h4>{item.label}</h4>
                  <p>{item.detail}</p>
                </div>
                <span className="settings-value">{item.value}</span>
              </div>
            ))}
          </div>
        </section>

        <div className="settings-stack">
          <section className="surface-card settings-section">
            <div className="card-heading">
              <div>
                <h3>Privacy & storage</h3>
                <p>Data stays on your device.</p>
              </div>
              <ShieldCheck className="settings-heading-icon" />
            </div>
            <div className="settings-list">
              <div className="settings-row">
                <div>
                  <h4>Document files</h4>
                  <p>Stored in the backend uploads folder.</p>
                </div>
                <HardDrive className="settings-row-icon" />
              </div>
              <div className="settings-row">
                <div>
                  <h4>Vector index</h4>
                  <p>Persistent ChromaDB on this machine.</p>
                </div>
                <Database className="settings-row-icon" />
              </div>
              <div className="settings-row">
                <div>
                  <h4>Inference device</h4>
                  <p>Local CPU / Ollama runtime.</p>
                </div>
                <Cpu className="settings-row-icon" />
              </div>
            </div>
          </section>

          <div className="notice">
            <ShieldCheck aria-hidden="true" />
            No paid APIs or hosted vector databases are used. Model files are
            downloaded once and inference runs locally.
          </div>
        </div>
      </div>
    </>
  )
}

export default Settings
