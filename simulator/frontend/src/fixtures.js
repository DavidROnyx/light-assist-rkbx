import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";

const BAR_LAMP_X = [-0.45, -0.27, -0.09, 0.09, 0.27, 0.45];
const MAX_PAN_SPEED = 540;
const MAX_TILT_SPEED = 270;

export function createFixtures(scene, placements = [], definitions = []) {
  const fixtures = new Map();
  const placementById = new Map(placements.map((item) => [item.fixture_id, item]));
  definitions.forEach((definition) => {
    const id = definition.fixture_id;
    const fixture = createFixture(definition.fixture_type);
    fixture.id = id;
    fixture.type = definition.fixture_type;
    fixture.definition = definition;
    fixture.root.userData.fixtureId = id;
    applyPlacement(fixture, placementById.get(id));
    scene.add(fixture.root);
    fixtures.set(id, fixture);
  });
  placements
    .filter((placement) => placement.fixture_id.startsWith("truss-"))
    .forEach((placement) => addTrussFixture(scene, fixtures, placement));
  placements
    .filter((placement) => placement.fixture_id.startsWith("dj-stand-"))
    .forEach((placement) => addDjStandFixture(scene, fixtures, placement));
  return fixtures;
}

export function projectFrame(frame, definitions = []) {
  if (!frame) return frame;
  const sources = new Map(frame.fixtures.map((state) => [state.fixture_id, state]));
  return {
    ...frame,
    fixtures: definitions.map((definition) => {
      const source = sources.get(definition.fixture_id)
        || sources.get(definition.source_fixture_id);
      return {
        ...(source || inactiveFixtureState(definition)),
        fixture_id: definition.fixture_id,
        source_fixture_id: definition.source_fixture_id,
        fixture_type: definition.fixture_type,
        colour_rgb: [...(source?.colour_rgb || [0, 0, 0])],
      };
    }),
  };
}

function inactiveFixtureState(definition) {
  return {
    fixture_id: definition.source_fixture_id,
    fixture_type: definition.fixture_type,
    dimmer: 0,
    colour_rgb: [0, 0, 0],
    pan: 127,
    tilt: 127,
    strobe_hz: 0,
    gobo_index: 0,
    prism_enabled: false,
    rotate_speed: 0,
    active: false,
  };
}

export function addTrussFixture(scene, fixtures, placement) {
  if (fixtures.has(placement.fixture_id)) return fixtures.get(placement.fixture_id);
  const fixture = createTruss();
  fixture.id = placement.fixture_id;
  fixture.root.userData.fixtureId = placement.fixture_id;
  applyPlacement(fixture, placement);
  scene.add(fixture.root);
  fixtures.set(placement.fixture_id, fixture);
  return fixture;
}

export function removeTrussFixture(fixtures, fixtureId) {
  const fixture = fixtures.get(fixtureId);
  if (!fixture || fixture.type !== "truss") return;
  const geometries = new Set();
  const materials = new Set();
  fixture.root.traverse((object) => {
    if (object.geometry) geometries.add(object.geometry);
    if (Array.isArray(object.material)) {
      object.material.forEach((material) => materials.add(material));
    } else if (object.material) {
      materials.add(object.material);
    }
  });
  fixture.root.removeFromParent();
  geometries.forEach((geometry) => geometry.dispose());
  materials.forEach((material) => material.dispose());
  fixtures.delete(fixtureId);
}

export function addDjStandFixture(scene, fixtures, placement) {
  if (fixtures.has(placement.fixture_id)) return fixtures.get(placement.fixture_id);
  const fixture = createDjStand();
  fixture.id = placement.fixture_id;
  fixture.root.userData.fixtureId = placement.fixture_id;
  applyPlacement(fixture, placement);
  scene.add(fixture.root);
  fixtures.set(placement.fixture_id, fixture);
  return fixture;
}

export function removeDjStandFixture(fixtures, fixtureId) {
  const fixture = fixtures.get(fixtureId);
  if (!fixture || fixture.type !== "dj_stand") return;
  removeFixture(fixtures, fixtureId);
}

export function removeFixture(fixtures, fixtureId) {
  const fixture = fixtures.get(fixtureId);
  if (!fixture) return;
  fixture.rayImpacts?.forEach((impact) => {
    impact.material?.dispose();
    impact.removeFromParent();
  });
  fixture.rayImpacts = [];
  const geometries = new Set();
  const materials = new Set();
  fixture.root.traverse((object) => {
    if (object.geometry) geometries.add(object.geometry);
    if (Array.isArray(object.material)) {
      object.material.forEach((material) => materials.add(material));
    } else if (object.material) materials.add(object.material);
  });
  fixture.root.removeFromParent();
  geometries.forEach((geometry) => geometry.dispose());
  materials.forEach((material) => material.dispose());
  fixtures.delete(fixtureId);
}

export function updateFixtures(fixtures, states) {
  for (const state of states) {
    const fixture = fixtures.get(state.fixture_id);
    if (!fixture) continue;
    fixture.state = state;
    applyLightState(fixture, state);
    if (state.fixture_type === "moving_head" && !fixture.manualPanTilt) {
      applyMovingHeadTarget(fixture, state);
    }
  }
}

