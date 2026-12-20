import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { getCameraFitDistance } from "./camera_framing.js";
import { PetAnimationController } from "./animation_controller.js";

const viewport = document.getElementById("viewport");
const status = document.getElementById("status");
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(32, 1, 0.01, 100);
window.pawsModelStatus = "loading";
let renderer;
try {
  renderer = new THREE.WebGLRenderer({
    alpha: true,
    antialias: true,
    powerPreference: "low-power",
  });
} catch (error) {
  const message = error instanceof Error ? error.message : String(error);
  window.pawsModelStatus = `error:WebGL initialization failed: ${message}`;
  status.textContent = "WebGL renderer unavailable";
  console.error("Could not initialize the PAWS AI WebGL renderer:", error);
  throw error;
}

renderer.setClearColor(0x000000, 0);
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.0;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFShadowMap;
viewport.appendChild(renderer.domElement);

scene.add(new THREE.HemisphereLight(0xfff2df, 0x4c566d, 1.0));

const keyLight = new THREE.DirectionalLight(0xffe3c2, 2.0);
keyLight.position.set(3, 5, 4);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(512, 512);
keyLight.shadow.camera.left = -2.5;
keyLight.shadow.camera.right = 2.5;
keyLight.shadow.camera.top = 2.5;
keyLight.shadow.camera.bottom = -2.5;
keyLight.shadow.bias = -0.0004;
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0x9bbdff, 0.6);
fillLight.position.set(-3, 2, -3);
scene.add(fillLight);

const modelRoot = new THREE.Group();
scene.add(modelRoot);
const bodyPivot = new THREE.Group();
modelRoot.add(bodyPivot);

const shadow = new THREE.Mesh(
  new THREE.PlaneGeometry(1.8, 1.8),
  new THREE.ShadowMaterial({ opacity: 0.2 }),
);
shadow.rotation.x = -Math.PI / 2;
shadow.receiveShadow = true;
scene.add(shadow);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enablePan = false;
controls.enableDamping = false;
controls.mouseButtons.LEFT = THREE.MOUSE.PAN;
controls.mouseButtons.RIGHT = THREE.MOUSE.ROTATE;
controls.addEventListener("change", render);

let modelLoaded = false;
let framePending = false;
let animationEnabled = false;
let animationFrameId = null;
let lastAnimationFrame = null;
let modelLoadStarted = false;
let modelLoadCount = 0;
let rendererShutdown = false;
let modelBoundsSize = null;
let motionPhase = 0;
let currentBehavior = "idle";
let transitionKind = "";
let transitionElapsed = 0;
let petAnimationController = null;
const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
let prefersReducedMotion = reducedMotionQuery.matches;
const cursorLook = { current: 0, target: 0 };

const bodyMotion = {
  positionX: 0,
  positionY: 0,
  rotationX: 0,
  rotationY: 0,
  rotationZ: 0,
};

function renderFrame() {
  renderer.render(scene, camera);
  window.pawsRenderCount = (window.pawsRenderCount || 0) + 1;
}

function render() {
  if (!modelLoaded || animationEnabled || framePending) {
    return;
  }
  framePending = true;
  requestAnimationFrame(() => {
    framePending = false;
    renderFrame();
  });
}

