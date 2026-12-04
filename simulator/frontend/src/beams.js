import * as THREE from "three";

const FLOOR_Y = 0.002;
const floorClippingPlane = new THREE.Plane(
  new THREE.Vector3(0, 1, 0),
  -FLOOR_Y,
);
const goboTextureLoader = new THREE.TextureLoader();
const GOBO_SAMPLE_SIZE = 32;
const PRISM_COPY_SCALE = 1;
const PRISM_INNER_RADIUS = 1.85;
const PRISM_OUTER_RADIUS = 3.75;
const GOBO_CONE_LENGTH_RATIO = 0.82;
const GOBO_CONE_OPACITY_RATIO = 0.75;

export function setBeamWallClipping(beams, wallPlanes, enabled) {
  const clippingPlanes = enabled
    ? [floorClippingPlane, ...wallPlanes]
    : [floorClippingPlane];
  for (const beam of beams.values()) {
    beam.parts.forEach(({ material, goboMaterial }) => {
      material.clippingPlanes = clippingPlanes;
      material.needsUpdate = true;
      goboMaterial.clippingPlanes = clippingPlanes;
      goboMaterial.needsUpdate = true;
    });
    beam.fixture.rayMaterials?.forEach((material) => {
      material.clippingPlanes = enabled ? wallPlanes : [];
      material.needsUpdate = true;
    });
    beam.fixture.rayImpacts?.forEach((impact) => {
      impact.material.clippingPlanes = enabled ? wallPlanes : [];
      impact.material.needsUpdate = true;
    });
  }
}

export function setBeamGoboLibraries(beams, payload) {
  const assignments = new Map(
    (payload?.fixtures || []).map((item) => [item.fixture_id, item]),
  );
  const assignmentsBySource = new Map(
    (payload?.fixtures || []).map((item) => [item.source_fixture_id, item]),
  );
  for (const [fixtureId, beam] of beams) {
    const assignment = assignments.get(fixtureId)
      || assignmentsBySource.get(beam.fixture.definition?.source_fixture_id);
    beam.goboTextures = new Map();
    beam.goboPrismTextures = new Map();
    beam.goboRayGeometries = new Map();
    beam.goboPrismGeometries = new Map();
    beam.goboSlot = 1;
    beam.goboTexture = null;
    beam.prismEnabled = false;
    beam.fixture.lights.forEach((light) => {
      light.map = null;
    });
    beam.parts.forEach((part) => {
      replaceGoboGeometry(part, createEmptyGoboGeometry());
      part.goboGroup.visible = false;
    });
    installDefaultPrismGobo(beam);
    for (const [slot, url] of Object.entries(assignment?.images || {})) {
      const slotNumber = Number(slot);
      const texture = goboTextureLoader.load(url, (loadedTexture) => {
        const geometry = createGoboRayGeometry(
          loadedTexture.image,
          beam.fixture,
        );
        const prismGeometry = createPrismGoboGeometry(
          geometry,
          beam.fixture,
        );
        const prismTexture = createPrismGoboTexture(loadedTexture.image);
        beam.goboRayGeometries.set(slotNumber, geometry);
        beam.goboPrismGeometries.set(slotNumber, prismGeometry);
        beam.goboPrismTextures.set(slotNumber, prismTexture);
        if (beam.goboSlot === slotNumber) {
          // Le slot peut devenir actif avant la fin du chargement de son image.
          // Conserver alors explicitement la texture active : sans cela
          // updateGoboProjection() ne repasse plus ici (slot/prisme inchangés)
          // et la rotation reçoit une géométrie visible mais aucun gobo actif.
          beam.goboTexture = loadedTexture;
          beam.fixture.lights.forEach((light) => {
            light.map = beam.prismEnabled ? prismTexture : loadedTexture;
          });
          beam.parts.forEach((part) => {
            replaceGoboGeometry(
              part,
              (
                beam.prismEnabled
                  ? prismGeometry
                  : geometry
              ).clone(),
            );
          });
        }
      });
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.wrapS = THREE.ClampToEdgeWrapping;
      texture.wrapT = THREE.ClampToEdgeWrapping;
      texture.center.set(0.5, 0.5);
      beam.goboTextures.set(slotNumber, texture);
    }
  }
}
export function createBeams(scene, fixtures) {
  const beams = new Map();
  for (const [id, fixture] of fixtures) {
    if (fixture.type === "mirrorball") {
      fixture.impactScene = scene;
      ensureMirrorballImpacts(fixture);
    }
    const parts = fixture.beamOrigins.map((origin) => {
      const material = new THREE.ShaderMaterial({
        uniforms: {
          beamColor: { value: new THREE.Color(0xffffff) },
          beamOpacity: { value: 0 },
          beamLength: { value: fixture.beamLength },
        },
        vertexShader: `
          #include <clipping_planes_pars_vertex>
          uniform float beamLength;
          varying float vBeamProgress;
          varying vec3 vViewNormal;
          varying vec3 vViewPosition;

          void main() {
            vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
            gl_Position = projectionMatrix * mvPosition;
            vBeamProgress = clamp(-position.y / beamLength, 0.0, 1.0);
            vViewNormal = normalize(normalMatrix * normal);
            vViewPosition = mvPosition.xyz;
            #include <clipping_planes_vertex>
          }
        `,
        fragmentShader: `
          #include <clipping_planes_pars_fragment>
          uniform vec3 beamColor;
          uniform float beamOpacity;
          varying float vBeamProgress;
          varying vec3 vViewNormal;
          varying vec3 vViewPosition;

          void main() {
            #include <clipping_planes_fragment>
            float axialFade = mix(
              1.0,
              0.06,
              smoothstep(0.0, 1.0, vBeamProgress)
            );
            float facing = abs(dot(
              normalize(vViewNormal),
              normalize(-vViewPosition)
            ));
            float edgeFade = smoothstep(0.015, 0.38, facing);
            float alpha = beamOpacity * axialFade * edgeFade;
            if (alpha < 0.002) discard;
            gl_FragColor = vec4(beamColor, alpha);
            #include <tonemapping_fragment>
            #include <colorspace_fragment>
          }
        `,
        transparent: true,
        depthWrite: false,
        side: THREE.DoubleSide,
        blending: THREE.AdditiveBlending,
        clipping: true,
        clippingPlanes: [floorClippingPlane],
      });
      const geometry = createOpenBeamGeometry(
        fixture.beamStartRadius,
        fixture.beamAngle,
        fixture.beamLength,
      );
      const mesh = new THREE.Mesh(geometry, material);
      mesh.userData.ignoreFixturePicking = true;
      mesh.position.copy(origin);
      fixture.beamParent.add(mesh);
      const goboVolume = createGoboVolume(origin, fixture);
      fixture.beamParent.add(goboVolume.goboGroup);
      return {
        mesh,
        material,
        ...goboVolume,
        angle: fixture.beamAngle,
        length: fixture.beamLength,
        volumeLength: fixture.beamLength,
        projectedRadius: undefined,
        prismRayStep: fixture.prismRayStep,
      };
    });
    beams.set(id, {
      parts,
      fixture,
      prismRotation: 0,
      lastPrismUpdate: undefined,
    });
  }
  return beams;
}