export function updateFixtureMechanics(fixtures, elapsedSeconds) {
  const delta = Math.min(Math.max(elapsedSeconds, 0), 0.1);
  for (const fixture of fixtures.values()) {
    if (fixture.type === "mirrorball") {
      if (fixture.state?.active && fixture.state.dimmer > 0) {
        fixture.mirrorRotor.rotation.y += THREE.MathUtils.degToRad(
          fixture.rotationSpeed * delta,
        );
      }
      fixture.rayMaterials.forEach((material) => {
        material.resolution.set(window.innerWidth, window.innerHeight);
      });
      continue;
    }
    if (fixture.type !== "moving_head") continue;
    fixture.currentPan = moveTowards(
      fixture.currentPan,
      fixture.targetPan,
      MAX_PAN_SPEED * delta,
    );
    fixture.currentTilt = moveTowards(
      fixture.currentTilt,
      fixture.targetTilt,
      MAX_TILT_SPEED * delta,
    );
    fixture.pan.rotation.y = THREE.MathUtils.degToRad(fixture.currentPan);
    fixture.head.rotation.x = THREE.MathUtils.degToRad(fixture.currentTilt);
  }
}

export function updateFixtureEditMode(fixtures, enabled, selectedFixtureId) {
  for (const [fixtureId, fixture] of fixtures) {
    if (fixture.type === "truss" || fixture.type === "dj_stand") continue;
    if (fixture.type === "moving_head" && (!enabled || fixtureId !== selectedFixtureId)) {
      fixture.manualPanTilt = undefined;
    }
    if (!enabled) {
      if (fixture.state) applyLightState(fixture, fixture.state);
      continue;
    }
    const selected = fixtureId === selectedFixtureId;
    const colour = new THREE.Color(selected ? 0xffffff : 0x8993a3);
    fixture.lights.forEach((light) => {
      light.color.copy(colour);
      light.intensity = selected
        ? fixture.type === "moving_head" ? 110 : 35
        : 5;
    });
    fixture.emitterMaterial.color.copy(colour);
    fixture.emitterMaterial.emissive.copy(colour);
    fixture.emitterMaterial.emissiveIntensity = selected ? 2 : 0.35;
    fixture.rayMaterials.forEach((material) => {
      material.color.copy(colour);
      material.opacity = (selected ? 0.75 : 0.1)
        * fixture.beamDensity / 50;
    });
  }
}

function applyLightState(fixture, state) {
    const colour = new THREE.Color().setRGB(
      ...state.colour_rgb.map((channel) => channel / 255),
      THREE.SRGBColorSpace,
    );
    fixture.lights.forEach((light) => {
      light.color.copy(colour);
      light.intensity = state.dimmer
        * (fixture.type === "moving_head" ? 110 : 35);
    });
    fixture.emitterMaterial.color.copy(colour);
    fixture.emitterMaterial.emissive.copy(colour);
    fixture.emitterMaterial.emissiveIntensity = state.dimmer * 2;
    fixture.rayMaterials.forEach((material) => {
      material.color.copy(colour);
      material.opacity = state.active
        ? state.dimmer
          * 0.9
          * fixture.beamDensity / 50
        : 0;
    });
}

export function applyPlacement(fixture, placement) {
  if (!placement) return;
  fixture.placement = placement;
  fixture.root.visible = !placement.hidden;
  fixture.root.position.set(
    placement.position.x,
    placement.position.y,
    placement.position.z,
  );
  setRotation(
    fixture.mounting,
    placement.mounting_rotation,
    placement.mounting_rotation_order ?? "XYZ",
  );
  setRotation(fixture.beamOrientation, placement.beam_orientation);
  if (fixture.type === "truss") {
    fixture.beamLength = placement.beam_length ?? 3;
    rebuildTruss(fixture);
    return;
  }
  if (fixture.type === "dj_stand") return;
  const rayGeometryChanged = fixture.rayCount !== (placement.ray_count ?? 24)
    || fixture.beamLength !== (placement.beam_length ?? 9)
    || fixture.beamDensity !== (placement.beam_density ?? 50);
  fixture.beamAngle = placement.beam_angle ?? 14;
  fixture.beamLength = placement.beam_length ?? 9;
  fixture.beamDensity = placement.beam_density ?? 50;
  fixture.strobeIntensity = placement.strobe_intensity ?? 50;
  fixture.rayCount = placement.ray_count ?? 24;
  fixture.rayThickness = placement.ray_thickness ?? 2;
  fixture.rotationSpeed = placement.rotation_speed ?? 30;
  fixture.panCenter = placement.pan_center ?? 127;
  fixture.panMax = placement.pan_max ?? 540;
  fixture.tiltCenter = placement.tilt_center ?? 127;
  fixture.tiltMax = placement.tilt_max ?? 180;
  fixture.panLimitMin = placement.pan_limit_min ?? 0;
  fixture.panLimitMax = placement.pan_limit_max ?? 255;
  fixture.tiltLimitMin = placement.tilt_limit_min ?? 0;
  fixture.tiltLimitMax = placement.tilt_limit_max ?? 255;
  fixture.lights.forEach((light) => {
    light.angle = fixture.type === "strobe"
      ? Math.PI / 3
      : fixture.type === "bar"
        ? THREE.MathUtils.degToRad(
          Math.min(60, fixture.beamAngle / 2 + 8),
        )
        : fixture.type === "moving_head"
          ? THREE.MathUtils.degToRad(
            Math.min(60, fixture.beamAngle / 2 + 1),
          )
          : THREE.MathUtils.degToRad(fixture.beamAngle / 2);
    light.penumbra = fixture.type === "moving_head" ? 0.08 : light.penumbra;
    light.distance = fixture.type === "strobe" ? 18 : fixture.beamLength;
  });
  fixture.panOffset = placement.pan_offset;
  fixture.tiltOffset = placement.tilt_offset;
  fixture.invertPan = placement.invert_pan;
  fixture.invertTilt = placement.invert_tilt;
  if (fixture.type === "mirrorball" && rayGeometryChanged) {
    rebuildMirrorballRays(fixture);
  } else if (fixture.type === "mirrorball") {
    fixture.rayMaterials.forEach((material) => {
      material.linewidth = fixture.rayThickness;
    });
  }
}

