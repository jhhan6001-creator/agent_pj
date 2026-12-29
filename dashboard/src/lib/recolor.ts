// Platform 4.58.0 캐릭터 색 바꾸기: 원본 그림과 색 영역 그림(.tint.webp)을 한 번 합성해 주소를 돌려준다.
//  · 색 영역 그림은 회색 명암(128 = 고른 색 그대로)과 바꿀 자리(투명도)를 담는다. 그림을 다시 그리지 않아도 어떤 색이든 된다
//  · 합성은 색 · 그림마다 한 번이고, 그다음부터는 원본과 똑같이 재생된다. 실패하면 원본을 그대로 쓴다
type Canvas = HTMLCanvasElement;

const load = (src: string) => new Promise<HTMLImageElement>((ok, no) => {
  const img = new Image();
  img.decoding = "async";
  img.onload = () => ok(img);
  img.onerror = () => no(new Error(src));
  img.src = src;
});

/** 고른 색 위에 명암을 하드 라이트로 얹고, 색 영역만 남긴 뒤, 원본의 윤곽 안에만 덮는다 */
export function paintTint(make: (w: number, h: number) => Canvas, base: HTMLImageElement, tint: HTMLImageElement, color: string, sx = 0): Canvas {
  const w = base.naturalWidth, h = base.naturalHeight;
  const layer = make(w, h), c = layer.getContext("2d")!;
  c.fillStyle = color;
  c.fillRect(0, 0, w, h);
  c.globalCompositeOperation = "hard-light";
  c.drawImage(tint, sx, 0, w, h, 0, 0, w, h);
  c.globalCompositeOperation = "destination-in";
  c.drawImage(tint, sx, 0, w, h, 0, 0, w, h);
  const out = make(w, h), o = out.getContext("2d")!;
  o.drawImage(base, 0, 0);
  o.globalCompositeOperation = "source-atop";
  o.drawImage(layer, 0, 0);
  return out;
}

const canvas = (w: number, h: number) => Object.assign(document.createElement("canvas"), { width: w, height: h });
const cache = new Map<string, Promise<string>>();

/** 화면에 바로 그릴 수 있게 다 받아 둔 주소. 원본을 못 읽으면 거절한다(부르는 쪽이 다른 그림으로 돌아간다).
 *  tint: 색 영역 그림 · sx: 정지 그림일 때 이 자세가 색 영역 그림에서 시작하는 x */
export function readyImage(src: string, color = "", tint = "", sx = 0): Promise<string> {
  const key = color ? `${src}|${color}|${sx}` : src;
  let job = cache.get(key);
  if (!job) {
    job = !color || !tint ? load(src).then(() => src) : Promise.all([load(src), load(tint)])
      .then(([b, t]) => new Promise<string>((ok) => paintTint(canvas, b, t, color, sx).toBlob((x) => ok(x ? URL.createObjectURL(x) : src))))
      .catch(() => load(src).then(() => src));
    job.catch(() => cache.delete(key)); // 잠깐 끊긴 것이면 다음에 다시 받는다
    cache.set(key, job);
  }
  return job;
}
