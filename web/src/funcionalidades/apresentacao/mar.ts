// O mar da apresentação (sessão 45, pedido do usuário: "o mar … ficou muito simples, deixe o mais realista"). Uma cena em
// WebGL 1 desenhada por um único shader de tela cheia: a cor da água pela absorção da luz em cada profundidade (o vermelho
// some primeiro), a superfície vista de baixo, raios de luz volumétricos, partículas em suspensão em quatro distâncias e o
// tubarão (o capital grande) com o peixe pequeno, numa textura desenhada pelo Path2D e iluminada pelo shader (dorso ao sol,
// barriga clara na sombra, cáusticas no dorso, neblina da distância). Nada de biblioteca: a API do próprio navegador.
// As partículas de cada profundidade correm na direção do saldo de DEMONSTRAÇÃO da janela (para a direita, comprador;
// para a esquerda, vendedor): a régua da tela diz onde fica cada janela. Sem WebGL, quem chama mostra a versão parada em CSS.
//
import { BARRIGA, BOCA, GUELRAS, LISTRA, SEGUIDOR, TUBARAO } from "./formas";

/** Uma janela do painel na régua: `y` = altura na tela (0 topo, 1 base); `v` = velocidade da corrente, em alturas por segundo
 *  (positivo = para a direita, comprador). */
export interface Banda { y: number; v: number }

export interface QuadroMar {
  tempo: number;          // segundos
  entrada: number;        // 0 → 1: a luz sobe e o tubarão sai da neblina (o momento da abertura)
  profundidade: number;   // 0 → 1: quanto o herói já rolou (a cena escurece, como quem desce)
  luzX: number;           // −1 → 1: o ponteiro desloca um pouco a fonte dos raios
  bandas: Banda[];        // as 7 janelas, de cima para baixo
  tubarao: { x: number; y: number; largura: number };   // centro em frações da tela; largura em fração da largura
}

export interface Mar { desenhar(q: QuadroMar): void; perdido(): boolean; destruir(): void }

const VERTICE = "attribute vec2 aPos; void main(){ gl_Position = vec4(aPos, 0.0, 1.0); }";

const FRAGMENTO = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform vec2 uRes;
uniform float uT, uEnt, uProf, uLuz;
uniform float uBy[7];
uniform float uBv[7];
uniform vec3 uTub;
uniform sampler2D uTex;

float h11(float p){ return fract(sin(p * 127.1) * 43758.5453); }
float h21(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
vec2 h22(vec2 p){ return fract(sin(vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)))) * 43758.5453); }

float ruido(vec2 p){
  vec2 i = floor(p), f = fract(p); vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), u.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), u.x), u.y);
}
float fbm(vec2 p){
  float s = 0.0, a = 0.5;
  for (int i = 0; i < 4; i++){ s += a * ruido(p); p = p * 2.03 + vec2(1.7, 9.2); a *= 0.5; }
  return s;
}
float ruido1(float x){ float i = floor(x), f = fract(x); return mix(h11(i), h11(i + 1.0), f * f * (3.0 - 2.0 * f)); }

vec3 agua(float z){
  return vec3(0.50, 0.78, 0.95) * exp(-vec3(3.0, 1.3, 0.7) * z * 1.5) * 0.85 + vec3(0.002, 0.010, 0.022);
}

float corrente(float y){
  float v = uBv[0];
  for (int i = 0; i < 6; i++){
    if (y >= uBy[i] && y <= uBy[i + 1]) v = mix(uBv[i], uBv[i + 1], smoothstep(uBy[i], uBy[i + 1], y));
  }
  if (y > uBy[6]) v = uBv[6];
  return v;
}

float raios(vec2 q, float a, float t){
  vec2 S = vec2((0.76 + 0.035 * uLuz) * a, -0.42);
  vec2 d = q - S;
  float ang = atan(d.x, d.y);
  float r = smoothstep(0.42, 0.95, ruido1(ang * 17.0 + t * 0.06)) * 0.62
          + smoothstep(0.5, 1.0, ruido1(ang * 43.0 - t * 0.045 + 11.0)) * 0.38;
  float dist = length(d);
  r *= 0.5 + 0.5 * fbm(vec2(ang * 7.0, dist * 1.3 - t * 0.07));
  r *= exp(-q.y * 2.3) * smoothstep(2.1, 0.45, dist) * smoothstep(1.25, 0.15, abs(ang));
  return r;
}