export function previewMovingHead(fixture, panDmx, tiltDmx) {
  if (!fixture || fixture.type !== "moving_head") return;
  // The 3D model's positive Y rotation is opposite to the PAN convention used
  // by the physical fixtures. Keep that renderer detail invisible to users:
  // an unchecked "Invert PAN" follows the normal fixture direction.
  const visualPanDmx = fixture.invertPan ? panDmx : 255 - panDmx;
  const pan = dmxToMechanical(visualPanDmx, fixture.panCenter, fixture.panMax)
    + fixture.panOffset;
  const tilt = dmxToMechanical(tiltDmx, fixture.tiltCenter, fixture.tiltMax)
    + fixture.tiltOffset;
  fixture.manualPanTilt = { pan, tilt };
  fixture.targetPan = pan;
  fixture.targetTilt = tilt;
  fixture.currentPan = pan;
  fixture.currentTilt = tilt;
  fixture.pan.rotation.y = THREE.MathUtils.degToRad(pan);
  fixture.head.rotation.x = THREE.MathUtils.degToRad(tilt);
}

/**
 * Calcule les commandes DMX qui font converger plusieurs lyres vers le même
 * point du sol. Le point cible est l'intersection avec le sol du faisceau de
 * référence commandé par PAN/TILT. Le solveur réutilise exactement la chaîne
 * de transformations de la vue 3D (placement, montage, centres et inversions).
 */
export function aimMovingHeadsAtCommonGroundTarget(
  fixtureMap,
  definitions,
  logicalFixtureIds,
  referencePan,
  referenceTilt,
  bounds = {},
) {
  const logicalIds = new Set(logicalFixtureIds);
  const candidates = definitions
    .filter((definition) => logicalIds.has(definition.source_fixture_id || definition.fixture_id))
    .map((definition) => fixtureMap.get(definition.fixture_id))
    .filter((fixture) => fixture?.type === "moving_head");
  if (!candidates.length) return {};
  const representatives = new Map();
  candidates.forEach((fixture) => {
    const logicalId = fixture.definition?.source_fixture_id || fixture.id;
    if (!representatives.has(logicalId)) representatives.set(logicalId, fixture);
  });
  const centre = [...representatives.values()].reduce((sum, fixture) => {
    fixture.root.updateMatrixWorld(true);
    const position = fixture.beamOrientation.getWorldPosition(new THREE.Vector3());
    return sum.add(position);
  }, new THREE.Vector3()).multiplyScalar(1 / representatives.size);
  const reference = [...representatives.values()].reduce((closest, fixture) => {
    const position = fixture.beamOrientation.getWorldPosition(new THREE.Vector3());
    return !closest || position.distanceToSquared(centre) < closest.distance
      ? { fixture, distance: position.distanceToSquared(centre) }
      : closest;
  }, null)?.fixture;
  const referenceRay = movingHeadWorldRay(reference, referencePan, referenceTilt);
  const groundDistance = Math.abs(referenceRay.direction.y) > 1e-5
    ? (0 - referenceRay.origin.y) / referenceRay.direction.y
    : -1;
  const target = groundDistance > 0
    ? referenceRay.origin.clone().addScaledVector(referenceRay.direction, groundDistance)
    : new THREE.Vector3(
      referenceRay.origin.x + referenceRay.direction.x * 10,
      0,
      referenceRay.origin.z + referenceRay.direction.z * 10,
    );
  const minimumPan = Number(bounds.pan_min ?? 0);
  const maximumPan = Number(bounds.pan_max ?? 255);
  const minimumTilt = Number(bounds.tilt_min ?? 0);
  const maximumTilt = Number(bounds.tilt_max ?? 255);
  const result = {};
  representatives.forEach((fixture, logicalId) => {
    result[logicalId] = solveMovingHeadTarget(
      fixture,
      target,
      { pan: referencePan, tilt: referenceTilt },
      { minimumPan, maximumPan, minimumTilt, maximumTilt },
    );
  });
  return result;
}

