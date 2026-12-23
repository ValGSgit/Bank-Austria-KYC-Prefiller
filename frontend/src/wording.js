// How a case is put into words. Nothing here changes a case.

const DOC_LABEL = { passport: 'Passport', meldezettel: 'Meldezettel', payslip: 'Payslip' }
export const STATUS_LABEL = { auto: 'Auto-filled', flagged: 'Check', missing: 'To fill', edited: 'Edited', checked: 'Checked' }

export const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

// Where the service read a field, also after staff changed the value.
export const readFrom = (field) => field?.suggestion?.source

// Two documents of one type (say, two passports) are told apart by file name.
export function docLabel(documents, doc) {
  const same = documents.filter((d) => d.doc_type === doc.doc_type).length
  return same > 1 || !DOC_LABEL[doc.doc_type] ? doc.name || doc.document : DOC_LABEL[doc.doc_type]
}

export function originText(documents, field) {
  const read = field.suggestion && ` · the service read “${field.suggestion.value}”`
  if (field.method === 'staff') return `Entered by staff${read || ''}`
  if (!field.source) return read ? `Cleared by staff${read}` : 'Not in the documents'
  return `From ${docLabel(documents, field.source)} · page ${field.source.page}, line ${field.source.line}`
}

export function actionText(entry, label) {
  switch (entry.action) {
    case 'uploaded': return `uploaded ${entry.new}.`
    case 'extracted': return `${entry.new}.`
    case 'edited': return entry.new ? `edited ${label}: ${entry.new}` : `cleared ${label}`
    case 'checked': return `confirmed ${label}.`
    case 'approved': return 'approved the case.'
    case 'exported': return `exported the case (${entry.new}).`
    default: return entry.action
  }
}
