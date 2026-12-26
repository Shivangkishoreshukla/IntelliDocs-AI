import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Check,
  FileText,
  LoaderCircle,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import EmptyState from '../components/EmptyState'
import PageHeading from '../components/PageHeading'
import {
  deleteDocument,
  getApiErrorMessage,
  listDocuments,
  retryDocumentIndex,
  uploadDocument,
} from '../api/client'

const MAX_FILE_SIZE = 50 * 1024 * 1024

function formatDate(value) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(
    new Date(value),
  )
}

function Documents() {
  const fileInput = useRef(null)
  const [documents, setDocuments] = useState([])
  const [selectedFiles, setSelectedFiles] = useState([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState('')
  const [deletingId, setDeletingId] = useState('')
  const [retryingId, setRetryingId] = useState('')
  const [confirmDeleteId, setConfirmDeleteId] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [isDragging, setIsDragging] = useState(false)

  const refreshDocuments = useCallback(async () => {
    try {
      const response = await listDocuments()
      setDocuments(response.data)
    } catch (requestError) {
      setError(getApiErrorMessage(requestError, 'Could not load documents.'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    listDocuments()
      .then((response) => {
        if (!cancelled) setDocuments(response.data)
      })
      .catch((requestError) => {
        if (!cancelled) {
          setError(getApiErrorMessage(requestError, 'Could not load documents.'))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  function selectFiles(fileList) {
    const files = Array.from(fileList ?? [])
    if (!files.length) return

    const validFiles = []
    const invalidFiles = []
    for (const file of files) {
      if (!file.name.toLowerCase().endsWith('.pdf')) {
        invalidFiles.push(`${file.name}: only PDF files are accepted.`)
      } else if (file.size > MAX_FILE_SIZE) {
        invalidFiles.push(`${file.name}: exceeds the 50 MB upload limit.`)
      } else {
        validFiles.push(file)
      }
    }

    setSelectedFiles(validFiles)
    setNotice('')
    setError(invalidFiles.join('\n'))
  }

  function chooseFiles(event) {
    selectFiles(event.target.files)
    event.target.value = ''
  }

  async function handleUpload(event) {
    event.preventDefault()
    if (!selectedFiles.length || uploading) return

    setUploading(true)
    setError('')
    setNotice('')
    let uploadedCount = 0
    const failures = []
    const filesToUpload = [...selectedFiles]

    try {
      for (const [index, file] of filesToUpload.entries()) {
        setUploadProgress(
          `Indexing ${file.name} (${index + 1} of ${filesToUpload.length})...`,
        )
        try {
          await uploadDocument(file)
          uploadedCount += 1
        } catch (requestError) {
          failures.push(
            `${file.name}: ${getApiErrorMessage(requestError, 'Upload failed.')}`,
          )
        }
      }

      setSelectedFiles([])
      await refreshDocuments()
      if (failures.length) {
        setError(failures.join('\n'))
      } else if (uploadedCount) {
        setNotice(
          `${uploadedCount} PDF${uploadedCount === 1 ? '' : 's'} uploaded and indexed.`,
        )
      }
    } finally {
      setUploading(false)
      setUploadProgress('')
    }
  }

  async function handleRetry(document) {
    setRetryingId(document.id)
    setError('')
    setNotice('')
    try {
      const response = await retryDocumentIndex(document.id)
      setDocuments((current) =>
        current.map((item) => (item.id === document.id ? response.data : item)),
      )
      setNotice(`${document.filename} is indexed and ready to search.`)
    } catch (requestError) {
      setError(
        `${document.filename}: ${getApiErrorMessage(requestError, 'Indexing retry failed.')}`,
      )
      await refreshDocuments()
    } finally {
      setRetryingId('')
    }
  }

  async function handleDelete(document) {
    setDeletingId(document.id)
    setError('')
    setNotice('')
    try {
      await deleteDocument(document.id)
      setDocuments((current) =>
        current.filter((item) => item.id !== document.id),
      )
      setConfirmDeleteId('')
      setNotice(`${document.filename} and its local index were removed.`)
    } catch (requestError) {
      setError(
        `${document.filename}: ${getApiErrorMessage(requestError, 'Could not delete the document.')}`,
      )
      await refreshDocuments()
    } finally {
      setDeletingId('')
    }
  }

  const filteredDocuments = documents.filter((document) =>
    document.filename.toLowerCase().includes(search.trim().toLowerCase()),
  )

  return (
    <>
      <PageHeading
        description="Organize your PDFs and prepare them for private, local search."
        eyebrow="Knowledge base"
        title="Document library"
      />

      <section aria-label="Upload PDF" className="surface-card">
        <div className="card-heading">
          <div>
            <h3>Add documents</h3>
            <p>PDF files up to 50 MB are supported. Select multiple files to upload them together.</p>
          </div>
        </div>
        <form onSubmit={handleUpload}>
          <div
            className={`document-dropzone ${isDragging ? 'document-dropzone-active' : ''}`}
            aria-disabled={uploading}
            onDragEnter={(event) => {
              event.preventDefault()
              if (!uploading) setIsDragging(true)
            }}
            onDragLeave={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget)) {
                setIsDragging(false)
              }
            }}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault()
              setIsDragging(false)
              if (!uploading) selectFiles(event.dataTransfer.files)
            }}
          >
            <span className="empty-icon">
              <Upload aria-hidden="true" />
            </span>
            <p className="dropzone-title">
              {uploading
                ? uploadProgress
                : selectedFiles.length
                  ? `${selectedFiles.length} PDF${selectedFiles.length === 1 ? '' : 's'} selected`
                  : 'Drop your PDFs here'}
            </p>
            <p className="dropzone-copy">
              {selectedFiles.length
                ? selectedFiles.map((file) => file.name).join(', ')
                : 'or choose files from your computer'}
            </p>
            <input
              accept="application/pdf,.pdf"
              aria-label="Select PDF files"
              className="file-input"
              disabled={uploading}
              multiple
              onChange={chooseFiles}
              ref={fileInput}
              type="file"
            />
            <div className="upload-actions">
              <button
                className="secondary-button"
                disabled={uploading}
                onClick={() => fileInput.current?.click()}
                type="button"
              >
                <FileText className="button-icon" />
                {selectedFiles.length ? 'Choose other PDFs' : 'Choose PDFs'}
              </button>
              {selectedFiles.length > 0 && (
                <>
                  <button className="primary-button" disabled={uploading} type="submit">
                    {uploading ? (
                      <LoaderCircle className="button-icon spin" />
                    ) : (
                      <Upload className="button-icon" />
                    )}
                    {uploading ? 'Processing...' : 'Upload and index'}
                  </button>
                  {!uploading && (
                    <button
                      aria-label="Clear selected files"
                      className="icon-action"
                      onClick={() => {
                        setSelectedFiles([])
                        setError('')
                      }}
                      type="button"
                    >
                      <X aria-hidden="true" />
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
        </form>
        {error && <p className="inline-notice" role="alert">{error}</p>}
        {notice && <p className="success-notice" role="status">{notice}</p>}
      </section>

      <div className="library-toolbar">
        <h2 className="section-title">
          All documents <span className="count-pill">{documents.length}</span>
        </h2>
        <label className="search-field">
          <Search aria-hidden="true" />
          <input
            aria-label="Search documents"
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search documents"
            value={search}
          />
        </label>
      </div>

      <section aria-label="Document list" className="surface-card document-library">
        <div className="list-header">
          <span>Document</span>
          <span>Status</span>
          <span>Chunks</span>
          <span>Added</span>
          <span>Actions</span>
        </div>
        {loading ? (
          <div className="loading-state" role="status">
            <LoaderCircle className="spin" aria-hidden="true" />
            Loading your documents...
          </div>
        ) : filteredDocuments.length ? (
          <div className="document-list">
            {filteredDocuments.map((document) => (
              <article className="document-row" key={document.id}>
                <div className="document-name">
                  <span className="document-file-icon">
                    <FileText aria-hidden="true" />
                  </span>
                  <span title={document.filename}>{document.filename}</span>
                </div>
                <span className={`status-badge status-${document.status}`}>
                  {document.status === 'ready' && <Check aria-hidden="true" />}
                  {document.status.replaceAll('_', ' ')}
                </span>
                <span className="document-chunks">{document.chunk_count}</span>
                <time className="document-date" dateTime={document.uploaded_at}>
                  {formatDate(document.uploaded_at)}
                </time>
                <div className="document-row-actions">
                  {document.status === 'indexing_failed' && (
                    <button
                      className="icon-action"
                      disabled={retryingId === document.id || deletingId === document.id}
                      onClick={() => void handleRetry(document)}
                      title="Retry indexing"
                      type="button"
                    >
                      {retryingId === document.id ? (
                        <LoaderCircle className="spin" aria-hidden="true" />
                      ) : (
                        <RefreshCw aria-hidden="true" />
                      )}
                      <span>Retry</span>
                    </button>
                  )}
                  {confirmDeleteId === document.id ? (
                    <>
                      <span className="delete-confirm-label">Remove?</span>
                      <button
                        className="icon-action danger-action"
                        disabled={deletingId === document.id}
                        onClick={() => void handleDelete(document)}
                        type="button"
                      >
                        {deletingId === document.id ? (
                          <LoaderCircle className="spin" aria-hidden="true" />
                        ) : (
                          <Trash2 aria-hidden="true" />
                        )}
                        <span>Confirm</span>
                      </button>
                      <button
                        className="icon-action"
                        disabled={deletingId === document.id}
                        onClick={() => setConfirmDeleteId('')}
                        type="button"
                      >
                        <X aria-hidden="true" />
                        <span>Cancel</span>
                      </button>
                    </>
                  ) : (
                    <button
                      className="icon-action danger-action"
                      disabled={deletingId === document.id}
                      onClick={() => setConfirmDeleteId(document.id)}
                      title={`Delete ${document.filename}`}
                      type="button"
                    >
                      <Trash2 aria-hidden="true" />
                      <span>Delete</span>
                    </button>
                  )}
                </div>
              </article>
            ))}
          </div>
        ) : (
          <EmptyState
            className="library-empty"
            description={
              documents.length
                ? 'No documents match your search. Try a different filename.'
                : 'Upload PDFs to create your local searchable library. Their indexing status and chunk count will appear here.'
            }
            icon={FileText}
            title={documents.length ? 'No matching documents' : 'Your library is empty'}
          />
        )}
      </section>
    </>
  )
}

export default Documents