function movingHeadWorldRay(fixture, panDmx, tiltDmx) {
  const previousPan = fixture.pan.rotation.y;
  const previousTilt = fixture.head.rotation.x;
  const limitedPan = mapDmxToLimits(panDmx, fixture.panLimitMin, fixture.panLimitMax);
  const limitedTilt = mapDmxToLimits(tiltDmx, fixture.tiltLimitMin, fixture.tiltLimitMax);
  const visualPan = fixture.invertPan ? limitedPan : 255 - limitedPan;
  const visualTilt = fixture.invertTilt ? 255 - limitedTilt : limitedTilt;
  fixture.pan.rotation.y = THREE.MathUtils.degToRad(
    dmxToMechanical(visualPan, fixture.panCenter, fixture.panMax) + fixture.panOffset,
  );
  fixture.head.rotation.x = THREE.MathUtils.degToRad(
    dmxToMechanical(visualTilt, fixture.tiltCenter, fixture.tiltMax) + fixture.tiltOffset,
  );
  fixture.root.updateMatrixWorld(true);
  const origin = fixture.beamOrientation.getWorldPosition(new THREE.Vector3());
  const direction = new THREE.Vector3(0, -1, 0)
    .transformDirection(fixture.beamOrientation.matrixWorld)
    .normalize();
  fixture.pan.rotation.y = previousPan;
  fixture.head.rotation.x = previousTilt;
  fixture.root.updateMatrixWorld(true);
  return { origin, direction };
}

function solveMovingHeadTarget(fixture, target, initial, bounds) {
  const score = (pan, tilt) => {
    const ray = movingHeadWorldRay(fixture, pan, tilt);
    const expected = target.clone().sub(ray.origin).normalize();
    return 1 - THREE.MathUtils.clamp(ray.direction.dot(expected), -1, 1);
  };
  let best = {
    pan: THREE.MathUtils.clamp(initial.pan, bounds.minimumPan, bounds.maximumPan),
    tilt: THREE.MathUtils.clamp(initial.tilt, bounds.minimumTilt, bounds.maximumTilt),
  };
  let bestScore = score(best.pan, best.tilt);
  const panSpan = bounds.maximumPan - bounds.minimumPan;
  const tiltSpan = bounds.maximumTilt - bounds.minimumTilt;
  for (let panIndex = 0; panIndex <= 12; panIndex += 1) {
    const pan = bounds.minimumPan + panSpan * panIndex / 12;
    for (let tiltIndex = 0; tiltIndex <= 12; tiltIndex += 1) {
      const tilt = bounds.minimumTilt + tiltSpan * tiltIndex / 12;
      const candidateScore = score(pan, tilt);
      if (candidateScore < bestScore) { best = { pan, tilt }; bestScore = candidateScore; }
    }
  }
  for (const ratio of [1 / 12, 1 / 24, 1 / 48, 1 / 96, 1 / 192]) {
    const panStep = Math.max(.25, panSpan * ratio);
    const tiltStep = Math.max(.25, tiltSpan * ratio);
    for (const panDelta of [-panStep, 0, panStep]) {
      for (const tiltDelta of [-tiltStep, 0, tiltStep]) {
        const pan = THREE.MathUtils.clamp(best.pan + panDelta, bounds.minimumPan, bounds.maximumPan);
        const tilt = THREE.MathUtils.clamp(best.tilt + tiltDelta, bounds.minimumTilt, bounds.maximumTilt);
        const candidateScore = score(pan, tilt);
        if (candidateScore < bestScore) { best = { pan, tilt }; bestScore = candidateScore; }
      }
    }
  }
  return { pan: Math.round(best.pan * 10) / 10, tilt: Math.round(best.tilt * 10) / 10 };
}

export function clearMovingHeadPreview(fixture) {
  if (!fixture || fixture.type !== "moving_head") return;
  fixture.manualPanTilt = undefined;
  if (fixture.state) applyMovingHeadTarget(fixture, fixture.state);
}

function applyMovingHeadTarget(fixture, state) {
  const limitedPan = state.ignore_pan_tilt_limits
    ? THREE.MathUtils.clamp(state.pan, 0, 255)
    : mapDmxToLimits(state.pan, fixture.panLimitMin, fixture.panLimitMax);
  const limitedTilt = state.ignore_pan_tilt_limits
    ? THREE.MathUtils.clamp(state.tilt, 0, 255)
    : mapDmxToLimits(state.tilt, fixture.tiltLimitMin, fixture.tiltLimitMax);
  // Compensate the Three.js/model PAN convention after applying the physical
  // DMX limits. This keeps 3D and physical output identical for asymmetric
  // placement ranges as well.
  const pan = fixture.invertPan ? limitedPan : 255 - limitedPan;
  const tilt = fixture.invertTilt ? 255 - limitedTilt : limitedTilt;
  fixture.targetPan = dmxToMechanical(pan, fixture.panCenter, fixture.panMax)
    + fixture.panOffset;
  fixture.targetTilt = dmxToMechanical(tilt, fixture.tiltCenter, fixture.tiltMax)
    + fixture.tiltOffset;
}

