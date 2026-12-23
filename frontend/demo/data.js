import questionnaire from '../../backend/app/config/private_customer_v1.json'
import recorded from './recorded/readings.json'
import template from './recorded/template.json'

export { recorded, template }
export const specs = questionnaire.fields

const images = import.meta.glob('./recorded/*.jpg', { eager: true, import: 'default' })
export const pageImage = (sample, document, page) => images[`./recorded/${sample}-${document.replace(/\.[^.]+$/, '')}-${page}.jpg`]

export const fullReading = (sample) => recorded.readings.find((r) => r.sample === sample)

// Stand-ins for the sample files: right name, size and first bytes, no content. The reading was recorded before.
const START = { pdf: [0x25, 0x50, 0x44, 0x46, 0x2d], jpg: [0xff, 0xd8, 0xff] }
export function sampleFiles(sample) {
  return fullReading(sample).files.map(({ name, size }) => {
    const bytes = new Uint8Array(size)
    bytes.set(START[name.split('.').pop()])
    return new File([bytes], name)
  })
}