export function removeResidualLightEffects(scene) {
  const residuals = [];
  scene.traverse((object) => {
    if (object.userData.mirrorballImpact) residuals.push(object);
  });
  residuals.forEach((object) => {
    object.material?.dispose();
    object.removeFromParent();
  });
}

export function updateBeams(
  beams,
  states,
  enabled,
  now,
  editMode = false,
  selectedFixtureId,
  playbackStopped = false,
  playbackRunning = true,
) {
  for (const state of states) {
    const beam = beams.get(state.fixture_id);
    if (!beam) continue;
    const prismDelta = beam.lastPrismUpdate === undefined
      ? 0
      : Math.min(Math.max(now - beam.lastPrismUpdate, 0), 0.1);
    beam.lastPrismUpdate = now;
    const strobeDelta = beam.lastStrobeUpdate === undefined
      ? 0
      : Math.max(now - beam.lastStrobeUpdate, 0);
    beam.lastStrobeUpdate = now;
    if (state.strobe_hz > 0 && playbackRunning) {
      beam.strobePhase = ((beam.strobePhase || 0) + state.strobe_hz * strobeDelta) % 1;
    } else if (state.strobe_hz <= 0) {
      beam.strobePhase = 0;
    }
    if (playbackStopped && !editMode) {
      beam.parts.forEach(({ mesh, material, goboGroup, goboMaterial }) => {
        mesh.visible = false;
        material.uniforms.beamOpacity.value = 0;
        goboGroup.visible = false;
        goboMaterial.uniforms.goboOpacity.value = 0;
      });
      if (beam.fixture.type === "mirrorball") {
        beam.fixture.rayLines.forEach((line) => {
          line.visible = false;
        });
        beam.fixture.rayMaterials.forEach((material) => {
          material.opacity = 0;
        });
        beam.fixture.rayImpacts.forEach((impact) => {
          impact.visible = false;
        });
      }
      if (beam.fixture.type === "strobe") {
        beam.fixture.strobeHaloMaterial.uniforms.haloOpacity.value = 0;
      }
      continue;
    }
    if (beam.fixture.type === "mirrorball") {
      updateMirrorballRays(
        beam.fixture,
        state,
        enabled,
        now,
        editMode,
        selectedFixtureId,
      );
      continue;
    }
    updateGoboProjection(
      beam,
      state.gobo_index || 0,
      Boolean(state.prism_enabled),
    );
    if (beam.goboTexture) {
      beam.fixture.lights.forEach((light) => {
        light.intensity *= 2;
      });
    }
    // ROTATE est une propriété du faisceau/gobo. Le prisme modifie la
    // projection, mais ne doit pas être le verrou qui autorise l'animation.
    // Cela évite aussi de perdre la phase lors d'un changement de gobo ou de
    // l'activation du lien "prism linked with rotate".
    if (playbackRunning && Math.abs(state.rotate_speed || 0) > 0.0001) {
      beam.prismRotation = (
        beam.prismRotation
        + THREE.MathUtils.degToRad(
          360 * (state.rotate_speed || 0) * prismDelta,
        )
      ) % (Math.PI * 2);
    }
    // La projection du SpotLight doit suivre le volume du faisceau dans tous
    // les contextes, y compris le mode édition qui quitte la fonction plus bas.
    const projectedGoboTexture = beam.prismEnabled
      ? beam.goboPrismTextures?.get(beam.goboSlot)
      : beam.goboTextures?.get(beam.goboSlot);
    if (projectedGoboTexture) {
      projectedGoboTexture.rotation = -beam.prismRotation;
    }
    rotateSpotLightProjection(beam.fixture, beam.prismRotation);
    refreshGeometry(beam);
    if (editMode) {
      const selected = state.fixture_id === selectedFixtureId;
      const density = beam.fixture.beamDensity / 50;
      if (beam.fixture.type === "strobe") {
        beam.fixture.strobeHaloMaterial.uniforms.haloColor.value.set(
          selected ? 0xffffff : 0x8993a3,
        );
        beam.fixture.strobeHaloMaterial.uniforms.haloOpacity.value =
          selected ? 0.22 : 0.035;
      }
      beam.parts.forEach(({ mesh, material, goboGroup, goboMaterial }) => {
        const hasGobo = Boolean(beam.goboTexture);
        const supplementalCone = hasSelectedGobo(beam) || beam.prismEnabled;
        material.uniforms.beamColor.value.set(
          selected ? 0xffffff : 0x8993a3,
        );
        material.uniforms.beamOpacity.value = (selected ? 0.5 : 0.1)
          * density
          * (supplementalCone ? GOBO_CONE_OPACITY_RATIO : 1);
        mesh.visible = !hasGobo;
        goboMaterial.uniforms.goboColor.value.set(
          selected ? 0xffffff : 0x8993a3,
        );
        goboMaterial.uniforms.goboDiffusion.value =
          (beam.fixture.goboRayDiffusion ?? 35) / 100;
        goboMaterial.uniforms.goboThickness.value =
          (beam.fixture.goboRayThickness ?? 100) / 100;
        goboMaterial.uniforms.goboOpacity.value = hasGobo
          ? state.dimmer
            * density
            * 0.16
            * (beam.prismEnabled ? beam.fixture.prismIntensity / 100 : 1)
          : 0;
        goboGroup.visible = hasGobo;
        goboGroup.rotation.y = beam.prismRotation;
      });
      continue;
    }
    const flashing = state.strobe_hz > 0 && beam.strobePhase >= 0.5;
    const intensity = enabled && state.active && !flashing ? state.dimmer : 0;
    const density = beam.fixture.beamDensity / 50;
    if (beam.fixture.type === "strobe") {
      const washIntensity = beam.fixture.strobeIntensity / 100;
      const pulseOn = state.strobe_hz <= 0 || beam.strobePhase < 0.2;
      const flashIntensity = enabled && state.active && pulseOn
        ? state.dimmer
        : 0;
      const colour = new THREE.Color().setRGB(
        ...state.colour_rgb.map((channel) => channel / 255),
        THREE.SRGBColorSpace,
      );
      beam.fixture.emitterMaterial.color.copy(colour);
      beam.fixture.emitterMaterial.emissive.copy(colour);
      beam.fixture.emitterMaterial.emissiveIntensity =
        flashIntensity * 14 * washIntensity;
      beam.fixture.strobeHaloMaterial.uniforms.haloColor.value.copy(colour);
      beam.fixture.strobeHaloMaterial.uniforms.haloOpacity.value =
        Math.min(0.75, flashIntensity * 0.5 * washIntensity);
      beam.fixture.lights.forEach((light) => {
        light.color.copy(colour);
        light.intensity = flashIntensity * 600 * washIntensity;
      });
    }
    beam.parts.forEach(({
      mesh,
      material,
      goboGroup,
      goboMaterial,
    }) => {
      material.uniforms.beamColor.value.setRGB(
        ...state.colour_rgb.map((channel) => channel / 255),
        THREE.SRGBColorSpace,
      );
      const volumeOpacity = beam.fixture.type === "moving_head" ? 0.22 : 0.4;
      const hasGobo = Boolean(beam.goboTexture);
      const supplementalCone = hasSelectedGobo(beam) || beam.prismEnabled;
      material.uniforms.beamOpacity.value =
        intensity
        * volumeOpacity
        * density
        * (supplementalCone ? GOBO_CONE_OPACITY_RATIO : 1);
      mesh.visible = intensity > 0.005 && !hasGobo;
      goboMaterial.uniforms.goboColor.value.setRGB(
        ...state.colour_rgb.map((channel) => channel / 255),
        THREE.SRGBColorSpace,
      );
      goboMaterial.uniforms.goboDiffusion.value =
        (beam.fixture.goboRayDiffusion ?? 35) / 100;
      goboMaterial.uniforms.goboThickness.value =
        (beam.fixture.goboRayThickness ?? 100) / 100;
      goboMaterial.uniforms.goboOpacity.value = Math.min(
        1,
        intensity
          * density
          * 0.16
          * (beam.prismEnabled ? beam.fixture.prismIntensity / 100 : 1),
      );
      goboGroup.visible = intensity > 0.005 && hasGobo;
      goboGroup.rotation.y = beam.prismRotation;
    });
  }
}