function createFixture(type) {
  const root = new THREE.Group();
  const mounting = new THREE.Group();
  const modelOrientation = new THREE.Group();
  const beamOrientation = new THREE.Group();
  const bodyMaterial = new THREE.MeshStandardMaterial({ color: 0x202733, metalness: 0.7, roughness: 0.35 });
  const emitterMaterial = new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xffffff, emissiveIntensity: 0 });
  const pan = new THREE.Group();
  const head = new THREE.Group();
  let mirrorRotor;
  let mirrorHemisphere;
  let strobeHalo;
  let strobeHaloMaterial;
  root.add(mounting);
  mounting.add(modelOrientation);
  modelOrientation.add(pan);
  pan.add(head);
  let body;
  if (type === "moving_head") {
    modelOrientation.rotation.y = -Math.PI / 2;
    body = new THREE.Mesh(new THREE.CylinderGeometry(0.33, 0.42, 0.35, 16), bodyMaterial);
    const yokeBridge = new THREE.Mesh(
      new THREE.BoxGeometry(0.82, 0.12, 0.3),
      bodyMaterial,
    );
    yokeBridge.position.y = -0.2;
    pan.add(yokeBridge);
    for (const x of [-0.36, 0.36]) {
      const yokeArm = new THREE.Mesh(
        new THREE.BoxGeometry(0.12, 0.62, 0.22),
        bodyMaterial,
      );
      yokeArm.position.set(x, -0.48, 0);
      pan.add(yokeArm);
    }
    head.position.y = -0.48;
    const headHousing = new THREE.Mesh(
      new THREE.CylinderGeometry(0.25, 0.28, 0.94, 20),
      bodyMaterial,
    );
    headHousing.position.y = -0.03;
    head.add(headHousing);
    head.add(beamOrientation);
  } else if (type === "par") {
    body = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.42, 0.45, 16), bodyMaterial);
  } else if (type === "bar") {
    body = new THREE.Mesh(new THREE.BoxGeometry(1.15, 0.25, 0.2), bodyMaterial);
  } else if (type === "strobe") {
    body = new THREE.Mesh(
      new THREE.BoxGeometry(1.35, 0.45, 0.48),
      bodyMaterial,
    );
  } else {
    body = new THREE.Mesh(
      new THREE.CylinderGeometry(0.3, 0.2, 0.22, 24),
      bodyMaterial,
    );
    body.position.y = 0.11;
    mirrorRotor = new THREE.Group();
    mirrorHemisphere = new THREE.Mesh(
      new THREE.SphereGeometry(0.46, 32, 24),
      emitterMaterial,
    );
    mirrorRotor.add(mirrorHemisphere);
    beamOrientation.add(mirrorRotor);
  }
  modelOrientation.add(body);
  if (type !== "moving_head") {
    modelOrientation.add(beamOrientation);
  }
  const emitter = type === "mirrorball"
    ? mirrorHemisphere
    : type === "bar"
    ? createBarEmitters(emitterMaterial)
    : type === "strobe"
    ? new THREE.Mesh(
      new THREE.BoxGeometry(1.08, 0.06, 0.27),
      emitterMaterial,
    )
    : new THREE.Mesh(
      new THREE.CylinderGeometry(0.19, 0.19, 0.06, 24),
      emitterMaterial,
    );
  const beamOrigin = new THREE.Vector3();
  if (type === "moving_head") {
    emitter.position.y = -0.5;
    beamOrigin.set(0, -0.535, 0);
  } else if (type === "par") {
    emitter.position.set(0, -0.24, 0);
    beamOrigin.set(0, -0.275, 0);
  } else if (type === "strobe") {
    emitter.position.set(0, -0.255, 0);
    beamOrigin.set(0, -0.2925, 0);
  } else if (type === "mirrorball") {
    mirrorRotor.position.set(0, -0.43, 0);
    emitter.position.set(0, 0, 0);
    beamOrigin.set(0, -0.43, 0);
  } else {
    emitter.position.set(0, -0.15, 0);
    beamOrigin.set(0, -0.175, 0);
  }
  if (type !== "mirrorball") beamOrientation.add(emitter);
  if (type === "strobe") {
    ({ mesh: strobeHalo, material: strobeHaloMaterial } = createStrobeHalo());
    strobeHalo.userData.ignoreFixturePicking = true;
    strobeHalo.position.y = -0.31;
    strobeHalo.rotation.x = -Math.PI / 2;
    beamOrientation.add(strobeHalo);
  }
  const beamOrigins = type === "bar"
    ? BAR_LAMP_X.map((x) => new THREE.Vector3(x, -0.175, 0))
    : type === "mirrorball" || type === "strobe"
      ? []
      : [beamOrigin];
  const lightOrigins = type === "strobe"
    ? [beamOrigin]
    : type === "bar"
      ? [new THREE.Vector3(0, -0.175, 0)]
      : beamOrigins;
  const lights = lightOrigins.map((origin) => {
    const light = new THREE.SpotLight(
      0xffffff,
      0,
      type === "strobe" ? 18 : 10,
      type === "strobe"
        ? Math.PI / 3
        : type === "bar"
          ? Math.atan(1.8 / 9)
          : Math.atan(1.2 / 9),
      type === "strobe" ? 0.7 : 0.5,
      type === "strobe" ? 1 : 1.2,
    );
    light.position.copy(origin);
    light.target.position.copy(origin);
    light.target.position.y -= 1;
    beamOrientation.add(light);
    beamOrientation.add(light.target);
    return light;
  });
  const fixture = {
    root,
    mounting,
    modelOrientation,
    beamOrientation,
    pan,
    head,
    beamParent: beamOrientation,
    emitter,
    emitterMaterial,
    strobeHalo,
    strobeHaloMaterial,
    beamOrigin,
    beamOrigins,
    light: lights[0],
    lights,
    beamAxis: "y",
    beamStartRadius: type === "bar" ? 0.07 : 0.13,
    beamAngle: 14,
    beamLength: 9,
    beamDensity: 50,
    prismIntensity: 25,
    prismRayStep: 4,
    goboRayDiffusion: 35,
    goboRayThickness: 100,
    strobeIntensity: 50,
    panOffset: 0,
    tiltOffset: 0,
    invertPan: false,
    invertTilt: false,
    mirrorRotor,
    rayGroup: mirrorRotor,
    rayMaterials: [],
    rayDirections: [],
    rayCount: 24,
    rayThickness: 2,
    rotationSpeed: 30,
    currentPan: 0,
    currentTilt: 0,
    targetPan: 0,
    targetTilt: 0,
    panCenter: 127,
    panMax: 540,
    tiltCenter: 127,
    tiltMax: 180,
    panLimitMin: 0,
    panLimitMax: 255,
    tiltLimitMin: 0,
    tiltLimitMax: 255,
  };
  if (type === "mirrorball") rebuildMirrorballRays(fixture);
  return fixture;
}

