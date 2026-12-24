// Where a line stands on its page, and the same line enlarged. A box is [x0, y0, x1, y1], as shares of the page.

const percent = (share) => `${(Math.min(1, Math.max(0, share)) * 100).toFixed(2)}%`

export const markStyle = ([x0, y0, x1, y1]) => ({
  left: percent(x0 - 0.01), top: percent(y0 - 0.006), width: percent(x1 - x0 + 0.02), height: percent(y1 - y0 + 0.012),
})

// `shape` is the height of the page divided by its width. Null if there is nothing to show.
export function closeUpStyle([x0, y0, x1, y1], shape) {
  const x = Math.max(0, x0 - 0.02)
  const y = Math.max(0, y0 - 0.004)
  const w = Math.min(1 - x, x1 - x0 + 0.04)
  const h = Math.min(1 - y, y1 - y0 + 0.008)
  if (w <= 0 || h <= 0) return null
  return {
    frame: { aspectRatio: `${w / (h * shape)}` },
    image: { width: `${100 / w}%`, left: `${(-x / w) * 100}%`, transform: `translateY(${-y * 100}%)` },
  }
}