function rotateSpotLightProjection(fixture, rotation) {
  // Three.js n'applique pas Texture.rotation aux maps de SpotLight : le
  // shader lit directement vSpotLightCoord. Faire rouler la caméra de
  // projection autour de l'axe lumineux est donc la seule source de vérité
  // commune à l'image projetée et au volume de gobo.
  fixture.beamOrientation.updateWorldMatrix(true, false);
  const worldQuaternion = fixture.beamOrientation.getWorldQuaternion(
    new THREE.Quaternion(),
  );
  fixture.lights.forEach((light) => {
    light.updateWorldMatrix(true, false);
    light.target.updateWorldMatrix(true, false);
    const origin = light.getWorldPosition(new THREE.Vector3());
    const direction = light.target
      .getWorldPosition(new THREE.Vector3())
      .sub(origin)
      .normalize();
    const up = new THREE.Vector3(0, 0, 1)
      .applyQuaternion(worldQuaternion)
      .projectOnPlane(direction)
      .normalize();
    if (up.lengthSq() < 1e-8) {
      up.set(1, 0, 0).applyQuaternion(worldQuaternion)
        .projectOnPlane(direction)
        .normalize();
    }
    up.applyAxisAngle(direction, rotation);
    light.shadow.camera.up.copy(up);
  });
}