function createTruss() {
  const root = new THREE.Group();
  const mounting = new THREE.Group();
  const beamOrientation = new THREE.Group();
  const trussGroup = new THREE.Group();
  const material = new THREE.MeshStandardMaterial({
    color: 0xaeb8c4,
    metalness: 0.9,
    roughness: 0.28,
  });
  root.add(mounting);
  mounting.add(trussGroup);
  mounting.add(beamOrientation);
  return {
    id: "",
    type: "truss",
    root,
    mounting,
    beamOrientation,
    beamParent: beamOrientation,
    beamOrigin: new THREE.Vector3(),
    beamOrigins: [],
    beamAxis: "y",
    lights: [],
    rayMaterials: [],
    emitterMaterial: material,
    trussGroup,
    trussMaterial: material,
    beamLength: 3,
  };
}

function createDjStand() {
  const root = new THREE.Group();
  const mounting = new THREE.Group();
  const beamOrientation = new THREE.Group();
  const standGroup = new THREE.Group();
  const metal = new THREE.MeshStandardMaterial({
    color: 0xc5ccd4,
    metalness: 0.92,
    roughness: 0.24,
  });
  const panel = new THREE.MeshStandardMaterial({
    color: 0x111722,
    metalness: 0.12,
    roughness: 0.7,
  });
  root.add(mounting);
  mounting.add(standGroup, beamOrientation);

  const width = 3.2 * 1.25;
  const height = 1.35 * 1.3 * 1.25;
  const depth = 0.72 * 1.3 * 1.2 * 1.25;
  const halfWidth = width / 2;
  const halfDepth = depth / 2;
  const tube = 0.035;
  const rod = (a, b, radius = tube) => standGroup.add(createRod(a, b, radius, metal));

  for (const z of [-halfDepth, halfDepth]) {
    rod(new THREE.Vector3(-halfWidth, 0, z), new THREE.Vector3(-halfWidth, height, z));
    rod(new THREE.Vector3(halfWidth, 0, z), new THREE.Vector3(halfWidth, height, z));
    rod(new THREE.Vector3(-halfWidth, height, z), new THREE.Vector3(halfWidth, height, z));
    rod(new THREE.Vector3(-halfWidth, 0, z), new THREE.Vector3(halfWidth, 0, z));
    if (z === halfDepth) {
      for (let section = 0; section < 4; section += 1) {
        const x1 = -halfWidth + section * width / 4;
        const x2 = -halfWidth + (section + 1) * width / 4;
        rod(new THREE.Vector3(x1, 0, z), new THREE.Vector3(x2, height, z), 0.022);
        rod(new THREE.Vector3(x1, height, z), new THREE.Vector3(x2, 0, z), 0.022);
      }
    }
  }
  for (const x of [-halfWidth, halfWidth]) {
    rod(new THREE.Vector3(x, 0, -halfDepth), new THREE.Vector3(x, 0, halfDepth));
    rod(new THREE.Vector3(x, height, -halfDepth), new THREE.Vector3(x, height, halfDepth));
  }

  const shelf = new THREE.Mesh(new THREE.BoxGeometry(width, 0.08, depth), panel);
  shelf.position.y = height - 0.08;
  standGroup.add(shelf);
  const panelSize = 1.55 * 1.25;
  const panelCentreY = (height - 0.08) / 2;
  const frontPanel = new THREE.Mesh(new THREE.BoxGeometry(panelSize, panelSize, 0.055), panel);
  frontPanel.position.set(0, panelCentreY, halfDepth + 0.02);
  standGroup.add(frontPanel);

  const logoMaterial = new THREE.MeshBasicMaterial({
    transparent: true,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -1,
  });
  new THREE.TextureLoader().load("/images/rect1-sombre.png", (texture) => {
    texture.colorSpace = THREE.SRGBColorSpace;
    logoMaterial.map = texture;
    logoMaterial.needsUpdate = true;
  });
  const logo = new THREE.Mesh(new THREE.PlaneGeometry(panelSize, panelSize), logoMaterial);
  logo.position.set(0, panelCentreY, halfDepth + 0.052);
  standGroup.add(logo);

  // The source GLB has its own real-world scale and origin. Fit it from its
  // measured bounds so the complete deck always remains on the tablet.
  new GLTFLoader().load(
    "/3d-models/pioneer.glb",
    ({ scene }) => {
      scene.rotation.y += Math.PI;
      const bounds = new THREE.Box3().setFromObject(scene);
      const size = bounds.getSize(new THREE.Vector3());
      if (size.x <= 0 || size.y <= 0 || size.z <= 0) return;

      const originalFit = Math.min((width * 0.82) / size.x, (depth * 0.78) / size.z);
      const scale = Math.min(
        originalFit * 1.25,
        (width * 0.96) / size.x,
        (depth * 0.96) / size.z,
      );
      scene.scale.setScalar(scale);

      const fittedBounds = new THREE.Box3().setFromObject(scene);
      const centre = fittedBounds.getCenter(new THREE.Vector3());
      scene.position.x -= centre.x;
      scene.position.z -= centre.z;
      scene.position.y += height - fittedBounds.min.y;
      standGroup.add(scene);
    },
    undefined,
    (error) => console.warn("Unable to load the DJ deck model", error),
  );

  return {
    id: "",
    type: "dj_stand",
    root,
    mounting,
    beamOrientation,
    beamParent: beamOrientation,
    beamOrigin: new THREE.Vector3(),
    beamOrigins: [],
    beamAxis: "y",
    lights: [],
    rayMaterials: [],
    emitterMaterial: panel,
    beamLength: 3,
  };
}

