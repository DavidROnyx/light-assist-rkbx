import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { TransformControls } from "three/addons/controls/TransformControls.js";

export function createStage(container) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x101725);
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
  camera.position.set(12, 9, 15);
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.localClippingEnabled = true;
  container.append(renderer.domElement);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(0, 2, 0);
  controls.enableDamping = true;
  const transformControls = new TransformControls(camera, renderer.domElement);
  transformControls.addEventListener("dragging-changed", (event) => {
    controls.enabled = !event.value;
  });
  scene.add(transformControls);
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  let selectable = [];
  let onSelect = () => {};
  let helpers = [];
  let targetLine;
  renderer.domElement.addEventListener("pointerdown", (event) => {
    if (transformControls.dragging) return;
    const bounds = renderer.domElement.getBoundingClientRect();
    pointer.x = (event.clientX - bounds.left) / bounds.width * 2 - 1;
    pointer.y = -(event.clientY - bounds.top) / bounds.height * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObjects(selectable, true).find(
      ({ object }) => !isIgnoredForFixturePicking(object),
    );
    if (!hit) return;
    let object = hit.object;
    while (object && !object.userData.fixtureId) object = object.parent;
    if (object?.userData.fixtureId) onSelect(object.userData.fixtureId);
  });
  scene.add(new THREE.HemisphereLight(0xb8c9e8, 0x252839, 2.5));
  const key = new THREE.DirectionalLight(0xffffff, 1.6);
  key.position.set(4, 9, 6);
  scene.add(key);

  const floorWidth = 20;
  const floorDepth = 20;
  const roomClippingPlanes = [
    new THREE.Plane(new THREE.Vector3(1, 0, 0), floorWidth / 2),
    new THREE.Plane(new THREE.Vector3(-1, 0, 0), floorWidth / 2),
    new THREE.Plane(new THREE.Vector3(0, 0, 1), floorDepth / 2),
  ];
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(floorWidth, floorDepth),
    new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: createCheckerTexture(),
      metalness: 0.05,
      roughness: 0.82,
      side: THREE.DoubleSide,
    }),
  );
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(floor);

  const walls = new THREE.Group();
  walls.name = "stage-walls";
  const innerWallMaterial = new THREE.MeshStandardMaterial({
    color: 0x1e2938,
    metalness: 0.05,
    roughness: 0.82,
    side: THREE.FrontSide,
  });
  const outerWallMaterial = new THREE.MeshStandardMaterial({
    color: 0x344154,
    transparent: true,
    opacity: 0.18,
    metalness: 0.05,
    roughness: 0.82,
    side: THREE.BackSide,
    depthWrite: false,
  });
  const wallHeight = 8;
  const rearWall = new THREE.Mesh(new THREE.PlaneGeometry(floorWidth, wallHeight), innerWallMaterial);
  rearWall.position.set(0, wallHeight / 2, -floorDepth / 2);
  const leftWall = new THREE.Mesh(new THREE.PlaneGeometry(floorDepth, wallHeight), innerWallMaterial);
  leftWall.position.set(-floorWidth / 2, wallHeight / 2, 0);
  leftWall.rotation.y = Math.PI / 2;
  const rightWall = new THREE.Mesh(new THREE.PlaneGeometry(floorDepth, wallHeight), innerWallMaterial);
  rightWall.position.set(floorWidth / 2, wallHeight / 2, 0);
  rightWall.rotation.y = -Math.PI / 2;
  const outerWalls = [rearWall, leftWall, rightWall].map((wall) => {
    const outerWall = new THREE.Mesh(wall.geometry, outerWallMaterial);
    outerWall.position.copy(wall.position);
    outerWall.rotation.copy(wall.rotation);
    return outerWall;
  });
  walls.add(rearWall, leftWall, rightWall, ...outerWalls);
  walls.visible = false;
  scene.add(walls);

  function resize() {
    const { clientWidth: width, clientHeight: height } = container;
    camera.aspect = width / Math.max(height, 1);
    camera.updateProjectionMatrix();
    renderer.setSize(width, height, false);
  }
  window.addEventListener("resize", resize);
  resize();

  return {
    scene,
    wallClippingPlanes: roomClippingPlanes,
    setWallsVisible(visible) {
      walls.visible = Boolean(visible);
    },
    render() {
      controls.update();
      renderer.render(scene, camera);
    },
    setSelectable(objects, callback) {
      selectable = objects;
      onSelect = callback;
    },
    setGizmo(object, mode) {
      transformControls.attach(object);
      transformControls.setMode(mode);
      transformControls.setSpace(mode === "rotate" ? "local" : "world");
    },
    setRotationSnap(degrees) {
      transformControls.setRotationSnap(THREE.MathUtils.degToRad(degrees));
    },
    clearGizmo() {
      transformControls.detach();
    },
    onGizmoChange(callback) {
      transformControls.addEventListener("objectChange", callback);
    },
    onGizmoDragStart(callback) {
      transformControls.addEventListener("dragging-changed", (event) => {
        if (event.value) callback();
      });
    },
    showFixtureHelpers(fixture, visible) {
      helpers.forEach((helper) => helper.removeFromParent());
      helpers = [];
      if (!fixture || !visible) return;
      const axes = new THREE.AxesHelper(1);
      fixture.root.add(axes);
      const bodyArrow = new THREE.ArrowHelper(
        new THREE.Vector3(0, 0, 1),
        new THREE.Vector3(),
        1,
        0xffa726,
      );
      fixture.mounting.add(bodyArrow);
      if (fixture.type === "truss") {
        helpers = [axes, bodyArrow];
        return;
      }
      const beamDirection = fixture.beamAxis === "y"
        ? new THREE.Vector3(0, -1, 0)
        : new THREE.Vector3(0, 0, 1);
      const beamArrow = new THREE.ArrowHelper(
        beamDirection,
        fixture.beamOrigin,
        1.4,
        0x42a5f5,
      );
      fixture.beamOrientation.add(beamArrow);
      helpers = [axes, bodyArrow, beamArrow];
    },
    showTargetLine(fixture, target) {
      targetLine?.removeFromParent();
      fixture.root.updateWorldMatrix(true, false);
      const origin = fixture.root.getWorldPosition(new THREE.Vector3());
      const geometry = new THREE.BufferGeometry().setFromPoints([
        origin,
        new THREE.Vector3(target.x, target.y, target.z),
      ]);
      targetLine = new THREE.Line(
        geometry,
        new THREE.LineDashedMaterial({
          color: 0x42a5f5,
          dashSize: 0.25,
          gapSize: 0.12,
        }),
      );
      targetLine.computeLineDistances();
      scene.add(targetLine);
    },
    transformControls,
  };
}

function isIgnoredForFixturePicking(object) {
  let current = object;
  while (current) {
    if (current.userData.ignoreFixturePicking) return true;
    current = current.parent;
  }
  return false;
}

function createCheckerTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 256;
  const context = canvas.getContext("2d");
  const squareSize = 128;
  for (let row = 0; row < 2; row += 1) {
    for (let column = 0; column < 2; column += 1) {
      context.fillStyle = (row + column) % 2 === 0 ? "#111b2b" : "#090f19";
      context.fillRect(
        column * squareSize,
        row * squareSize,
        squareSize,
        squareSize,
      );
    }
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(10, 10);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}
