import * as THREE from "three";

export const BEHAVIOR_ANIMATION_MAP = Object.freeze({
  idle: "idle",
  walking: "walk",
  jumping: "jump",
  thinking: "idle_alt",
  curious: "idle_alt",
  looking: "idle_alt",
  sitting: "sit",
  eating: "eat",
  interacting: "call",
  sleeping: "sleep",
  excited: "run",
  working: "sit",
});

const FALLBACK_CLIPS = ["idle", "idle_alt", "sit", "walk"];
const ONE_SHOT_CLIPS = new Set(["jump", "call"]);

export function resolveBehaviorClip(behavior, availableClipNames) {
  const available = new Set(availableClipNames);
  const requested = BEHAVIOR_ANIMATION_MAP[behavior] ?? "idle";
  return [requested, ...FALLBACK_CLIPS].find((name) => available.has(name)) ?? null;
}

export class PetAnimationController {
  constructor(root, clips, fadeSeconds = 0.25) {
    this.root = root;
    this.mixer = new THREE.AnimationMixer(root);
    this.clips = new Map(clips.map((clip) => [clip.name, clip]));
    this.fadeSeconds = fadeSeconds;
    this.activeAction = null;
    this.activeClipName = null;
    this.disposed = false;
  }

  playBehavior(behavior) {
    if (this.disposed) {
      return null;
    }

    const clipName = resolveBehaviorClip(behavior, this.clips.keys());
    if (!clipName || clipName === this.activeClipName) {
      return clipName;
    }

    const nextAction = this.mixer.clipAction(this.clips.get(clipName));
    const oneShot = ONE_SHOT_CLIPS.has(clipName);
    nextAction.reset();
    nextAction.enabled = true;
    nextAction.clampWhenFinished = oneShot;
    nextAction.setLoop(
      oneShot ? THREE.LoopOnce : THREE.LoopRepeat,
      oneShot ? 1 : Infinity,
    );
    nextAction.setEffectiveWeight(1);
    nextAction.play();
    if (this.activeAction) {
      nextAction.crossFadeFrom(this.activeAction, this.fadeSeconds, false);
    }

    this.activeAction = nextAction;
    this.activeClipName = clipName;
    return clipName;
  }

  update(deltaSeconds) {
    if (!this.disposed) {
      this.mixer.update(deltaSeconds);
    }
  }

  dispose() {
    if (this.disposed) {
      return;
    }
    this.mixer.stopAllAction();
    this.mixer.uncacheRoot(this.root);
    this.activeAction = null;
    this.activeClipName = null;
    this.disposed = true;
  }
}