function rebuildTruss(fixture) {
  const length = THREE.MathUtils.clamp(fixture.beamLength, 1, 20);
  if (fixture.renderedTrussLength === length) return;
  fixture.trussGroup.children.forEach((child) => child.geometry?.dispose());
  fixture.trussGroup.clear();
  const halfSection = 0.18;
  for (const y of [-halfSection, halfSection]) {
    for (const z of [-halfSection, halfSection]) {
      fixture.trussGroup.add(createRod(
        new THREE.Vector3(-length / 2, y, z),
        new THREE.Vector3(length / 2, y, z),
        0.035,
        fixture.trussMaterial,
      ));
    }
  }
  const modules = Math.max(1, Math.ceil(length / 0.5));
  for (let index = 0; index <= modules; index += 1) {
    const x = -length / 2 + index / modules * length;
    fixture.trussGroup.add(
      createRod(new THREE.Vector3(x, -halfSection, -halfSection), new THREE.Vector3(x, halfSection, -halfSection), 0.022, fixture.trussMaterial),
      createRod(new THREE.Vector3(x, -halfSection, halfSection), new THREE.Vector3(x, halfSection, halfSection), 0.022, fixture.trussMaterial),
      createRod(new THREE.Vector3(x, -halfSection, -halfSection), new THREE.Vector3(x, -halfSection, halfSection), 0.022, fixture.trussMaterial),
      createRod(new THREE.Vector3(x, halfSection, -halfSection), new THREE.Vector3(x, halfSection, halfSection), 0.022, fixture.trussMaterial),
    );
    if (index === modules) continue;
    const nextX = -length / 2 + (index + 1) / modules * length;
    const reverse = index % 2 === 1;
    fixture.trussGroup.add(
      createRod(
        new THREE.Vector3(x, reverse ? halfSection : -halfSection, -halfSection),
        new THREE.Vector3(nextX, reverse ? -halfSection : halfSection, -halfSection),
        0.018,
        fixture.trussMaterial,
      ),
      createRod(
        new THREE.Vector3(x, reverse ? halfSection : -halfSection, halfSection),
        new THREE.Vector3(nextX, reverse ? -halfSection : halfSection, halfSection),
        0.018,
        fixture.trussMaterial,
      ),
    );
  }
  fixture.renderedTrussLength = length;
}

function createRod(start, end, radius, material) {
  const direction = end.clone().sub(start);
  const rod = new THREE.Mesh(
    new THREE.CylinderGeometry(radius, radius, direction.length(), 8),
    material,
  );
  rod.position.copy(start).add(end).multiplyScalar(0.5);
  rod.quaternion.setFromUnitVectors(
    new THREE.Vector3(0, 1, 0),
    direction.normalize(),
  );
  return rod;
}

