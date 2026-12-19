export function getCameraFitDistance(size, verticalFovDegrees, aspect) {
  const halfFovRadians = (verticalFovDegrees * Math.PI) / 360;
  const tangent = Math.tan(halfFovRadians);
  const safeAspect = Math.max(aspect, 0.01);
  const verticalDistance = size.y / (2 * tangent);
  const horizontalDistance = size.x / (2 * tangent * safeAspect);
  const depthDistance = size.z / 2 + 0.15;

  return Math.max(verticalDistance, horizontalDistance, depthDistance) * 1.9;
}