float superficie(vec2 q, float a, float t){
  float faixa = smoothstep(0.14, 0.0, q.y);
  if (faixa <= 0.0) return 0.0;
  float w = fbm(vec2(q.x * 2.6 + t * 0.04, q.y * 30.0 - t * 0.3));
  float sol = exp(-pow((q.x - 0.76 * a) * 1.6, 2.0));
  return faixa * (0.18 + 0.82 * smoothstep(0.38, 0.85, w)) * (0.45 + 0.55 * sol);
}

float bordaVoronoi(vec2 p, float t){
  vec2 i = floor(p), f = fract(p); float d1 = 8.0, d2 = 8.0;
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++){
    vec2 g = vec2(float(x), float(y));
    vec2 o = 0.5 + 0.4 * sin(t + 6.2831 * h22(i + g));
    vec2 r = g + o - f; float d = dot(r, r);
    if (d < d1){ d2 = d1; d1 = d; } else if (d < d2){ d2 = d; }
  }
  return sqrt(d2) - sqrt(d1);
}
float causticas(vec2 p, float t){
  vec2 w = p + 0.42 * vec2(fbm(p * 0.7 + t * 0.12), fbm(p * 0.7 - t * 0.10 + 5.0));
  float e1 = bordaVoronoi(w, t * 0.8);
  float e2 = bordaVoronoi(w * 1.37 + 2.7, -t * 0.65);
  float c = pow(max(0.0, 1.0 - e1 * 2.6), 2.0) + 0.6 * pow(max(0.0, 1.0 - e2 * 3.2), 2.0);
  return c * (0.45 + 0.55 * fbm(p * 0.35 + t * 0.05));
}

vec3 particulas(vec2 q, float t, float camada, float escala, float raio, float dens, float brilho, float par){
  vec2 g = q * escala;
  float linha = floor(g.y);
  float v = corrente((linha + 0.5) / escala) * par;
  g.x -= t * v * escala;
  vec2 id = vec2(floor(g.x), linha);
  vec2 h = h22(id + camada * 17.31);
  float existe = step(h.x, dens);
  vec2 hh = h22(id * 1.7 + 4.2 + camada);
  vec2 c = vec2(0.25 + 0.5 * hh.x, 0.5 + 0.22 * sin(t * (0.25 + 0.35 * hh.y) + hh.x * 40.0));
  c.x += 0.06 * sin(t * 0.6 + h.y * 30.0);
  float d = length(fract(g) - c);
  float m = smoothstep(raio, raio * 0.12, d) * existe;
  float pisca = 0.72 + 0.28 * sin(t * (0.8 + 1.5 * hh.y) + h.y * 20.0);
  vec3 tom = v >= 0.0 ? vec3(0.80, 0.92, 1.0) : vec3(1.0, 0.84, 0.80);
  return tom * m * brilho * pisca;
}

