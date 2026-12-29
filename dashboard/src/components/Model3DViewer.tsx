import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { HDRLoader } from "three/examples/jsm/loaders/HDRLoader.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { FileInfo } from "../api/client";
import { fileVersion } from "../lib/studio";
import { IconDownload } from "./icons/AxIcons";
import { Word } from "./ui";

const NAMES: Record<string, string> = { assembly: "조립 전체", top: "상판", bottom: "하판", pcb: "PCB", battery: "배터리", lid: "배터리 덮개", tray: "트레이" };

// 4.19.0: 보는 방향 단추. 자동 회전 없이 누른 순간 그 방향으로 바로 놓는다(키보드로도 같은 결과)
type View = "front" | "side" | "all" | "reset";
const VIEWS: [View, string][] = [["front", "앞"], ["side", "옆"], ["all", "전체"], ["reset", "초기화"]];

export default function Model3DViewer({ files }: { files: FileInfo[] }) {
  const models = files.filter(f => f.kind === "glb" && f.url.includes("/mcad/"));
  const [selected, setSelected] = useState("");
  const f = models.find(m => m.url === selected) ?? models[0];
  const parent = f.url.slice(0, f.url.lastIndexOf("/") + 1);
  const assembly = f.url.endsWith("/assembly.glb");
  const mount = useRef<HTMLDivElement>(null);
  const [parts, setParts] = useState<string[]>([]);
  const [issues, setIssues] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [slice, setSlice] = useState(100);
  const [hidden, setHidden] = useState<string[]>([]);
  const [attempt, setAttempt] = useState(0);
  const view = useRef<((v: View) => void) | null>(null);
  const update = useRef<((hidden: string[], slice: number) => void) | null>(null);

  useEffect(() => {
    const node = mount.current!;
    const abort = new AbortController();
    let cleanup: (() => void) | undefined;
    setParts([]); setIssues([]); setError(""); setHidden([]); setSlice(100); setReady(false);
    async function init() {
      const get = async (url: string) => {
        const r = await fetch(url, { signal: abort.signal, mode: "same-origin" });
        if (!r.ok) throw Error("기구 파일을 열 수 없습니다.");
        return r;
      };
      const [bytes, report] = await Promise.all([
        get(f.url).then(r => r.arrayBuffer()), get(parent + "report.json").then(r => r.json()),
      ]);
      if (abort.signal.aborted) return;
      const manager = new THREE.LoadingManager();
      manager.setURLModifier(url => {
        if (url.startsWith("blob:") || url.startsWith("data:")) return url;
        throw Error("외부 모델 자산은 표시할 수 없습니다.");
      });
      const model = (await new GLTFLoader(manager).parseAsync(bytes, "")).scene;
      const meshes: THREE.Mesh[] = [];
      model.traverse(o => { if (o instanceof THREE.Mesh) meshes.push(o); });
      const dispose = () => meshes.forEach(m => {
        m.geometry.dispose();
        for (const mat of [m.material].flat()) { if ("map" in mat && mat.map instanceof THREE.Texture) mat.map.dispose(); mat.dispose(); }
      });
      if (abort.signal.aborted) { dispose(); return; }
      cleanup = dispose;
      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
      renderer.localClippingEnabled = true;
      const scene = new THREE.Scene();
      const light = new THREE.DirectionalLight(0xffffff, 2.3);
      light.position.set(3, 5, 4);
      scene.add(model, new THREE.HemisphereLight(0xeef6ff, 0xa2adc7, 1.8), light);
      const box = new THREE.Box3().setFromObject(model);
      const centre = box.getCenter(new THREE.Vector3());
      const size = Math.max(0.001, box.getSize(new THREE.Vector3()).length());
      // Keep the shadow receiver outside the model, part list and fit bounds.
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFShadowMap;
      light.position.copy(centre).addScaledVector(new THREE.Vector3(-1, 2, 1), size);
      light.target.position.copy(centre);
      scene.add(light.target);
      light.castShadow = true;
      Object.assign(light.shadow.camera, { left: -size, right: size, top: size, bottom: -size, near: size / 50, far: 5 * size });
      light.shadow.camera.updateProjectionMatrix();
      light.shadow.normalBias = size * 0.001;
      meshes.forEach(mesh => { mesh.castShadow = true; });
      const floor = new THREE.Mesh(new THREE.PlaneGeometry(4 * size, 4 * size),
        new THREE.ShadowMaterial({ opacity: 0.18, depthWrite: false }));
      floor.rotation.x = -Math.PI / 2;
      floor.position.set(centre.x, box.min.y - size * 0.001, centre.z);
      floor.receiveShadow = true;
      scene.add(floor);
      const camera = new THREE.PerspectiveCamera(42, 1, size / 500, size * 50);
      const HOME = new THREE.Vector3(0.7, 0.4, 1.4);
      camera.position.copy(centre).addScaledVector(HOME, size);
      node.replaceChildren(renderer.domElement);
      const controls = new OrbitControls(camera, renderer.domElement);
      controls.target.copy(centre); controls.update();
      const plane = new THREE.Plane(new THREE.Vector3(0, 0, -1), box.max.z);
      const checks = report.checks ?? [];
      const marks: THREE.Mesh<THREE.SphereGeometry, THREE.MeshBasicMaterial>[] = [];
      if (assembly) {
        for (const [x,y,z] of checks.find((r: {id:string}) => r.id === "M3")?.metrics?.collisions_mm ?? []) {
          // CadQuery GLB keeps mm and rotates Z-up around X by -90°.
          const mark = new THREE.Mesh(new THREE.SphereGeometry(size / 58),
            new THREE.MeshBasicMaterial({color: 0xff334d, depthTest: false}));
          mark.position.set(x,z,-y); mark.renderOrder = 50; scene.add(mark); marks.push(mark);
        }
        setIssues(checks.flatMap((r: {id:string; reason?:string; findings: {target:string; detail:string}[]}) =>
          [...r.findings.map(a => `${NAMES[a.target] ?? a.target}: ${a.detail}`), ...(r.reason ? [r.reason] : [])]));
      }
      const labels = meshes.map((m,i) => m.name || "부품 "+(i+1));
      setParts(Array.from(new Set(labels)));
      const draw = () => renderer.render(scene, camera);
      let environment: THREE.WebGLRenderTarget | undefined;
      // Load only after the viewer opens. Keep direct lighting if HDR is unavailable.
      void new HDRLoader().loadAsync("/assets/env/studio_bench_2k.hdr").then(texture => {
        try {
          if (abort.signal.aborted) return;
          const pmrem = new THREE.PMREMGenerator(renderer);
          try {
            environment = pmrem.fromEquirectangular(texture);
            scene.environment = environment.texture;
            scene.environmentIntensity = 0.65;
          } finally { pmrem.dispose(); }
          draw();
        } finally { texture.dispose(); }
      }).catch(() => { /* Direct lighting remains available. */ });
      controls.addEventListener("change", draw);
      const resize = new ResizeObserver(() => {
        const { clientWidth:w, clientHeight:h } = node;
        if (!w || !h) return;
        renderer.setSize(w,h); camera.aspect = w/h; camera.updateProjectionMatrix(); draw();
      });
      resize.observe(node);
      view.current = (v) => {
        // 전체: 보던 방향은 그대로 두고 모델이 다 들어오는 거리로만 물러난다
        const dir = v === "front" ? new THREE.Vector3(0, 0, 1) : v === "side" ? new THREE.Vector3(1, 0, 0)
          : v === "all" ? camera.position.clone().sub(controls.target).normalize() : HOME.clone();
        const fit = size / 2 / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) / Math.min(1, camera.aspect);
        controls.target.copy(centre);
        camera.position.copy(centre).addScaledVector(dir, v === "reset" ? size : fit);
        controls.update();
        draw();
      };
      setReady(true);
      update.current = (omit, pct) => {
        floor.visible = pct === 100;
        plane.constant = box.min.z + (box.max.z-box.min.z) * pct/100;
        renderer.clippingPlanes = pct === 100 ? [] : [plane];
        meshes.forEach((m,i) => { m.visible = !omit.includes(labels[i]); });
        draw();
      };
      cleanup = () => {
        resize.disconnect(); controls.dispose(); dispose();
        for (const m of marks) { m.geometry.dispose(); m.material.dispose(); }
        scene.environment = null;
        environment?.dispose(); light.shadow.dispose();
        floor.geometry.dispose(); floor.material.dispose();
        renderer.dispose(); renderer.domElement.remove();
      };
    }
    init().catch(() => { if (!abort.signal.aborted) setError("이 브라우저가 3D 표시를 지원하지 않거나 파일을 받지 못했습니다. 아래 파일을 내려받아 확인할 수 있습니다."); });
    return () => { abort.abort(); update.current = null; view.current = null; cleanup?.(); };
  }, [f.url, parent, assembly, attempt]);
  useEffect(() => update.current?.(hidden, slice), [hidden, slice]);
  const version = (m: FileInfo) => (new Set(models.map(fileVersion)).size > 1 ? `v${fileVersion(m)} ` : "");
  const base = f.url.slice(parent.length).replace(/\.glb$/, "");
  return (
    <div className="view3d" data-vaul-no-drag>
      {models.length > 1 && (
        <label className="view-pick"><span>보는 모델</span>
          <select className="input w-auto max-w-full" aria-label="기구 모델" value={f.url} onChange={(e) => setSelected(e.target.value)}>
            {models.map((m) => { const n = m.url.slice(m.url.lastIndexOf("/") + 1).replace(/\.glb$/, ""); return <option key={m.url} value={m.url}>{version(m)}{NAMES[n] ?? n}</option>; })}
          </select>
        </label>
      )}
      <div ref={mount} role="group" className={`view-stage ${error ? "hidden" : ""}`} aria-label="기구 모델 회전 및 확대" />
      {error && (
        <div className="flex flex-wrap items-center gap-2 px-5 py-2 text-sm max-md:px-4" role="alert">
          <p className="min-w-0 flex-1 break-keep"><Word tone="danger" shape="stop">모델을 열지 못했습니다</Word> <span className="text-fg-muted">{error}</span></p>
          <button type="button" className="btn-ghost" onClick={() => setAttempt((n) => n + 1)}>다시 열기</button>
        </div>
      )}
      {ready && (
        <div className="view-bar">
          <span className="view-acts" role="group" aria-label="보는 방향">
            {VIEWS.map(([v, label]) => <button key={v} type="button" className="btn-quiet" onClick={() => { if (v === "reset") { setHidden([]); setSlice(100); } view.current?.(v); }}>{label}</button>)}
          </span>
          <label className="view-slice"><span>단면</span>
            <input type="range" min={0} max={100} value={slice} onChange={(e) => setSlice(Number(e.target.value))} /><span className="num">{slice === 100 ? "전체" : `${slice}%`}</span>
          </label>
        </div>
      )}
      {parts.length > 1 && (
        <fieldset className="view-parts"><legend>보이는 부품</legend>
          {parts.map((k) => <label key={k}><input type="checkbox" checked={!hidden.includes(k)} onChange={() => setHidden((h) => (h.includes(k) ? h.filter((x) => x !== k) : [...h, k]))} />{NAMES[k] || k}</label>)}
        </fieldset>
      )}
      {issues.length > 0 && (
        <section className="part"><h4 className="part-h"><Word tone="warn" shape="warn">조립에서 확인할 곳 {issues.length}건</Word></h4>
          <ul className="space-y-1 text-sm text-fg-secondary">{issues.map((t, i) => <li key={i} className="break-keep">{t}</li>)}</ul>
        </section>
      )}
      <div className="view-files">
        <span>{base === "assembly" ? "조립" : NAMES[base] ?? base} 파일</span>
        {files.filter((m) => m.url.startsWith(parent)).map((m) => <a className="btn-quiet" key={m.url} download={m.name} href={m.url}><IconDownload className="h-4 w-4" />{m.url.slice(parent.length)}</a>)}
      </div>
    </div>
  );
}
