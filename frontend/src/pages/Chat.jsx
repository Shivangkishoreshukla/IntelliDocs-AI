import { useEffect, useRef, useState } from 'react'
import {
  ArrowUp,
  BookOpenText,
  FileText,
  Lightbulb,
  LoaderCircle,
  Plus,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import PageHeading from '../components/PageHeading'
import {
  getApiErrorMessage,
  getChat,
  listDocuments,
  sendChatMessage,
} from '../api/client'

const exampleQuestions = [
  'Summarize the key points in my documents',
  'What are the main themes across these files?',
  'Find the important dates and deadlines',
  'Compare the recommendations in my PDFs',
]

function Chat() {
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedChatId = searchParams.get('session')
  const skipHistoryLoad = useRef('')
  const transcriptEnd = useRef(null)
  const [message, setMessage] = useState('')
  const [documents, setDocuments] = useState([])
  const [documentsLoading, setDocumentsLoading] = useState(true)
  const [documentsError, setDocumentsError] = useState('')
  const [selectedDocumentIds, setSelectedDocumentIds] = useState(null)
  const [messages, setMessages] = useState([])
  const [chatSessionId, setChatSessionId] = useState('')
  const [chatTitle, setChatTitle] = useState('New conversation')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [historyError, setHistoryError] = useState('')
  const [historyErrorId, setHistoryErrorId] = useState('')

  useEffect(() => {
    let cancelled = false
    async function loadDocuments() {
      try {
        const response = await listDocuments()
        if (!cancelled) setDocuments(response.data)
      } catch (requestError) {
        if (!cancelled) {
          setDocumentsError(
            getApiErrorMessage(requestError, 'Could not load documents.'),
          )
        }
      } finally {
        if (!cancelled) setDocumentsLoading(false)
      }
    }

    void loadDocuments()
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    if (!requestedChatId) return undefined

    if (skipHistoryLoad.current === requestedChatId) {
      skipHistoryLoad.current = ''
      return undefined
    }

    async function loadHistory() {
      try {
        const response = await getChat(requestedChatId)
        if (cancelled) return
        setChatSessionId(response.data.id)
        setChatTitle(response.data.title)
        setHistoryError('')
        setHistoryErrorId('')
        setMessages(
          response.data.messages.map((item) => ({
            id: item.id,
            role: item.role,
            content: item.content,
            sources: item.sources ?? [],
          })),
        )
      } catch (requestError) {
        if (!cancelled) {
          setHistoryErrorId(requestedChatId)
          setHistoryError(
            getApiErrorMessage(requestError, 'Could not load this conversation.'),
          )
        }
      }
    }

    void loadHistory()
    return () => {
      cancelled = true
    }
  }, [requestedChatId])

  const readyDocuments = documents.filter((document) => document.status === 'ready')
  const allDocumentsSelected = selectedDocumentIds === null
  const activeChatId =
    requestedChatId && requestedChatId === chatSessionId ? chatSessionId : ''
  const visibleMessages = activeChatId ? messages : []
  const displayTitle = activeChatId ? chatTitle : 'New conversation'
  const loadingHistory = Boolean(
    requestedChatId &&
      requestedChatId !== chatSessionId &&
      historyErrorId !== requestedChatId,
  )

  useEffect(() => {
    transcriptEnd.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, sending])

  function toggleDocument(documentId) {
    const currentSelection = allDocumentsSelected
      ? readyDocuments.map((document) => document.id)
      : selectedDocumentIds
    const nextSelection = currentSelection.includes(documentId)
      ? currentSelection.filter((id) => id !== documentId)
      : [...currentSelection, documentId]
    setSelectedDocumentIds(
      nextSelection.length === readyDocuments.length ? null : nextSelection,
    )
  }

  async function submitQuestion(event) {
    event.preventDefault()
    const question = message.trim()
    if (!question || sending) return

    setSending(true)
    setError('')
    try {
      const response = await sendChatMessage(
        question,
        activeChatId || null,
        selectedDocumentIds,
      )
      const { chat_session_id: newSessionId, answer, sources } = response.data
      setChatSessionId(newSessionId)
      if (!activeChatId) {
        skipHistoryLoad.current = newSessionId
        setSearchParams({ session: newSessionId }, { replace: true })
      }
      if (!activeChatId) setChatTitle(question.slice(0, 80))
      setMessages((current) => [
        ...(activeChatId ? current : []),
        { role: 'user', content: question, sources: [] },
        { role: 'assistant', content: answer, sources },
      ])
      setMessage('')
    } catch (requestError) {
      setError(getApiErrorMessage(requestError, 'Could not generate an answer.'))
    } finally {
      setSending(false)
    }
  }

  function startNewConversation() {
    setChatSessionId('')
    setChatTitle('New conversation')
    setMessages([])
    setSearchParams({}, { replace: true })
    setMessage('')
    setError('')
  }

  return (
    <>
      <PageHeading
        description="Ask questions and get answers grounded in your selected documents."
        eyebrow="Document intelligence"
        title="AI chat"
      />

      <div className="chat-layout">
        <section aria-label="Chat conversation" className="surface-card chat-panel">
          <div className="chat-panel-header">
            <div className="chat-panel-title">
              <span className="chat-panel-title-icon">
                <Sparkles aria-hidden="true" />
              </span>
              <span>
                <strong title={displayTitle}>{displayTitle}</strong>
                <span>Answers with page-level citations</span>
              </span>
            </div>
            <button
              className="new-chat-button"
              disabled={sending}
              onClick={startNewConversation}
              type="button"
            >
              <Plus aria-hidden="true" />
              New chat
            </button>
          </div>

          <div aria-live="polite" className="chat-transcript">
            {loadingHistory ? (
              <div className="loading-state" role="status">
                <LoaderCircle className="spin" aria-hidden="true" />
                Loading conversation...
              </div>
            ) : visibleMessages.length || sending ? (
              <div className="message-list">
                {visibleMessages.map((item, index) => (
                  <article
                    className={`message-row message-${item.role}`}
                    key={item.id ?? `${item.role}-${index}`}
                  >
                    <div className="message-avatar" aria-hidden="true">
                      {item.role === 'assistant' ? (
                        <Sparkles />
                      ) : (
                        <span>You</span>
                      )}
                    </div>
                    <div className="message-content">
                      <p className="message-role">
                        {item.role === 'assistant' ? 'IntelliDocs AI' : 'You'}
                      </p>
                      <p className="message-text">{item.content}</p>
                      {item.sources?.length > 0 && (
                        <div className="source-list" aria-label="Answer sources">
                          {item.sources.map((source) => (
                            <span
                              className="source-chip"
                              key={`${source.document_id}-${source.page_number}-${source.source_id}`}
                            >
                              <FileText aria-hidden="true" />
                              {source.filename} · page {source.page_number}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </article>
                ))}
                {sending && (
                  <div className="chat-loading" role="status">
                    <LoaderCircle className="spin" aria-hidden="true" />
                    Searching your documents and generating an answer...
                  </div>
                )}
                <div ref={transcriptEnd} />
              </div>
            ) : (
              <div className="chat-workspace">
                <span className="chat-empty-icon">
                  <BookOpenText aria-hidden="true" />
                </span>
                <h2>What would you like to explore?</h2>
                <p>
                  Add a PDF library, then ask a question. Answers are generated
                  locally and include references to the source pages.
                </p>
                <div className="prompt-grid">
                  {exampleQuestions.map((question) => (
                    <button
                      className="prompt-card"
                      key={question}
                      onClick={() => {
                        setMessage(question)
                        setError('')
                      }}
                      type="button"
                    >
                      <Lightbulb aria-hidden="true" />
                      {question}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          <form className="chat-composer" onSubmit={submitQuestion}>
            <div className="composer-box">
              <textarea
                aria-label="Ask a question"
                disabled={sending || loadingHistory}
                maxLength={2000}
                onChange={(event) => setMessage(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault()
                    event.currentTarget.form?.requestSubmit()
                  }
                }}
                placeholder="Ask anything about your documents..."
                rows={1}
                value={message}
              />
              <button
                aria-label="Send question"
                className="send-button"
                disabled={!message.trim() || sending || loadingHistory}
                type="submit"
              >
                {sending ? (
                  <LoaderCircle className="spin" aria-hidden="true" />
                ) : (
                  <ArrowUp aria-hidden="true" />
                )}
              </button>
            </div>
            <p className="composer-note">
              <FileText aria-hidden="true" className="inline-note-icon" />
              Grounded answers only · Your files stay on this device
            </p>
            {error && <p className="inline-notice" role="alert">{error}</p>}
            {historyErrorId === requestedChatId && historyError && (
              <p className="inline-notice" role="alert">{historyError}</p>
            )}
          </form>
        </section>

        <aside className="chat-side-panel">
          <section className="chat-side-card">
            <h3>Knowledge sources</h3>
            <p>Select which indexed documents to search for this conversation.</p>
            <button
              aria-pressed={allDocumentsSelected}
              className={`document-filter-button ${allDocumentsSelected ? 'filter-selected' : ''}`}
              disabled={!readyDocuments.length || documentsLoading || sending}
              onClick={() => setSelectedDocumentIds(null)}
              type="button"
            >
              <FileText aria-hidden="true" />
              All documents
              <span>{readyDocuments.length}</span>
            </button>
            {documentsLoading ? (
              <p className="muted-small">Loading document library...</p>
            ) : documentsError ? (
              <p className="inline-notice" role="alert">{documentsError}</p>
            ) : readyDocuments.length ? (
              <div className="document-filter-list">
                {readyDocuments.map((document) => (
                  <label className="document-filter-option" key={document.id}>
                    <input
                      checked={
                        allDocumentsSelected ||
                        selectedDocumentIds?.includes(document.id)
                      }
                      disabled={sending}
                      onChange={() => toggleDocument(document.id)}
                      type="checkbox"
                    />
                    <span title={document.filename}>{document.filename}</span>
                  </label>
                ))}
              </div>
            ) : (
              <p className="muted-small">Add and index a PDF to search it here.</p>
            )}
            {!allDocumentsSelected && selectedDocumentIds?.length > 0 && (
              <p className="muted-small">
                Searching {selectedDocumentIds.length} selected document
                {selectedDocumentIds.length === 1 ? '' : 's'}.
              </p>
            )}
          </section>
          <section className="chat-side-card">
            <h3>Local model</h3>
            <p>Responses are generated on your computer with no paid API.</p>
            <div className="model-row">
              <span className="model-icon">
                <Sparkles aria-hidden="true" />
              </span>
              <span>Gemma 3 1B</span>
              <span className="model-state">Local</span>
            </div>
          </section>
          <div className="notice">
            <ShieldCheck aria-hidden="true" />
            Only retrieved document excerpts are sent to the local model.
          </div>
        </aside>
      </div>
    </>
  )
}

export default Chat
