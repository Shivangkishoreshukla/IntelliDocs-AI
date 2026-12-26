import { useEffect, useState } from 'react'
import { Archive, LoaderCircle, MessageSquareText } from 'lucide-react'
import { Link } from 'react-router-dom'
import EmptyState from '../components/EmptyState'
import PageHeading from '../components/PageHeading'
import { getApiErrorMessage, listChats } from '../api/client'

function formatDate(value) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

function History() {
  const [chats, setChats] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    async function loadChats() {
      try {
        const response = await listChats()
        if (!cancelled) setChats(response.data)
      } catch (requestError) {
        if (!cancelled) {
          setError(getApiErrorMessage(requestError, 'Could not load chat history.'))
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    void loadChats()
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <>
      <PageHeading
        description="Pick up where you left off in previous document conversations."
        eyebrow="Your workspace"
        title="Chat history"
      />
      <section className="surface-card">
        <div className="card-heading">
          <div>
            <h3>Recent conversations</h3>
            <p>Your saved conversations are stored locally.</p>
          </div>
          <span className="history-count">
            {chats.length} {chats.length === 1 ? 'conversation' : 'conversations'}
          </span>
        </div>
        {error && <p className="inline-notice" role="alert">{error}</p>}
        {loading ? (
          <div className="loading-state" role="status">
            <LoaderCircle className="spin" aria-hidden="true" />
            Loading saved conversations...
          </div>
        ) : chats.length ? (
          <div className="history-list">
            {chats.map((chat) => (
              <Link
                className="history-item"
                key={chat.id}
                to={`/chat?session=${encodeURIComponent(chat.id)}`}
              >
                <span className="history-item-icon">
                  <MessageSquareText aria-hidden="true" />
                </span>
                <span className="history-item-copy">
                  <strong>{chat.title}</strong>
                  <span>Updated {formatDate(chat.updated_at)}</span>
                </span>
                <span className="history-item-arrow" aria-hidden="true">›</span>
              </Link>
            ))}
          </div>
        ) : (
          <EmptyState
            className="history-empty"
            description="Start a conversation about your documents and it will appear here."
            icon={MessageSquareText}
            title="No conversations yet"
          />
        )}
      </section>
      <div className="history-privacy">
        <Archive aria-hidden="true" />
        Conversation history is kept in your local IntelliDocs database.
      </div>
    </>
  )
}

export default History
