import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api',
})

export function listDocuments() {
  return api.get('/documents')
}

export function uploadDocument(file) {
  const body = new FormData()
  body.append('file', file)
  return api.post('/documents', body)
}

export function retryDocumentIndex(documentId) {
  return api.post(`/documents/${encodeURIComponent(documentId)}/index`)
}

export function deleteDocument(documentId) {
  return api.delete(`/documents/${encodeURIComponent(documentId)}`)
}

export function sendChatMessage(message, chatSessionId, documentIds) {
  return api.post('/chat', {
    message,
    chat_session_id: chatSessionId,
    document_ids: documentIds,
  })
}

export function listChats() {
  return api.get('/chats')
}

export function getChat(chatSessionId) {
  return api.get(`/chats/${encodeURIComponent(chatSessionId)}`)
}

export function getApiErrorMessage(error, fallback) {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((item) => item.msg)
        .filter(Boolean)
        .join(' ')
    }
    if (error.response) {
      return `The server returned an error (${error.response.status}).`
    }
    return error.message || fallback
  }

  return error instanceof Error ? error.message : fallback
}