function updateGoboProjection(beam, goboIndex, prismEnabled) {
  const slot = Math.max(1, Math.floor(goboIndex / 10) + 1);
  if (slot === beam.goboSlot && prismEnabled === beam.prismEnabled) return;
  beam.goboSlot = slot;
  beam.prismEnabled = prismEnabled;
  const texture = slot === 1 && !prismEnabled
    ? null
    : beam.goboTextures?.get(slot) || null;
  beam.goboTexture = texture;
  const projectionTexture = prismEnabled
    ? beam.goboPrismTextures?.get(slot) || null
    : texture;
  beam.fixture.lights.forEach((light) => {
    light.map = projectionTexture;
    light.angle = prismEnabled
      ? prismLightAngle(beam.fixture)
      : beamLightAngleAtFloor(beam.fixture, light);
  });
  beam.parts.forEach((part) => {
    let geometry = (
      prismEnabled
        ? beam.goboPrismGeometries
        : beam.goboRayGeometries
    )?.get(slot);
    if (
      prismEnabled
      && geometry
      && geometry.userData.prismRayStep !== beam.fixture.prismRayStep
    ) {
      geometry.dispose();
      geometry = createPrismGoboGeometry(
        beam.goboRayGeometries.get(slot),
        beam.fixture,
      );
      beam.goboPrismGeometries.set(slot, geometry);
    }
    replaceGoboGeometry(
      part,
      geometry ? geometry.clone() : createEmptyGoboGeometry(),
    );
  });
}

function updateMirrorballRays(
  fixture,
  state,
  enabled,
  now,
  editMode,
  selectedFixtureId,
) {
  ensureMirrorballImpacts(fixture);
  if (!fixture.root.visible) {
    fixture.rayLines.forEach((line) => {
      line.visible = false;
    });
    fixture.rayMaterials.forEach((material) => {
      material.opacity = 0;
    });
    fixture.rayImpacts.forEach((impact) => {
      impact.visible = false;
    });
    return;
  }
  const density = fixture.beamDensity / 50;
  const selected = state.fixture_id === selectedFixtureId;
  if (editMode) {
    fixture.rayLines.forEach((line) => {
      line.visible = true;
    });
    fixture.rayMaterials.forEach((material) => {
      material.color.set(selected ? 0xffffff : 0x8993a3);
      material.opacity = (selected ? 0.75 : 0.1) * density;
    });
    updateMirrorballImpacts(
      fixture,
      selected ? new THREE.Color(0xffffff) : new THREE.Color(0x8993a3),
      (selected ? 0.9 : 0.18) * density,
    );
    return;
  }
  const flashing = state.strobe_hz > 0
    && Math.floor(now * state.strobe_hz * 2) % 2 === 1;
  const intensity = enabled && state.active && !flashing ? state.dimmer : 0;
  fixture.rayLines.forEach((line) => {
    line.visible = intensity > 0.005;
  });
  const colour = state.colour_rgb.map((channel) => channel / 255);
  fixture.rayMaterials.forEach((material) => {
    material.color.setRGB(...colour, THREE.SRGBColorSpace);
    material.opacity = intensity * 0.9 * density;
  });
  updateMirrorballImpacts(
    fixture,
    new THREE.Color().setRGB(...colour, THREE.SRGBColorSpace),
    intensity * density,
  );
}

const mirrorballRaycaster = new THREE.Raycaster();
const impactOrigin = new THREE.Vector3();
const impactDirection = new THREE.Vector3();
const impactNormal = new THREE.Vector3();
let impactTexture;