function updateBodyMotion(deltaSeconds) {
  motionPhase += deltaSeconds;
  const amount = prefersReducedMotion ? 0.25 : 1;
  const easing = 1 - Math.exp(-deltaSeconds * 5.5);
  const walking = currentBehavior === "walking";
  const sleeping = currentBehavior === "sleeping";
  let transitionTilt = 0;

  if (transitionKind) {
    transitionElapsed += deltaSeconds;
    const duration = transitionKind === "anticipate" ? 0.3 : 0.38;
    const progress = Math.min(transitionElapsed / duration, 1);
    if (transitionKind === "anticipate") {
      transitionTilt =
        Math.sin(progress * Math.PI * 2) *
        Math.sin(progress * Math.PI) *
        0.035 *
        amount;
    } else {
      transitionTilt = Math.sin(progress * Math.PI) * 0.012 * amount;
    }
    if (progress >= 1) {
      transitionKind = "";
    }
  }

  const breath = Math.sin(motionPhase * (sleeping ? 0.72 : 1.35)) * 0.004 * amount;
  const bob = walking
    ? Math.abs(Math.sin(motionPhase * 7.5)) * 0.012 * amount
    : 0;
  const targetPositionX =
    Math.sin(motionPhase * (walking ? 3.8 : 0.62)) *
    (walking ? 0.006 : 0.009) *
    amount;
  const targetPositionY = breath + bob;
  const targetRotationX =
    transitionTilt + (walking ? -0.012 * amount : 0);
  const targetRotationY =
    currentBehavior === "curious"
      ? Math.sin(motionPhase * 1.4) * 0.025 * amount
      : Math.sin(motionPhase * 0.72) * 0.014 * amount;
  const targetRotationZ =
    (walking ? Math.sin(motionPhase * 3.8) * 0.01 : Math.sin(motionPhase * 0.58) * 0.008) *
      amount;

  bodyMotion.positionX += (targetPositionX - bodyMotion.positionX) * easing;
  bodyMotion.positionY += (targetPositionY - bodyMotion.positionY) * easing;
  bodyMotion.rotationX += (targetRotationX - bodyMotion.rotationX) * easing;
  bodyMotion.rotationY += (targetRotationY - bodyMotion.rotationY) * easing;
  bodyMotion.rotationZ += (targetRotationZ - bodyMotion.rotationZ) * easing;
  cursorLook.current += (cursorLook.target - cursorLook.current) * easing;

  bodyPivot.position.set(bodyMotion.positionX, bodyMotion.positionY, 0);
  bodyPivot.rotation.set(
    bodyMotion.rotationX,
    bodyMotion.rotationY,
    bodyMotion.rotationZ,
  );
  bodyPivot.scale.set(1, 1 + breath * 0.5, 1);
  modelRoot.rotation.y = cursorLook.current * 0.16;
}

function animate(timestamp) {
  animationFrameId = null;
  if (!animationEnabled || !modelLoaded || document.hidden) {
    return;
  }

  if (lastAnimationFrame === null) {
    lastAnimationFrame = timestamp;
    renderFrame();
  } else {
    const elapsed = (timestamp - lastAnimationFrame) / 1000;
    if (elapsed >= 1 / 24) {
      const deltaSeconds = Math.min(elapsed, 0.05);
      lastAnimationFrame = timestamp;
      petAnimationController?.update(deltaSeconds);
      updateBodyMotion(deltaSeconds);
      renderFrame();
      window.pawsAnimationFrameCount =
        (window.pawsAnimationFrameCount || 0) + 1;
    }
  }

  animationFrameId = requestAnimationFrame(animate);
}

function updateAnimationLoop() {
  if (!animationEnabled || !modelLoaded || document.hidden) {
    if (animationFrameId !== null) {
      cancelAnimationFrame(animationFrameId);
      animationFrameId = null;
    }
    lastAnimationFrame = null;
    return;
  }
  if (animationFrameId === null) {
    lastAnimationFrame = null;
    animationFrameId = requestAnimationFrame(animate);
  }
}

window.setPetAnimationEnabled = (enabled) => {
  if (rendererShutdown) {
    return;
  }
  animationEnabled = Boolean(enabled);
  updateAnimationLoop();
  if (!animationEnabled) {
    render();
  }
};

window.addEventListener("pagehide", () => {
  shutdownRenderer();
});
document.addEventListener("visibilitychange", updateAnimationLoop);
reducedMotionQuery.addEventListener("change", (event) => {
  prefersReducedMotion = event.matches;
});

function resize() {
  const width = Math.max(1, viewport.clientWidth);
  const height = Math.max(1, viewport.clientHeight);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height, false);
  if (modelBoundsSize) {
    fitCamera(modelBoundsSize);
  }
  render();
}

function fitCamera(size) {
  const distance = getCameraFitDistance(size, camera.fov, camera.aspect);
  camera.position.set(0, 0.05, distance);
  camera.near = Math.max(0.01, distance / 100);
  camera.far = distance * 50;
  camera.updateProjectionMatrix();
  controls.target.set(0, 0, 0);
  controls.minDistance = distance * 0.9;
  controls.maxDistance = distance * 3;
  controls.update();
}

window.addEventListener("resize", resize);
new ResizeObserver(resize).observe(viewport);
resize();

window.setPetPose = ([
  offsetX,
  offsetY,
  rotationDegrees,
  behavior = "idle",
  lookX = 0,
]) => {
  if (behavior !== currentBehavior) {
    if (behavior === "walking" && currentBehavior !== "walking") {
      transitionKind = "anticipate";
      transitionElapsed = 0;
    } else if (currentBehavior === "walking" && behavior !== "walking") {
      transitionKind = "settle";
      transitionElapsed = 0;
    } else {
      transitionKind = "";
    }
    currentBehavior = behavior;
    petAnimationController?.playBehavior(currentBehavior);
  }
  cursorLook.target = THREE.MathUtils.clamp(lookX, -1, 1);
  modelRoot.position.x = offsetX * 0.009;
  modelRoot.position.y = -offsetY * 0.009;
  modelRoot.rotation.z = THREE.MathUtils.degToRad(-rotationDegrees);
  render();
};