function createBarEmitters(material) {
  const group = new THREE.Group();
  const geometry = new THREE.CylinderGeometry(0.075, 0.075, 0.04, 20);
  for (const x of BAR_LAMP_X) {
    const lamp = new THREE.Mesh(geometry, material);
    lamp.position.x = x;
    group.add(lamp);
  }
  return group;
}

function createStrobeHalo() {
  const material = new THREE.ShaderMaterial({
    uniforms: {
      haloColor: { value: new THREE.Color(0xffffff) },
      haloOpacity: { value: 0 },
    },
    vertexShader: `
      varying vec2 vUv;

      void main() {
        vUv = uv;
        gl_Position = projectionMatrix
          * modelViewMatrix
          * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 haloColor;
      uniform float haloOpacity;
      varying vec2 vUv;

      void main() {
        float edge = min(
          min(vUv.x, 1.0 - vUv.x),
          min(vUv.y, 1.0 - vUv.y)
        );
        float fade = smoothstep(0.0, 0.22, edge);
        float alpha = haloOpacity * fade;
        if (alpha < 0.002) discard;
        gl_FragColor = vec4(haloColor, alpha);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
  });
  return {
    mesh: new THREE.Mesh(new THREE.PlaneGeometry(3.2, 1.15), material),
    material,
  };
}

function setRotation(group, rotation, order = "XYZ") {
  group.rotation.order = order;
  group.rotation.set(
    THREE.MathUtils.degToRad(rotation.x),
    THREE.MathUtils.degToRad(rotation.y),
    THREE.MathUtils.degToRad(rotation.z),
    order,
  );
}

function moveTowards(current, target, maximumStep) {
  const difference = target - current;
  return current + THREE.MathUtils.clamp(
    difference,
    -maximumStep,
    maximumStep,
  );
}

function rebuildMirrorballRays(fixture) {
  if (!fixture.rayGroup) return;
  fixture.rayLines?.forEach((line) => {
    line.geometry.dispose();
    line.material.dispose();
    line.removeFromParent();
  });
  const positions = [[], [], []];
  const colours = [[], [], []];
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const raySegments = 16;
  const density = THREE.MathUtils.clamp(fixture.beamDensity / 100, 0, 1);
  const attenuation = THREE.MathUtils.lerp(7, 1.5, density);
  fixture.rayDirections = [];
  for (let index = 0; index < fixture.rayCount; index += 1) {
    const y = 1 - 2 * (index + 0.5) / fixture.rayCount;
    const radius = Math.sqrt(1 - y * y);
    const angle = index * goldenAngle;
    const direction = new THREE.Vector3(
      Math.cos(angle) * radius,
      y,
      Math.sin(angle) * radius,
    );
    fixture.rayDirections.push(direction);
    const start = direction.clone().multiplyScalar(0.46);
    const end = direction.clone().multiplyScalar(0.46 + fixture.beamLength);
    const colourIndex = index % 3;
    for (let segment = 0; segment < raySegments; segment += 1) {
      const progressA = segment / raySegments;
      const progressB = (segment + 1) / raySegments;
      const pointA = start.clone().lerp(end, progressA);
      const pointB = start.clone().lerp(end, progressB);
      const intensityA = Math.exp(-attenuation * progressA);
      const intensityB = Math.exp(-attenuation * progressB);
      positions[colourIndex].push(...pointA.toArray(), ...pointB.toArray());
      colours[colourIndex].push(
        intensityA, intensityA, intensityA,
        intensityB, intensityB, intensityB,
      );
    }
  }
  fixture.rayMaterials = [];
  fixture.rayLines = positions.map((vertices, index) => {
    const geometry = new LineSegmentsGeometry();
    geometry.setPositions(vertices);
    geometry.setColors(colours[index]);
    const material = new LineMaterial({
      color: [0xff3030, 0x30ff60, 0x4080ff][index],
      vertexColors: true,
      linewidth: fixture.rayThickness,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      clipping: true,
      clippingPlanes: [new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.002)],
    });
    material.resolution.set(window.innerWidth, window.innerHeight);
    const lines = new LineSegments2(geometry, material);
    lines.userData.ignoreFixturePicking = true;
    fixture.rayGroup.add(lines);
    fixture.rayMaterials.push(material);
    return lines;
  });
}

function mechanicalMinimum(centerDmx, travelDegrees) {
  return -centerDmx / 255 * travelDegrees;
}

function mechanicalMaximum(centerDmx, travelDegrees) {
  return (255 - centerDmx) / 255 * travelDegrees;
}

function dmxToMechanical(dmx, centerDmx, travelDegrees) {
  return (dmx - centerDmx) / 255 * travelDegrees;
}

function mapDmxToLimits(sourceDmx, minimumDmx, maximumDmx) {
  const normalizedDmx = THREE.MathUtils.clamp(sourceDmx, 0, 255);
  return THREE.MathUtils.lerp(
    minimumDmx,
    maximumDmx,
    normalizedDmx / 255,
  );
}
