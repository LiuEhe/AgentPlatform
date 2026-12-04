import { apiRequest } from '../../shared/http/client'
import type { ReviewSubmission } from '../features/institution-review/types'

export async function submitReview(submission: ReviewSubmission, signal?: AbortSignal): Promise<string> {
  const body = new FormData()
  body.append('file', submission.file)
  body.append('review_mode', submission.mode)
  if (submission.model_id) body.append('model_id', submission.model_id)
  if (submission.mode === 'standard_document') {
    body.append('standard_file', submission.standardFile)
  }

  return apiRequest<string>('/api/v1/reviews', {
    method: 'POST', body, headers: { Accept: 'text/markdown' }, signal,
  }, 'text')
}
