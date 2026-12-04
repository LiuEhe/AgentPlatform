export const DEFAULT_CONVERSATION_WORKSPACE = 'conversation_assistant'
export const CONVERSATION_FILE_LIMIT = 8
export const AML_CONVERSATION_WORKSPACE = 'anti_money_laundering'
export type ConversationWorkspaceId = typeof DEFAULT_CONVERSATION_WORKSPACE | 'due_diligence' | typeof AML_CONVERSATION_WORKSPACE
export type RunStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
export interface PendingSessionDeletion { session_id: string; phase: 'unconfirmed' | 'cleanup_pending' }
export interface SafeError { code: string; message: string }
export interface PdfParseSummary { page_count: number; ocr_pages: number[]; unreadable_pages: number[] }
export interface FileView { file_id: string; original_name: string; size_bytes: number; content_chars: number; created_at: string; pdf?: PdfParseSummary }
export interface AgentCallView {
  call_id: string
  agent_id: string
  agent_name: string
  invocation_id: string | null
  status: RunStatus
  output_type: 'markdown' | 'text' | 'json' | null
  output: string | null
  error: SafeError | null
}
export interface MessageView {
  message_id: string
  sequence: number
  created_at: string
  role: 'user' | 'assistant'
  content: string
  file_ids: string[]
  run_id: string | null
  model_id?: string
  agent_call: AgentCallView | null
}
export interface MessageCreate {
  client_message_id: string
  content: string
  file_ids: string[]
  model_id?: string
}
export interface RunView {
  run_id: string
  client_message_id: string
  model_id?: string
  status: RunStatus
  stage: string
  message: MessageView | null
  error: SafeError | null
}
export type RunEvent =
  | { event: 'snapshot'; run: RunView; text: string }
  | { event: 'delta'; text: string }
  | { event: 'state' | 'done'; run: RunView }
export interface SessionView extends SessionSummary {
  messages: MessageView[]
  files: FileView[]
  active_run_id: string | null
  last_sequence: number
  has_more: boolean
  next_before_sequence: number | null
  next_after_sequence: number | null
}
export interface SessionSummary { session_id: string; agent_id: string; title: string; created_at: string; updated_at: string }
export interface SessionListView { items: SessionSummary[]; next_cursor: string | null }
export const isTerminal = (status: RunStatus) => ['succeeded', 'failed', 'cancelled'].includes(status)
