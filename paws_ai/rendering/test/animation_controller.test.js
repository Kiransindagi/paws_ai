import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";

import {
  BEHAVIOR_ANIMATION_MAP,
  PetAnimationController,
  resolveBehaviorClip,
} from "../web/animation_controller.js";

function createClips(...names) {
  return names.map((name) => new THREE.AnimationClip(name, 1, []));
}

test("maps every behavior to an animation present in the Vuena cat", () => {
  const names = [
    "idle",
    "idle_alt",
    "walk",
    "run",
    "jump",
    "eat",
    "call",
    "sit",
    "sleep",
  ];

  for (const [behavior, clipName] of Object.entries(BEHAVIOR_ANIMATION_MAP)) {
    assert.ok(names.includes(clipName), `${behavior} maps to an available clip`);
    assert.equal(resolveBehaviorClip(behavior, names), clipName);
  }
});

test("uses a safe fallback when the preferred clip is unavailable", () => {
  assert.equal(resolveBehaviorClip("walking", ["idle"]), "idle");
  assert.equal(resolveBehaviorClip("unknown", ["idle_alt"]), "idle_alt");
  assert.equal(resolveBehaviorClip("walking", []), null);
});

test("initializes a mixer, cross-fades state changes, and does not restart a clip", () => {
  const root = new THREE.Group();
  const controller = new PetAnimationController(
    root,
    createClips("idle", "walk"),
  );

  assert.ok(controller.mixer instanceof THREE.AnimationMixer);
  assert.equal(controller.playBehavior("idle"), "idle");
  const idleAction = controller.activeAction;
  controller.update(0.2);
  assert.ok(idleAction.time > 0);

  assert.equal(controller.playBehavior("walking"), "walk");
  const walkAction = controller.activeAction;
  assert.notEqual(walkAction, idleAction);
  controller.update(0.1);
  const timeBeforeRepeatedState = walkAction.time;
  assert.equal(controller.playBehavior("walking"), "walk");
  assert.equal(controller.activeAction, walkAction);
  assert.equal(walkAction.time, timeBeforeRepeatedState);
});

test("plays jump and interaction once and disposes the mixer", () => {
  const controller = new PetAnimationController(
    new THREE.Group(),
    createClips("idle", "jump", "call"),
  );

  controller.playBehavior("jumping");
  assert.equal(controller.activeAction.loop, THREE.LoopOnce);
  assert.equal(controller.activeAction.clampWhenFinished, true);
  controller.playBehavior("interacting");
  assert.equal(controller.activeClipName, "call");
  assert.equal(controller.activeAction.loop, THREE.LoopOnce);

  controller.dispose();
  assert.equal(controller.disposed, true);
  assert.equal(controller.activeAction, null);
  assert.equal(controller.playBehavior("idle"), null);
});
