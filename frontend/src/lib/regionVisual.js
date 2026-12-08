export function clampNumber(value, min, max) {
  return Math.min(max, Math.max(min, value))
}

function roundSvgValue(value) {
  return Number(value.toFixed(2))
}

function svgPoint(x, y) {
  return `${roundSvgValue(x)},${roundSvgValue(y)}`
}

export function normalizeContourPoints(contour) {
  if (!Array.isArray(contour)) {
    return []
  }

  return contour
    .map((point) => {
      const x = Number(point?.xPercent)
      const y = Number(point?.yPercent)
      if (!Number.isFinite(x) || !Number.isFinite(y)) {
        return null
      }
      return {
        x: clampNumber(x, 0, 100),
        y: clampNumber(y, 0, 100),
      }
    })
    .filter(Boolean)
}

function buildSmoothClosedPath(points) {
  if (!points.length) {
    return ''
  }
  if (points.length < 3) {
    return `M ${points.map((point) => svgPoint(point.x, point.y)).join(' L ')} Z`
  }

  const closedPoints = points[0].x === points[points.length - 1].x && points[0].y === points[points.length - 1].y
    ? points.slice(0, -1)
    : points

  if (closedPoints.length < 3) {
    return `M ${closedPoints.map((point) => svgPoint(point.x, point.y)).join(' L ')} Z`
  }

  const midPoint = (first, second) => ({
    x: (first.x + second.x) / 2,
    y: (first.y + second.y) / 2,
  })

  const firstMid = midPoint(closedPoints[0], closedPoints[1])
  const commands = [`M ${svgPoint(firstMid.x, firstMid.y)}`]

  for (let index = 0; index < closedPoints.length; index += 1) {
    const current = closedPoints[index]
    const next = closedPoints[(index + 1) % closedPoints.length]
    const nextMid = midPoint(current, next)
    commands.push(`Q ${svgPoint(current.x, current.y)} ${svgPoint(nextMid.x, nextMid.y)}`)
  }

  commands.push('Z')
  return commands.join(' ')
}

function buildEllipsePath(left, top, width, height) {
  const right = left + width
  const bottom = top + height
  const centerX = left + (width / 2)
  const centerY = top + (height / 2)
  const controlX = width * 0.55
  const controlY = height * 0.55

  return [
    `M ${svgPoint(centerX, top)}`,
    `C ${svgPoint(centerX + controlX, top)} ${svgPoint(right, centerY - controlY)} ${svgPoint(right, centerY)}`,
    `C ${svgPoint(right, centerY + controlY)} ${svgPoint(centerX + controlX, bottom)} ${svgPoint(centerX, bottom)}`,
    `C ${svgPoint(centerX - controlX, bottom)} ${svgPoint(left, centerY + controlY)} ${svgPoint(left, centerY)}`,
    `C ${svgPoint(left, centerY - controlY)} ${svgPoint(centerX - controlX, top)} ${svgPoint(centerX, top)}`,
    'Z',
  ].join(' ')
}

function buildPillPath(left, top, width, height) {
  const right = left + width
  const bottom = top + height
  const radius = Math.min(width, height) / 2

  return [
    `M ${svgPoint(left + radius, top)}`,
    `L ${svgPoint(right - radius, top)}`,
    `Q ${svgPoint(right, top)} ${svgPoint(right, top + radius)}`,
    `L ${svgPoint(right, bottom - radius)}`,
    `Q ${svgPoint(right, bottom)} ${svgPoint(right - radius, bottom)}`,
    `L ${svgPoint(left + radius, bottom)}`,
    `Q ${svgPoint(left, bottom)} ${svgPoint(left, bottom - radius)}`,
    `L ${svgPoint(left, top + radius)}`,
    `Q ${svgPoint(left, top)} ${svgPoint(left + radius, top)}`,
    'Z',
  ].join(' ')
}

