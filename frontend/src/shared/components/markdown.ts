import DOMPurify, { type Config } from 'dompurify'
import { Marked, type Tokens } from 'marked'

type MarkdownConfig = Pick<Config, 'FORBID_ATTR' | 'FORBID_TAGS' | 'USE_PROFILES'>
const formControls = ['form', 'input', 'select', 'textarea', 'button', 'datalist', 'dialog', 'details', 'summary', 'meter', 'progress']
export const taskCheckbox = ({ checked }: Tokens.Checkbox): string => checked ? '☑ ' : '☐ '
const markdown = new Marked({ renderer: { checkbox: taskCheckbox } })

export function sanitizeMarkdownHtml(html: string, config?: MarkdownConfig) {
  return DOMPurify.sanitize(html, { ...config, FORBID_TAGS: [...formControls, ...(config?.FORBID_TAGS ?? [])] })
}

export function renderMarkdown(text: string, config?: MarkdownConfig) {
  return sanitizeMarkdownHtml(markdown.parse(text, { async: false }), config)
}
