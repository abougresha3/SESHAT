import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

// Curved (outline) part: extrude its 2D cut outline, then rotate it into the panel's world slot.
// Local shape coords (u, v) live on the panel's two cut axes, extrusion w runs along its thickness axis.
function ribGeometry(p) {
  const shape = new THREE.Shape(p.outline.map(([u, v]) => new THREE.Vector2(u, v)))
  const geo = new THREE.ExtrudeGeometry(shape, { depth: p.thickness, bevelEnabled: false, curveSegments: 1 })
  const cut = [0, 1, 2].filter((a) => a !== p.axis)
  // world axis index -> three.js axis index (world Z up becomes three Y up)
  const toThree = [0, 2, 1]
  const m = new THREE.Matrix4()
  const cols = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()]
  cols[0].setComponent(toThree[cut[0]], 1) // u
  cols[1].setComponent(toThree[cut[1]], 1) // v
  cols[2].setComponent(toThree[p.axis], 1) // w
  m.makeBasis(cols[0], cols[1], cols[2])
  geo.applyMatrix4(m)
  geo.computeBoundingBox()
  const c = new THREE.Vector3()
  geo.boundingBox.getCenter(c)
  geo.translate(-c.x, -c.y, -c.z)
  geo.computeVertexNormals()
  return geo
}

// World data is mm with Z up (X width, Y depth, Z height). Three.js is Y up, so map (x, y, z) -> (x, z, y).
export default function Viewer3D({ panels, explode = 0, selected, onSelect, height = 460 }) {
  const mount = useRef(null)
  const state = useRef({})

  useEffect(() => {
    const el = mount.current
    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(35, el.clientWidth / height, 10, 100000)
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.setSize(el.clientWidth, height)
    renderer.shadowMap.enabled = true
    el.appendChild(renderer.domElement)

    scene.add(new THREE.HemisphereLight(0xfff6e8, 0x6b5a48, 1.6))
    const sun = new THREE.DirectionalLight(0xffffff, 1.6)
    sun.position.set(-2000, 4000, -3000)
    sun.castShadow = true
    sun.shadow.mapSize.set(2048, 2048)
    Object.assign(sun.shadow.camera, { left: -3000, right: 3000, top: 3000, bottom: -3000, far: 12000 })
    scene.add(sun)

    const ground = new THREE.Mesh(new THREE.CircleGeometry(6000, 64), new THREE.ShadowMaterial({ opacity: 0.18 }))
    ground.rotation.x = -Math.PI / 2
    ground.receiveShadow = true
    scene.add(ground)

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.enableDamping = true
    controls.maxPolarAngle = Math.PI / 2 - 0.02

    const group = new THREE.Group()
    scene.add(group)
    const raycaster = new THREE.Raycaster()
    const mouse = new THREE.Vector2()
    let downAt = null
    const onDown = (e) => { downAt = [e.clientX, e.clientY] }
    const onUp = (e) => {
      if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 4) return
      const r = renderer.domElement.getBoundingClientRect()
      mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1)
      raycaster.setFromCamera(mouse, camera)
      const hit = raycaster.intersectObjects(group.children, false)[0]
      state.current.onSelect?.(hit ? hit.object.userData.index : null)
    }
    renderer.domElement.addEventListener('pointerdown', onDown)
    renderer.domElement.addEventListener('pointerup', onUp)

    let raf
    const loop = () => { controls.update(); renderer.render(scene, camera); raf = requestAnimationFrame(loop) }
    loop()
    const onResize = () => {
      camera.aspect = el.clientWidth / height
      camera.updateProjectionMatrix()
      renderer.setSize(el.clientWidth, height)
    }
    window.addEventListener('resize', onResize)
    state.current = { scene, camera, controls, group, renderer }
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', onResize)
      renderer.domElement.removeEventListener('pointerdown', onDown)
      renderer.domElement.removeEventListener('pointerup', onUp)
      controls.dispose()
      renderer.dispose()
      el.removeChild(renderer.domElement)
    }
  }, [height])

  useEffect(() => { state.current.onSelect = onSelect }, [onSelect])

  // (re)build meshes
  useEffect(() => {
    const { group, camera, controls } = state.current
    if (!group) return
    group.children.forEach((m) => { m.geometry.dispose(); m.material.dispose() })
    group.clear()
    if (!panels?.length) return
    let max = [0, 0, 0]
    panels.forEach((p) => { max = [Math.max(max[0], p.x + p.sx), Math.max(max[1], p.y + p.sy), Math.max(max[2], p.z + p.sz)] })
    const c = [max[0] / 2, max[1] / 2, max[2] / 2]
    panels.forEach((p, i) => {
      const geo = p.outline ? ribGeometry(p) : new THREE.BoxGeometry(p.sx, p.sz, p.sy)
      const mat = new THREE.MeshStandardMaterial({ color: p.color, roughness: 0.75, metalness: 0, side: p.outline ? THREE.DoubleSide : THREE.FrontSide })
      const mesh = new THREE.Mesh(geo, mat)
      mesh.castShadow = true
      mesh.receiveShadow = true
      const center = [p.x + p.sx / 2, p.y + p.sy / 2, p.z + p.sz / 2]
      mesh.userData = { index: i, center, dir: [center[0] - c[0], center[1] - c[1], center[2] - c[2]] }
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 25), new THREE.LineBasicMaterial({ color: 0x3b2f25, transparent: true, opacity: 0.35 }))
      mesh.add(edges)
      group.add(mesh)
    })
    const size = Math.max(...max)
    // front of furniture is at y=0 (world) -> three z=0; place camera in front (-z) and to the right
    camera.position.set(c[0] + size * 1.1, max[2] * 0.9 + size * 0.5, -size * 1.6)
    controls.target.set(c[0], c[2], c[1])
    controls.update()
  }, [panels])

  // explode + selection
  useEffect(() => {
    const { group } = state.current
    if (!group) return
    group.children.forEach((m) => {
      const { center, dir, index } = m.userData
      const k = explode * 0.9
      m.position.set(center[0] + dir[0] * k, center[2] + dir[2] * k, center[1] + dir[1] * k)
      m.material.emissive = new THREE.Color(index === selected ? 0xd9632b : 0x000000)
      m.material.emissiveIntensity = index === selected ? 0.55 : 0
      m.material.transparent = selected != null && index !== selected
      m.material.opacity = selected != null && index !== selected ? 0.35 : 1
    })
  }, [explode, selected, panels])

  return <div ref={mount} className="viewer" style={{ height }} />
}