function buildBlobPath(left, top, width, height, variant = 0) {
  const right = left + width
  const bottom = top + height
  const centerX = left + (width / 2)
  const centerY = top + (height / 2)
  const wobbleX = width * (0.07 + ((variant % 3) * 0.015))
  const wobbleY = height * (0.08 + ((variant % 2) * 0.02))

  return [
    `M ${svgPoint(centerX, top + (height * 0.05))}`,
    `C ${svgPoint(right - (width * 0.12), top - wobbleY)} ${svgPoint(right + wobbleX, top + (height * 0.2))} ${svgPoint(right - (width * 0.04), centerY - (height * 0.08))}`,
    `C ${svgPoint(right + wobbleX, centerY + (height * 0.1))} ${svgPoint(right - (width * 0.08), bottom + wobbleY)} ${svgPoint(centerX + (width * 0.08), bottom - (height * 0.04))}`,
    `C ${svgPoint(centerX - (width * 0.12), bottom + wobbleY)} ${svgPoint(left - wobbleX, bottom - (height * 0.12))} ${svgPoint(left + (width * 0.08), centerY + (height * 0.12))}`,
    `C ${svgPoint(left - wobbleX, centerY - (height * 0.1))} ${svgPoint(left + (width * 0.1), top - wobbleY)} ${svgPoint(centerX, top + (height * 0.05))}`,
    'Z',
  ].join(' ')
}

function insetBounds(left, top, width, height, insetRatio = 0.12) {
  const insetX = width * insetRatio
  const insetY = height * insetRatio
  return {
    left: left + insetX,
    top: top + insetY,
    width: Math.max(width - (insetX * 2), width * 0.4),
    height: Math.max(height - (insetY * 2), height * 0.4),
  }
}

function buildRegionPath(shape, left, top, width, height, variant = 0) {
  if (shape === 'ellipse') {
    return buildEllipsePath(left, top, width, height)
  }
  if (shape === 'pill') {
    return buildPillPath(left, top, width, height)
  }
  return buildBlobPath(left, top, width, height, variant)
}

export function buildRegionVisual(region, index) {
  const left = clampNumber(region.boundingBox.leftPercent, 1, 92)
  const top = clampNumber(region.boundingBox.topPercent, 1, 92)
  const width = clampNumber(region.boundingBox.widthPercent, 6, 42)
  const height = clampNumber(region.boundingBox.heightPercent, 6, 42)
  const centerX = left + (width / 2)
  const centerY = top + (height / 2)
  const innerBounds = insetBounds(left, top, width, height, 0.16)
  const shape = typeof region.shape === 'string' ? region.shape.toLowerCase() : 'blob'
  const preferRight = centerX <= 58
  const labelWidth = clampNumber(16 + Math.max(region.annotationTitle?.length || 0, `${region.colorName}${region.label}`.length) * 0.7, 18, 26)
  const labelHeight = 10.5
  const labelX = clampNumber(
    preferRight ? left + width + 4.5 : left - labelWidth - 4.5,
    2.5,
    100 - labelWidth - 2.5,
  )
  const labelY = clampNumber(centerY - (labelHeight / 2) + ((index % 3) - 1) * 2.2, 4, 100 - labelHeight - 3)
  const calloutEdgeX = preferRight ? labelX : labelX + labelWidth
  const calloutAnchorX = preferRight ? left + width - 0.3 : left + 0.3
  const calloutAnchorY = clampNumber(centerY, 4, 96)
  const bendX = preferRight ? calloutAnchorX + 3.4 : calloutAnchorX - 3.4
  const bendY = clampNumber(calloutAnchorY + ((index % 2 === 0) ? -2 : 2), 4, 96)
  const contour = normalizeContourPoints(region.contour)
  const hasContour = contour.length >= 4
  const outerPath = contour.length >= 4
    ? buildSmoothClosedPath(contour)
    : buildRegionPath(shape, left, top, width, height, index)
  const innerContour = contour.length >= 4
    ? contour.map((point) => ({
      x: centerX + ((point.x - centerX) * 0.84),
      y: centerY + ((point.y - centerY) * 0.84),
    }))
    : []

  return {
    centerX,
    centerY,
    outerPath,
    innerPath: innerContour.length >= 4
      ? buildSmoothClosedPath(innerContour)
      : buildRegionPath(shape, innerBounds.left, innerBounds.top, innerBounds.width, innerBounds.height, index + 1),
    rotationDegrees: hasContour ? 0 : (Number.isFinite(Number(region.rotationDegrees)) ? Number(region.rotationDegrees) : 0),
    label: {
      x: labelX,
      y: labelY,
      width: labelWidth,
      height: labelHeight,
      linePoints: [
        svgPoint(calloutAnchorX, calloutAnchorY),
        svgPoint(bendX, bendY),
        svgPoint(calloutEdgeX, labelY + (labelHeight / 2)),
      ].join(' '),
      title: `${region.colorName}${region.label}`,
      subtitle: region.annotationTitle || region.location || '高亮标注',
    },
  }
}