void main(){
  vec2 uv = gl_FragCoord.xy / uRes;
  float a = uRes.x / uRes.y;
  vec2 q = vec2(uv.x * a, 1.0 - uv.y);
  float t = uT;
  float z = q.y * 1.15 + 0.08 + uProf * 0.55;
  vec3 fundo = agua(z);
  float luz = 0.5 + 0.5 * uEnt;
  float luzProf = (0.28 + 0.72 * exp(-q.y * 1.7)) * luz;
  vec3 col = fundo;
  col += vec3(0.55, 0.82, 0.95) * superficie(q, a, t) * 0.55 * luz;
  float R = raios(q, a, t);
  col += vec3(0.45, 0.75, 0.90) * R * 0.20 * luz;
  col += particulas(q, t, 0.0, 34.0, 0.055, 0.55, 0.20, 0.6) * luzProf;
  col += particulas(q, t, 1.0, 21.0, 0.07, 0.45, 0.28, 0.85) * luzProf;

  // o tubarão (capital grande) e o peixe pequeno, numa textura desenhada pelo Path2D
  vec2 C = uTub.xy + vec2(0.16 * uTub.z, 0.07) * (1.0 - uEnt);
  C += vec2(0.012 * sin(t * 0.21), 0.010 * sin(t * 0.55));
  float ang = 0.022 * sin(t * 0.55 + 0.9);
  vec2 l = q - C;
  l = vec2(cos(ang) * l.x - sin(ang) * l.y, sin(ang) * l.x + cos(ang) * l.y);
  vec2 caixa = l / vec2(uTub.z, uTub.z * 0.5) + 0.5;
  if (caixa.x > -0.02 && caixa.x < 1.02 && caixa.y > -0.02 && caixa.y < 1.02){
    float u = 1.0 - caixa.x, v = caixa.y;
    float w = smoothstep(0.36, 0.0, u);
    float fase = t * 2.1;
    v += w * w * 0.035 * sin(fase) + 0.006 * sin(fase * 0.5 - u * 6.0) * (1.0 - u);
    u = 0.19 + (u - 0.19) * (1.0 + w * 0.10 * sin(fase + 1.3));
    vec4 s = texture2D(uTex, vec2(u, v), 1.4);
    if (s.a > 0.002){
      float sombra = s.b / s.a, rem = s.g / s.a, r = s.r / s.a;
      float firme = smoothstep(0.2, 0.55, s.a);   // perto da borda o 8 bits divide mal: fica o dorso
      float barriga = (1.0 - rem) * clamp((1.0 - r) / 0.216, 0.0, 1.0) * firme;
      float listra = rem * r * firme;
      float acima = texture2D(uTex, vec2(u, v - 0.012), 1.4).a;
      float luzCorpo = mix(1.0, 0.30, smoothstep(0.0, 1.0, sombra));
      vec3 albedo = mix(vec3(0.33, 0.39, 0.43), vec3(0.80, 0.85, 0.87), barriga);
      albedo = mix(albedo, mix(vec3(0.62, 0.66, 0.68), vec3(0.10, 0.11, 0.12), listra), rem);
      vec3 corpo = albedo * luzCorpo * vec3(0.62, 0.78, 0.88);
      corpo *= 0.93 + 0.14 * fbm(vec2(u * 70.0, v * 34.0));
      float cau = causticas(q * 10.0, t * 0.9);
      corpo += vec3(0.32, 0.52, 0.58) * cau * pow(1.0 - sombra, 2.0) * 0.30 * exp(-z * 1.1) * luz;
      corpo += vec3(0.50, 0.75, 0.86) * clamp(s.a - acima, 0.0, 1.0) * (1.0 - sombra) * 0.34 * luz;
      corpo = mix(corpo, fundo, mix(0.97, 0.36, uEnt));
      col = mix(col, corpo, s.a);
    }
  }
  col += vec3(0.45, 0.75, 0.90) * R * 0.09 * luz;
  col += particulas(q, t, 2.0, 12.0, 0.085, 0.28, 0.30, 1.25) * luzProf;
  col += particulas(q, t, 3.0, 6.5, 0.10, 0.14, 0.15, 1.7) * luzProf;
  vec2 vq = uv - vec2(0.62, 0.6);
  col *= 1.0 - 0.45 * smoothstep(0.35, 1.05, length(vq * vec2(1.0, 1.25)));
  col += (h21(gl_FragCoord.xy + fract(t) * 91.0) - 0.5) / 255.0;
  gl_FragColor = vec4(col, 1.0);
}`;

function textura(gl: WebGLRenderingContext): boolean {
  const tela = document.createElement("canvas");
  tela.width = 1024; tela.height = 512;
  const c = tela.getContext("2d");
  if (!c) return false;
  // R = tubarão, G = peixe pequeno, B = sombra (0 no dorso, 1 na barriga); a textura é pré-multiplicada
  const grad = c.createLinearGradient(0, 196, 0, 316);
  grad.addColorStop(0, "rgb(255,0,0)"); grad.addColorStop(1, "rgb(255,0,255)");
  c.fillStyle = grad; c.fill(new Path2D(TUBARAO));
  // a barriga: R = 200 (o shader lê 1 − R/A); recortada pelo corpo
  c.save(); c.clip(new Path2D(TUBARAO));
  const gb = c.createLinearGradient(0, 196, 0, 316);
  gb.addColorStop(0, "rgb(200,0,0)"); gb.addColorStop(1, "rgb(200,0,255)");
  c.filter = "blur(2px)"; c.fillStyle = gb; c.fill(new Path2D(BARRIGA)); c.filter = "none";
  c.restore();
  c.lineCap = "round"; c.strokeStyle = "rgba(255,0,190,0.75)"; c.lineWidth = 1.7;
  for (const g of GUELRAS) c.stroke(new Path2D(g));
  c.lineWidth = 1.8; c.stroke(new Path2D(BOCA));
  c.fillStyle = "rgb(255,0,255)"; c.beginPath(); c.arc(934, 240, 4.2, 0, Math.PI * 2); c.fill();
  const gr = c.createLinearGradient(0, 336, 0, 366);
  gr.addColorStop(0, "rgb(0,255,30)"); gr.addColorStop(1, "rgb(0,255,235)");
  c.fillStyle = gr; c.fill(new Path2D(SEGUIDOR));
  c.save(); c.clip(new Path2D(SEGUIDOR));
  c.strokeStyle = "rgb(255,255,120)"; c.lineWidth = 5; c.filter = "blur(0.8px)"; c.stroke(new Path2D(LISTRA)); c.filter = "none";
  c.restore();
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, tela);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  return true;
}

/** Cria a cena no canvas; `null` quando o navegador não tem WebGL (ou o shader não compila). */
export function criarMar(canvas: HTMLCanvasElement): Mar | null {
  const gl = canvas.getContext("webgl", {
    alpha: false, antialias: false, depth: false, stencil: false, powerPreference: "low-power", failIfMajorPerformanceCaveat: false,
  });
  if (!gl || gl.isContextLost()) return null;
  const compilar = (tipo: number, fonte: string) => {
    const s = gl.createShader(tipo);
    if (!s) return null;
    gl.shaderSource(s, fonte); gl.compileShader(s);
    return gl.getShaderParameter(s, gl.COMPILE_STATUS) ? s : null;
  };
  const vs = compilar(gl.VERTEX_SHADER, VERTICE), fs = compilar(gl.FRAGMENT_SHADER, FRAGMENTO);
  const prog = gl.createProgram();
  if (!vs || !fs || !prog) return null;
  gl.attachShader(prog, vs); gl.attachShader(prog, fs); gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return null;
  gl.useProgram(prog);
  const buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);   // um triângulo cobre a tela
  const aPos = gl.getAttribLocation(prog, "aPos");
  gl.enableVertexAttribArray(aPos);
  gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);
  if (!textura(gl)) return null;
  const u = (n: string) => gl.getUniformLocation(prog, n);
  const U = { res: u("uRes"), t: u("uT"), ent: u("uEnt"), prof: u("uProf"), luz: u("uLuz"), by: u("uBy"), bv: u("uBv"), tub: u("uTub") };
  gl.uniform1i(u("uTex"), 0);

  let perdido = false;
  const aoPerder = (e: Event) => { e.preventDefault(); perdido = true; };
  canvas.addEventListener("webglcontextlost", aoPerder);
  const by = new Float32Array(7), bv = new Float32Array(7);

  return {
    desenhar(q) {
      if (perdido) return;
      const w = canvas.width, h = canvas.height;
      gl.viewport(0, 0, w, h);
      gl.uniform2f(U.res, w, h);
      gl.uniform1f(U.t, q.tempo % 3600);
      gl.uniform1f(U.ent, q.entrada);
      gl.uniform1f(U.prof, q.profundidade);
      gl.uniform1f(U.luz, q.luzX);
      q.bandas.slice(0, 7).forEach((b, i) => { by[i] = b.y; bv[i] = b.v; });
      gl.uniform1fv(U.by, by); gl.uniform1fv(U.bv, bv);
      const a = w / h;
      gl.uniform3f(U.tub, q.tubarao.x * a, q.tubarao.y, q.tubarao.largura * a);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    perdido: () => perdido,
    // sem loseContext(): o React do modo de desenvolvimento monta duas vezes no mesmo canvas, e o 2º getContext devolveria
    // o contexto já perdido
    destruir() { canvas.removeEventListener("webglcontextlost", aoPerder); },
  };
}
