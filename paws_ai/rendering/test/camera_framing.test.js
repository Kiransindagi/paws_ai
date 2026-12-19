import assert from "node:assert/strict";
import test from "node:test";

import { getCameraFitDistance } from "../web/camera_framing.js";

test("keeps the model inside portrait and landscape viewports", () => {
  const size = { x: 2, y: 1, z: 0.5 };
  const fovDegrees = 32;
  const portraitAspect = 0.5;
  const landscapeAspect = 1.5;
  const portraitDistance = getCameraFitDistance(
    size,
    fovDegrees,
    portraitAspect,
  );
  const landscapeDistance = getCameraFitDistance(
    size,
    fovDegrees,
    landscapeAspect,
  );
  const zoomedInDistance = portraitDistance * 0.9;
  const visibleHeight =
    2 * zoomedInDistance * Math.tan((fovDegrees * Math.PI) / 360);

  assert.ok(visibleHeight >= size.y);
  assert.ok(visibleHeight * portraitAspect >= size.x);
  assert.ok(portraitDistance > landscapeDistance);
});
