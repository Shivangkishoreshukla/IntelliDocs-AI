import {
  ArrowRight,
  Bot,
  FilePlus2,
  FileText,
  FolderOpen,
  MessageSquareText,
  Sparkles,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import EmptyState from '../components/EmptyState'
import PageHeading from '../components/PageHeading'
import { getApiErrorMessage, listChats, listDocuments } from '../api/client'

const workflow = [
  {
    title: 'Add your documents',
    description: 'Upload PDFs to create a private, searchable library.',
  },
  {
    title: 'Build local search',
    description: 'Pages are chunked, embedded, and indexed on this machine.',
  },
  {
    title: 'Ask with confidence',
    description: 'Get grounded answers with page-level source references.',
  },
]

function Dashboard() {
  const [documents, setDocuments] = useState([])
  const [chatCount, setChatCount] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    async function loadWorkspace() {
      const [documentResult, chatResult] = await Promise.allSettled([
        listDocuments(),
        listChats(),
      ])
      if (cancelled) return

      const failures = []
      if (documentResult.status === 'fulfilled') {
        setDocuments(documentResult.value.data)
      } else {
        failures.push(
          getApiErrorMessage(
            documentResult.reason,
            'Could not load documents.',
          ),
        )
      }
      if (chatResult.status === 'fulfilled') {
        setChatCount(chatResult.value.data.length)
      } else {
        failures.push(
          getApiErrorMessage(chatResult.reason, 'Could not load conversations.'),
        )
      }
      setError(failures.join('\n'))
      setLoading(false)
    }

    void loadWorkspace()
    return () => {
      cancelled = true
    }
  }, [])

  const readyDocuments = documents.filter((document) => document.status === 'ready')
  const stats = [
    {
      label: 'Documents',
      value: loading ? '—' : String(documents.length),
      note: `${readyDocuments.length} indexed and searchable`,
      icon: FileText,
    },
    {
      label: 'Indexed chunks',
      value: loading
        ? '—'
        : String(
            readyDocuments.reduce(
              (total, document) => total + document.chunk_count,
              0,
            ),
          ),
      note: 'Searchable knowledge',
      icon: FolderOpen,
    },
    {
      label: 'Conversations',
      value: chatCount === null ? '—' : String(chatCount),
      note: 'Saved conversations',
      icon: MessageSquareText,
    },
    {
      label: 'AI model',
      value: 'Gemma 3 1B',
      note: 'Configured locally',
      icon: Bot,
    },
  ]

  return (
    <>
      <PageHeading
        description="Your private workspace for exploring knowledge across documents."
        eyebrow="Workspace overview"
        title="Welcome to IntelliDocs"
      />

      <section className="hero-panel">
        <div className="hero-copy">
          <p className="eyebrow">Your knowledge, connected</p>
          <h2>Ask better questions of your documents.</h2>
          <p>
            Add PDFs to build a local knowledge base, then explore it with
            private AI-powered search and cited answers.
          </p>
          <div className="hero-actions">
            <Link className="primary-button" to="/documents">
              <FilePlus2 className="button-icon" />
              Add documents
            </Link>
            <Link className="secondary-button" to="/chat">
              <Sparkles className="button-icon" />
              Start a conversation
            </Link>
          </div>
        </div>
        <div aria-hidden="true" className="hero-art">
          <span className="hero-art-orbit" />
          <span className="hero-art-icon">
            <Sparkles />
          </span>
        </div>
      </section>

      {error && <p className="inline-notice dashboard-error" role="alert">{error}</p>}

      <section aria-label="Workspace statistics" className="stats-grid">
        {stats.map(({ label, value, note, icon: Icon }) => (
          <article className="stat-card" key={label}>
            <div className="stat-top">
              <span className="stat-label">{label}</span>
              <span className="stat-icon-wrap">
                <Icon aria-hidden="true" />
              </span>
            </div>
            <p className={`stat-value ${label === 'AI model' ? 'text-base' : ''}`}>
              {value}
            </p>
            <p className="stat-caption">{note}</p>
          </article>
        ))}
      </section>

      <div className="dashboard-grid">
        <section>
          <div className="section-row">
            <h2 className="section-title">Recent documents</h2>
            <Link className="section-link" to="/documents">
              View library <ArrowRight size={13} />
            </Link>
          </div>
          <div className="surface-card">
            {loading ? (
              <div className="loading-state" role="status">Loading workspace...</div>
            ) : documents.length ? (
              <div className="dashboard-document-list">
                {documents.slice(0, 4).map((document) => (
                  <div className="dashboard-document-row" key={document.id}>
                    <FileText aria-hidden="true" />
                    <span title={document.filename}>{document.filename}</span>
                    <span className={`status-badge status-${document.status}`}>
                      {document.status.replaceAll('_', ' ')}
                    </span>
                  </div>
                ))}
                <Link className="section-link dashboard-library-link" to="/documents">
                  View all documents <ArrowRight size={13} />
                </Link>
              </div>
            ) : (
              <EmptyState
                action={
                  <Link className="secondary-button" to="/documents">
                    Add your first PDF <ArrowRight className="button-icon" />
                  </Link>
                }
                description="Your library is ready. Add a PDF to start building your searchable knowledge base."
                icon={FileText}
                title="No documents yet"
              />
            )}
          </div>
        </section>

        <section>
          <div className="section-row">
            <h2 className="section-title">How it works</h2>
          </div>
          <div className="surface-card">
            <div className="card-heading">
              <div>
                <h3>Private by design</h3>
                <p>Your files and AI processing stay on your device.</p>
              </div>
            </div>
            <div className="workflow-list">
              {workflow.map((step, index) => (
                <div className="workflow-step" key={step.title}>
                  <span className="workflow-number">0{index + 1}</span>
                  <div>
                    <h4>{step.title}</h4>
                    <p>{step.description}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>
    </>
  )
}

export default Dashboard
