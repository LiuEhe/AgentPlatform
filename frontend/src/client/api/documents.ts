import { ApiError, apiRequest } from '../../shared/http/client'

const DOCX_MEDIA_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

export async function exportMarkdownToWord(markdown: string, title: string, signal?: AbortSignal): Promise<Blob> {
  const blob = await apiRequest<Blob>('/api/v1/documents/export/docx', {
    method: 'POST', headers: { 'Content-Type': 'application/json', Accept: DOCX_MEDIA_TYPE },
    body: JSON.stringify({ markdown, title }), signal,
  }, 'blob')
  if (blob.type.split(';')[0]?.trim() !== DOCX_MEDIA_TYPE) {
    throw new ApiError({ status: 200, message: '导出服务未返回 Word 文件，请稍后重试。' })
  }
  return blob
}