function ensureMirrorballImpacts(fixture) {
  if (fixture.rayImpacts?.length === fixture.rayDirections.length) return;
  fixture.rayImpacts?.forEach((impact) => {
    impact.material.dispose();
    impact.removeFromParent();
  });
  fixture.rayImpacts = fixture.rayDirections.map(() => {
    const material = new THREE.SpriteMaterial({
      map: getImpactTexture(),
      color: 0xffffff,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const impact = new THREE.Sprite(material);
    impact.scale.setScalar(0.22);
    impact.visible = false;
    impact.userData.mirrorballImpact = true;
    impact.userData.ignoreFixturePicking = true;
    fixture.impactScene.add(impact);
    return impact;
  });
}

function updateMirrorballImpacts(fixture, colour, opacity) {
  if (opacity <= 0.005) {
    fixture.rayImpacts.forEach((impact) => {
      impact.visible = false;
    });
    return;
  }
  fixture.rayGroup.updateWorldMatrix(true, false);
  const impactSurfaces = [];
  fixture.impactScene.traverse((object) => {
    if (
      object.isMesh
      && isMirrorballImpactSurface(object, fixture)
    ) {
      impactSurfaces.push(object);
    }
  });
  fixture.rayDirections.forEach((localDirection, index) => {
    const impact = fixture.rayImpacts[index];
    impactOrigin.set(0, 0, 0).applyMatrix4(fixture.rayGroup.matrixWorld);
    impactDirection.copy(localDirection).transformDirection(
      fixture.rayGroup.matrixWorld,
    );
    impactOrigin.addScaledVector(impactDirection, 0.48);
    mirrorballRaycaster.set(impactOrigin, impactDirection);
    mirrorballRaycaster.near = 0;
    mirrorballRaycaster.far = fixture.beamLength;
    const hit = mirrorballRaycaster.intersectObjects(
      impactSurfaces,
      false,
    )[0];
    impact.visible = Boolean(hit) && opacity > 0.005;
    if (!hit) return;
    impact.position.copy(hit.point);
    if (hit.face) {
      impactNormal.copy(hit.face.normal).transformDirection(
        hit.object.matrixWorld,
      );
      impact.position.addScaledVector(impactNormal, 0.012);
    }
    impact.material.color.copy(colour);
    impact.material.opacity = Math.min(1, opacity);
    const distanceScale = THREE.MathUtils.lerp(
      0.26,
      0.14,
      Math.min(hit.distance / fixture.beamLength, 1),
    );
    impact.scale.setScalar(distanceScale);
  });
}

function isMirrorballImpactSurface(object, fixture) {
  let current = object;
  while (current) {
    if (current.userData.mirrorballImpact || current === fixture.root) return false;
    if (current.userData.ignoreFixturePicking) return false;
    if (current.isTransformControls || current.isTransformControlsRoot) return false;
    current = current.parent;
  }
  return Boolean(object.geometry);
}

function getImpactTexture() {
  if (impactTexture) return impactTexture;
  const canvas = document.createElement("canvas");
  canvas.width = 64;
  canvas.height = 64;
  const context = canvas.getContext("2d");
  const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32);
  gradient.addColorStop(0, "rgba(255,255,255,1)");
  gradient.addColorStop(0.18, "rgba(255,255,255,0.95)");
  gradient.addColorStop(0.5, "rgba(255,255,255,0.35)");
  gradient.addColorStop(1, "rgba(255,255,255,0)");
  context.fillStyle = gradient;
  context.fillRect(0, 0, 64, 64);
  impactTexture = new THREE.CanvasTexture(canvas);
  impactTexture.colorSpace = THREE.SRGBColorSpace;
  return impactTexture;
}

function refreshGeometry(beam) {
  const { beamAngle, beamLength, beamStartRadius } = beam.fixture;
  const supplementalCone = hasSelectedGobo(beam) || beam.prismEnabled;
  const projectionDistance = projectionDistanceAtFloor(
    beam.fixture,
    beam.fixture.lights[0],
  );
  const volumeLength = supplementalCone
    ? Math.min(beamLength, projectionDistance) * GOBO_CONE_LENGTH_RATIO
    : beamLength;
  beam.fixture.lights.forEach((light) => {
    light.angle = beam.prismEnabled
      ? prismLightAngle(beam.fixture)
      : beamLightAngleAtFloor(beam.fixture, light);
  });
  let projectedRadius = supplementalCone
    ? projectedLightRadiusAtFloor(beam.fixture, beam.fixture.lights[0])
    : undefined;
  if (projectedRadius !== undefined && beam.prismEnabled) {
    projectedRadius = prismOuterProjectionRadius(
      beam,
      beam.fixture.lights[0],
    );
  }
  beam.parts.forEach((part) => {
    if (
      part.angle === beamAngle
      && part.length === beamLength
      && part.volumeLength === volumeLength
      && (
        projectedRadius === undefined
          ? part.projectedRadius === undefined
          : Math.abs((part.projectedRadius ?? 0) - projectedRadius) < 0.01
      )
      && part.prismRayStep === beam.fixture.prismRayStep
    ) return;
    part.mesh.geometry.dispose();
    part.mesh.geometry = createOpenBeamGeometry(
      beamStartRadius,
      beamAngle,
      volumeLength,
      projectedRadius,
    );
    part.material.uniforms.beamLength.value = volumeLength;
    refreshGoboVolume(
      part,
      beam.fixture,
      beam.goboTexture?.image,
      beam.prismEnabled,
    );
    part.angle = beamAngle;
    part.length = beamLength;
    part.volumeLength = volumeLength;
    part.projectedRadius = projectedRadius;
    part.prismRayStep = beam.fixture.prismRayStep;
  });
}

function createGoboVolume(origin, fixture) {
  const material = new THREE.ShaderMaterial({
    uniforms: {
      goboColor: { value: new THREE.Color(0xffffff) },
      goboOpacity: { value: 0 },
      goboDiffusion: { value: (fixture.goboRayDiffusion ?? 35) / 100 },
      goboThickness: { value: (fixture.goboRayThickness ?? 100) / 100 },
    },
    vertexShader: `
      #include <clipping_planes_pars_vertex>
      attribute float beamProgress;
      uniform float goboThickness;
      varying float vBeamProgress;
      varying vec3 vRayPosition;

      void main() {
        vec3 rayPosition = position;
        rayPosition.xz *= 1.0 + (goboThickness - 1.0) * 0.03;
        vec4 mvPosition = modelViewMatrix * vec4(rayPosition, 1.0);
        gl_Position = projectionMatrix * mvPosition;
        vBeamProgress = beamProgress;
        vRayPosition = rayPosition;
        #include <clipping_planes_vertex>
      }
    `,
    fragmentShader: `
      #include <clipping_planes_pars_fragment>
      uniform vec3 goboColor;
      uniform float goboOpacity;
      uniform float goboDiffusion;
      varying float vBeamProgress;
      varying vec3 vRayPosition;

      float rayNoise(vec3 point) {
        return fract(sin(dot(
          point,
          vec3(12.9898, 78.233, 37.719)
        )) * 43758.5453);
      }

      void main() {
        #include <clipping_planes_fragment>
        float axialFade = mix(
          1.0,
          0.06,
          smoothstep(0.0, 1.0, vBeamProgress)
        );
        axialFade *= axialFade;
        float fineNoise = rayNoise(vRayPosition * 18.0);
        float broadNoise = rayNoise(vRayPosition * 3.5);
        float haze = mix(
          1.0,
          0.48 + fineNoise * 0.22 + broadNoise * 0.30,
          goboDiffusion
        );
        float alpha = goboOpacity * axialFade * haze;
        if (alpha < 0.003) discard;
        gl_FragColor = vec4(goboColor, alpha);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
    clipping: true,
    clippingPlanes: [floorClippingPlane],
  });
  const rays = new THREE.Mesh(
    createEmptyGoboGeometry(),
    material,
  );
  rays.position.copy(origin);
  rays.visible = false;
  rays.frustumCulled = false;
  rays.userData.ignoreFixturePicking = true;
  const volume = {
    goboGroup: rays,
    goboMaterial: material,
  };
  return volume;
}

function refreshGoboVolume(part, fixture, image, prismEnabled) {
  if (!image) return;
  const geometry = createGoboRayGeometry(image, fixture);
  replaceGoboGeometry(
    part,
    prismEnabled ? createPrismGoboGeometry(geometry, fixture) : geometry,
  );
}

function replaceGoboGeometry(part, geometry) {
  part.goboGroup.geometry.dispose();
  part.goboGroup.geometry = geometry;
}

function createEmptyGoboGeometry() {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute(
    "position",
    new THREE.Float32BufferAttribute([], 3),
  );
  geometry.setAttribute(
    "beamProgress",
    new THREE.Float32BufferAttribute([], 1),
  );
  return geometry;
}

function installDefaultPrismGobo(beam) {
  const image = createFullLensGoboImage();
  const texture = new THREE.CanvasTexture(image);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = THREE.ClampToEdgeWrapping;
  texture.wrapT = THREE.ClampToEdgeWrapping;
  texture.center.set(0.5, 0.5);
  const geometry = createGoboRayGeometry(image, beam.fixture);
  const prismGeometry = createPrismGoboGeometry(geometry, beam.fixture);
  beam.goboTextures.set(1, texture);
  beam.goboRayGeometries.set(1, geometry);
  beam.goboPrismGeometries.set(1, prismGeometry);
  beam.goboPrismTextures.set(1, createPrismGoboTexture(image));
}

function createFullLensGoboImage() {
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, size, size);
  context.fillStyle = "#fff";
  context.beginPath();
  context.arc(size / 2, size / 2, size * 0.45, 0, Math.PI * 2);
  context.fill();
  return canvas;
}

function createGoboRayGeometry(image, fixture) {
  const canvas = document.createElement("canvas");
  canvas.width = GOBO_SAMPLE_SIZE;
  canvas.height = GOBO_SAMPLE_SIZE;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.clearRect(0, 0, GOBO_SAMPLE_SIZE, GOBO_SAMPLE_SIZE);
  context.drawImage(image, 0, 0, GOBO_SAMPLE_SIZE, GOBO_SAMPLE_SIZE);
  const pixels = context.getImageData(
    0,
    0,
    GOBO_SAMPLE_SIZE,
    GOBO_SAMPLE_SIZE,
  ).data;
  const activePixels = new Uint8Array(GOBO_SAMPLE_SIZE * GOBO_SAMPLE_SIZE);
  for (let row = 0; row < GOBO_SAMPLE_SIZE; row += 1) {
    for (let column = 0; column < GOBO_SAMPLE_SIZE; column += 1) {
      const pixelIndex = row * GOBO_SAMPLE_SIZE + column;
      const offset = pixelIndex * 4;
      const luminance = (
        pixels[offset] * 0.299
        + pixels[offset + 1] * 0.587
        + pixels[offset + 2] * 0.114
      ) / 255;
      const mask = luminance * (pixels[offset + 3] / 255);
      activePixels[pixelIndex] = mask >= 0.22 ? 1 : 0;
    }
  }
  const isActive = (row, column) => (
    row >= 0
    && row < GOBO_SAMPLE_SIZE
    && column >= 0
    && column < GOBO_SAMPLE_SIZE
    && activePixels[row * GOBO_SAMPLE_SIZE + column] === 1
  );
  const positions = [];
  const progresses = [];
  const angle = THREE.MathUtils.degToRad(fixture.beamAngle / 2);
  const nearDistance = Math.min(0.18, fixture.beamLength * 0.04);
  const nearRadius =
    fixture.beamStartRadius + Math.tan(angle) * nearDistance;
  const farRadius =
    fixture.beamStartRadius + Math.tan(angle) * fixture.beamLength;
  for (let row = 0; row < GOBO_SAMPLE_SIZE; row += 1) {
    for (let column = 0; column < GOBO_SAMPLE_SIZE; column += 1) {
      if (!isActive(row, column)) continue;
      const x = ((column + 0.5) / GOBO_SAMPLE_SIZE) * 2 - 1;
      const z = 1 - ((row + 0.5) / GOBO_SAMPLE_SIZE) * 2;
      const halfCell = 1 / GOBO_SAMPLE_SIZE;
      const nearLeft = (x - halfCell) * nearRadius;
      const nearRight = (x + halfCell) * nearRadius;
      const nearBottom = (z - halfCell) * nearRadius;
      const nearTop = (z + halfCell) * nearRadius;
      const farLeft = (x - halfCell) * farRadius;
      const farRight = (x + halfCell) * farRadius;
      const farBottom = (z - halfCell) * farRadius;
      const farTop = (z + halfCell) * farRadius;
      const nearY = -nearDistance;
      const farY = -fixture.beamLength;
      if (!isActive(row + 1, column)) {
        pushGoboQuad(
          positions,
          progresses,
          [nearLeft, nearY, nearBottom],
          [nearRight, nearY, nearBottom],
          [farRight, farY, farBottom],
          [farLeft, farY, farBottom],
        );
      }
      if (!isActive(row, column + 1)) {
        pushGoboQuad(
          positions,
          progresses,
          [nearRight, nearY, nearBottom],
          [nearRight, nearY, nearTop],
          [farRight, farY, farTop],
          [farRight, farY, farBottom],
        );
      }
      if (!isActive(row - 1, column)) {
        pushGoboQuad(
          positions,
          progresses,
          [nearRight, nearY, nearTop],
          [nearLeft, nearY, nearTop],
          [farLeft, farY, farTop],
          [farRight, farY, farTop],
        );
      }
      if (!isActive(row, column - 1)) {
        pushGoboQuad(
          positions,
          progresses,
          [nearLeft, nearY, nearTop],
          [nearLeft, nearY, nearBottom],
          [farLeft, farY, farBottom],
          [farLeft, farY, farTop],
        );
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute(
    "position",
    new THREE.Float32BufferAttribute(positions, 3),
  );
  geometry.setAttribute(
    "beamProgress",
    new THREE.Float32BufferAttribute(progresses, 1),
  );
  return geometry;
}

function createPrismGoboGeometry(source, fixture) {
  const sourcePositions = source.attributes.position.array;
  const sourceProgresses = source.attributes.beamProgress.array;
  const positions = [];
  const progresses = [];
  const angle = THREE.MathUtils.degToRad(fixture.beamAngle / 2);
  const nearDistance = Math.min(0.18, fixture.beamLength * 0.04);
  const rings = [
    { count: 6, radius: PRISM_INNER_RADIUS, phase: 0 },
    { count: 12, radius: PRISM_OUTER_RADIUS, phase: Math.PI / 12 },
  ];
  const rayStep = Math.max(1, Math.round(fixture.prismRayStep || 1));
  const rayWidth = Math.min(3, rayStep);
  for (const ring of rings) {
    for (let copy = 0; copy < ring.count; copy += 1) {
      const copyAngle = ring.phase + copy / ring.count * Math.PI * 2;
      const offsetX = Math.cos(copyAngle) * ring.radius;
      const offsetZ = Math.sin(copyAngle) * ring.radius;
      for (let index = 0; index < sourceProgresses.length; index += 1) {
        if (Math.floor(index / 6) % rayStep >= rayWidth) continue;
        const progress = sourceProgresses[index];
        const distance = -sourcePositions[index * 3 + 1];
        const spreadRadius = Math.tan(angle) * Math.max(
          0,
          distance - nearDistance,
        );
        positions.push(
          sourcePositions[index * 3] * PRISM_COPY_SCALE
            + offsetX * spreadRadius,
          sourcePositions[index * 3 + 1],
          sourcePositions[index * 3 + 2] * PRISM_COPY_SCALE
            + offsetZ * spreadRadius,
        );
        progresses.push(progress);
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute(
    "position",
    new THREE.Float32BufferAttribute(positions, 3),
  );
  geometry.setAttribute(
    "beamProgress",
    new THREE.Float32BufferAttribute(progresses, 1),
  );
  geometry.userData.prismRayStep = rayStep;
  return geometry;
}

function createPrismGoboTexture(image) {
  const size = 1024;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  context.fillStyle = "#000";
  context.fillRect(0, 0, size, size);
  const prismExtent = PRISM_OUTER_RADIUS + PRISM_COPY_SCALE;
  const rings = [
    { count: 6, radius: PRISM_INNER_RADIUS, phase: 0 },
    { count: 12, radius: PRISM_OUTER_RADIUS, phase: Math.PI / 12 },
  ];
  const copySize = size * PRISM_COPY_SCALE / prismExtent;
  for (const ring of rings) {
    for (let copy = 0; copy < ring.count; copy += 1) {
      const angle = ring.phase + copy / ring.count * Math.PI * 2;
      const centerX = size * (
        0.5 + Math.cos(angle) * ring.radius / prismExtent * 0.5
      );
      const centerY = size * (
        0.5 + Math.sin(angle) * ring.radius / prismExtent * 0.5
      );
      context.drawImage(
        image,
        centerX - copySize / 2,
        centerY - copySize / 2,
        copySize,
        copySize,
      );
    }
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = THREE.ClampToEdgeWrapping;
  texture.wrapT = THREE.ClampToEdgeWrapping;
  texture.center.set(0.5, 0.5);
  return texture;
}

function prismLightAngle(fixture) {
  const baseHalfAngle = THREE.MathUtils.degToRad(fixture.beamAngle / 2);
  const prismExtent = PRISM_OUTER_RADIUS + PRISM_COPY_SCALE;
  return Math.atan(Math.tan(baseHalfAngle) * prismExtent);
}

function beamLightAngleAtFloor(fixture, light) {
  const halfAngle = THREE.MathUtils.degToRad(fixture.beamAngle / 2);
  const projectionDistance = projectionDistanceAtFloor(fixture, light);
  const endRadius = fixture.beamStartRadius
    + Math.tan(halfAngle) * projectionDistance;
  return Math.atan(endRadius / projectionDistance);
}

function projectedLightRadiusAtFloor(fixture, light) {
  return Math.tan(light.angle) * projectionDistanceAtFloor(fixture, light);
}

function prismOuterProjectionRadius(beam, light) {
  const fixture = beam.fixture;
  const distance = projectionDistanceAtFloor(fixture, light);
  const halfAngle = THREE.MathUtils.degToRad(fixture.beamAngle / 2);
  const spread = Math.tan(halfAngle);
  const nearDistance = Math.min(0.18, fixture.beamLength * 0.04);
  const outerRingRadius =
    spread * Math.max(0, distance - nearDistance) * PRISM_OUTER_RADIUS;
  const fullGoboRadius = fixture.beamStartRadius + spread * distance;
  const sourceGeometry = beam.goboRayGeometries?.get(beam.goboSlot);
  const goboRadiusRatio = sourceGeometry
    ? maximumFarRadius(sourceGeometry) / (
      fixture.beamStartRadius + spread * fixture.beamLength
    )
    : PRISM_COPY_SCALE;
  return outerRingRadius + fullGoboRadius * goboRadiusRatio;
}

function maximumFarRadius(geometry) {
  const positions = geometry.attributes.position?.array;
  const progresses = geometry.attributes.beamProgress?.array;
  if (!positions || !progresses) return 1;
  let radius = 0;
  for (let index = 0; index < progresses.length; index += 1) {
    if (progresses[index] < 0.999) continue;
    radius = Math.max(
      radius,
      Math.hypot(positions[index * 3], positions[index * 3 + 2]),
    );
  }
  return radius || 1;
}

function projectionDistanceAtFloor(fixture, light) {
  let projectionDistance = fixture.beamLength;
  light.updateWorldMatrix(true, false);
  light.target.updateWorldMatrix(true, false);
  const origin = light.getWorldPosition(new THREE.Vector3());
  const direction = light.target
    .getWorldPosition(new THREE.Vector3())
    .sub(origin)
    .normalize();
  if (direction.y < -1e-4) {
    const floorDistance = (FLOOR_Y - origin.y) / direction.y;
    if (floorDistance > 0) {
      // À l'approche de l'horizontale, l'intersection mathématique avec le
      // sol tend vers l'infini. Le volume lumineux reste pourtant limité à
      // beamLength : utiliser la même borne évite un rayon terminal énorme,
      // particulièrement visible lorsque le prisme le multiplie.
      projectionDistance = Math.min(fixture.beamLength, floorDistance);
    }
  }
  return projectionDistance;
}

function hasSelectedGobo(beam) {
  return beam.goboSlot > 1 && Boolean(beam.goboTexture);
}

function pushGoboQuad(positions, progresses, nearA, nearB, farB, farA) {
  positions.push(
    ...nearA,
    ...nearB,
    ...farB,
    ...nearA,
    ...farB,
    ...farA,
  );
  progresses.push(0, 0, 1, 0, 1, 1);
}

function createOpenBeamGeometry(
  startRadius,
  beamAngle,
  beamLength,
  projectedRadius,
) {
  const positions = [];
  const segments = 24;
  const endRadius = projectedRadius ?? (
    startRadius
      + Math.tan(THREE.MathUtils.degToRad(beamAngle / 2)) * beamLength
  );
  for (let index = 0; index < segments; index += 1) {
    const angleA = index / segments * Math.PI * 2;
    const angleB = (index + 1) / segments * Math.PI * 2;
    positions.push(
      Math.cos(angleA) * startRadius,
      0,
      Math.sin(angleA) * startRadius,
      Math.cos(angleA) * endRadius,
      -beamLength,
      Math.sin(angleA) * endRadius,
      Math.cos(angleB) * endRadius,
      -beamLength,
      Math.sin(angleB) * endRadius,
      Math.cos(angleA) * startRadius,
      0,
      Math.sin(angleA) * startRadius,
      Math.cos(angleB) * endRadius,
      -beamLength,
      Math.sin(angleB) * endRadius,
      Math.cos(angleB) * startRadius,
      0,
      Math.sin(angleB) * startRadius,
    );
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute(
    "position",
    new THREE.Float32BufferAttribute(positions, 3),
  );
  geometry.computeVertexNormals();
  return geometry;
}