function shutdownRenderer() {
  if (rendererShutdown) {
    return;
  }
  rendererShutdown = true;
  animationEnabled = false;
  updateAnimationLoop();
  petAnimationController?.dispose();
  petAnimationController = null;
  modelLoaded = false;
  modelBoundsSize = null;
  renderer.dispose();
  renderer.domElement.remove();
}

window.pawsShutdown = shutdownRenderer;

function loadPetModel() {
  if (modelLoadStarted || rendererShutdown) {
    return;
  }
  modelLoadStarted = true;
  modelLoadCount += 1;

  new GLTFLoader().load(
    "/pet.glb",
    (gltf) => {
      if (rendererShutdown) {
        return;
      }
      const bounds = new THREE.Box3().setFromObject(gltf.scene);
      if (bounds.isEmpty()) {
        window.pawsModelStatus = "error:The GLB contains no visible geometry.";
        status.textContent = "3D model has no visible geometry";
        return;
      }

      const size = bounds.getSize(new THREE.Vector3());
      const center = bounds.getCenter(new THREE.Vector3());
      const largestDimension = Math.max(size.x, size.y, size.z);
      const scale = 1.65 / largestDimension;
      gltf.scene.scale.setScalar(scale);
      gltf.scene.position.set(
        -center.x * scale,
        -center.y * scale,
        -center.z * scale,
      );
      let lod0MeshCount = 0;
      let lod1MeshCount = 0;
      gltf.scene.traverse((object) => {
        if (object.isMesh) {
          if (/LOD0/i.test(object.name)) {
            lod0MeshCount += 1;
          }
          if (/LOD1/i.test(object.name)) {
            lod1MeshCount += 1;
          }
        }
      });
      const useLod1 = lod0MeshCount > 0 && lod1MeshCount > 0;
      gltf.scene.traverse((object) => {
        if (object.isMesh) {
          object.castShadow = true;
          object.receiveShadow = true;
          if (useLod1) {
            object.visible = /LOD1/i.test(object.name);
          }
        }
      });
      bodyPivot.add(gltf.scene);
      petAnimationController = new PetAnimationController(
        gltf.scene,
        gltf.animations,
      );
      petAnimationController.playBehavior(currentBehavior);

      const groundY = (bounds.min.y - center.y) * scale - 0.015;
      shadow.position.y = groundY;

      modelBoundsSize = size.clone().multiplyScalar(scale);
      fitCamera(modelBoundsSize);

      modelLoaded = true;
      window.pawsModelStatus = "loaded";
      let meshCount = 0;
      let nodeCount = 0;
      let materialCount = 0;
      let texturedMaterialCount = 0;
      let skinnedMeshCount = 0;
      const bones = new Set();
      let visibleMeshCount = 0;
      const colorTextureSpaces = new Set();
      gltf.scene.traverse((object) => {
        nodeCount += 1;
        if (object.isMesh) {
          meshCount += 1;
          if (object.visible) {
            visibleMeshCount += 1;
          }
          if (object.isSkinnedMesh) {
            skinnedMeshCount += 1;
            for (const bone of object.skeleton.bones) {
              bones.add(bone);
            }
          }
          const materials = Array.isArray(object.material)
            ? object.material
            : [object.material];
          for (const material of materials) {
            materialCount += 1;
            if (material.map) {
              texturedMaterialCount += 1;
              colorTextureSpaces.add(material.map.colorSpace);
            }
          }
        }
      });
      window.pawsModelInfo = {
        meshCount,
        visibleMeshCount,
        nodeCount,
        materialCount,
        texturedMaterialCount,
        colorTextureSpaces: Array.from(colorTextureSpaces),
        skinnedMeshCount,
        boneCount: bones.size,
        animationCount: gltf.animations.length,
        animationNames: gltf.animations.map((clip) => clip.name),
        dimensions: [size.x, size.y, size.z],
        activeLod: useLod1 ? "LOD1" : lod0MeshCount > 0 ? "LOD0" : "default",
        modelLoadCount,
      };
      status.textContent = "";
      if (animationEnabled) {
        updateAnimationLoop();
      } else {
        render();
      }
    },
    undefined,
    (error) => {
      const message = error instanceof Error ? error.message : String(error);
      window.pawsModelStatus = `error:${message}`;
      status.textContent = "Could not load 3D model";
      console.error("Could not load the PAWS AI GLB:", error);
    },
  );
}

loadPetModel();
