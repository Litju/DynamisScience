// The 3D studio: one camera, one soft light with real shadows, and points that become whatever is being asked about.
// Raw WebGL2, no library, so the lab works offline. Every shape is drawn from data.
const World = (() => {
const canvas = document.getElementById('gl');
const fallback = () => {
  document.documentElement.classList.add('flat');
  return {ok:false, COUNT:26000, scene(){}, label(){}, project:()=>[0,0,0], pointer(){}, unproject:()=>[0,0]};
};
try {
const gl = canvas.getContext('webgl2', {antialias: false, alpha: false, powerPreference: 'high-performance'});
const motion = matchMedia('(prefers-reduced-motion:reduce)');
let still = motion.matches;
motion.addEventListener?.('change', e => { still = e.matches; });
if (!gl || !gl.getExtension('EXT_color_buffer_float')) return fallback();
const COUNT = innerWidth < 760 ? 26000 : 60000;

// small matrix kit ------------------------------------------------------------------------------------
const mul = (a, b) => { const o = new Float32Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k]; o[c * 4 + r] = s; } return o; };
const sub = (a, b) => a.map((v, i) => v - b[i]), dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], unit = a => { const l = Math.hypot(...a) || 1; return a.map(v => v / l); };
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const look = (e, t) => { const z = unit(sub(e, t)), x = unit(cross([0, 1, 0], z)), y = cross(z, x); return new Float32Array([x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, e), -dot(y, e), -dot(z, e), 1]); };
// near and far follow the camera, or a long lens runs out of depth steps and edges speckle
const lens = (fov, asp, sx, sy, far) => { const f = 1 / Math.tan(fov / 2), n = far * .2, r = far * 3 + 60; return new Float32Array([f / asp, 0, 0, 0, 0, f, 0, 0, -sx, -sy, (r + n) / (n - r), -1, 0, 0, 2 * r * n / (n - r), 0]); };

// shaders ---------------------------------------------------------------------------------------------
// a photographer's studio: a large softbox above left, a low fill, and a shadow with a soft edge
const STUDIO = `uniform sampler2D dark;uniform mat4 LP;
float shade(vec3 p,vec3 n){vec4 q=LP*vec4(p+n*.045,1.);vec3 s=q.xyz/q.w*.5+.5;if(s.x<0.||s.y<0.||s.x>1.||s.y>1.)return 1.;float a=fract(sin(dot(gl_FragCoord.xy,vec2(12.99,78.23)))*43758.5)*6.283,l=0.,b=0.,c=0.;
 for(int i=0;i<12;i++){float r=sqrt((float(i)+.5)/12.)*.0095,w=a+float(i)*2.39996;float z=texture(dark,s.xy+vec2(cos(w),sin(w))*r).r;if(z<s.z-.0012){b+=z;c++;}}
 if(c<.5)return 1.;float wide=clamp((s.z-b/c)*.30,.0009,.013);for(int i=0;i<20;i++){float r=sqrt((float(i)+.5)/20.)*wide,w=a+float(i)*2.39996;l+=step(s.z-.0012,texture(dark,s.xy+vec2(cos(w),sin(w))*r).r);}return l/20.;}
vec3 room(vec3 r){float u=r.y*.5+.5;vec3 c=mix(FLOOR*.7,SKY,smoothstep(.2,.9,u));float box=smoothstep(.12,.0,abs(r.y-.62)-.17)*smoothstep(.14,.0,abs(r.x+.40)-.32);float rim=smoothstep(.07,.0,abs(r.x-.82)-.05)*smoothstep(.3,.0,abs(r.y-.2)-.5);return c*.55+vec3(1.9,1.85,1.8)*box+vec3(.9)*rim;}
vec3 lit(vec3 p,vec3 n,vec3 base,float gloss,vec3 eye){vec3 v=normalize(eye-p),r=reflect(-v,n);float f=pow(1.-max(dot(n,v),0.),5.),k=max(dot(n,SUN),0.)*shade(p,n);
 vec3 d=base*(mix(FLOOR*.42,SKY*.62,n.y*.5+.5)+vec3(1.,.985,.96)*k*.72);return d+room(r)*(.035+.42*f)*gloss*(.45+.55*k);}`;
const INK = `\n#define SUN normalize(vec3(-.52,.78,.46))\nuniform vec3 CLAY,FLOOR,SKY;`;
const HEAD = `#version 300 es\nprecision highp float;uniform mat4 VP;uniform vec3 eye;uniform float t;` + INK;
const program = (v, f) => { const p = gl.createProgram(); for (const [k, s] of [[gl.VERTEX_SHADER, HEAD + v], [gl.FRAGMENT_SHADER, HEAD + f]]) { const h = gl.createShader(k); gl.shaderSource(h, s); gl.compileShader(h); if (!gl.getShaderParameter(h, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(h)); gl.attachShader(p, h); } gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p)); const u = {}; for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i--;) { const n = gl.getActiveUniform(p, i).name.replace('[0]', ''); u[n] = gl.getUniformLocation(p, n); } return {p, u}; };

const dust = program(`layout(location=0)in vec4 a0;layout(location=1)in vec4 a1;layout(location=2)in vec4 c0;layout(location=3)in vec4 c1;layout(location=4)in float seed;
uniform float k,px,focus,blur,rain;out vec4 col;
void main(){float e=smoothstep(0.,1.,clamp(k*1.7-seed*.7,0.,1.)),stir=e*(1.-e)*4.;vec3 p=mix(a0.xyz,a1.xyz,e);float s=mix(a0.w,a1.w,e);vec4 c=mix(c0,c1,e);
 p+=vec3(sin(seed*91.+p.y*.7+t*.9),.6+cos(seed*57.+p.x*.5+t),sin(seed*33.+p.x*.6-t))*stir*.55;float fall=fract(t*.13+seed*7.31);p.y+=rain*(1.-fall)*(1.-fall)*2.2;c.a*=mix(1.,smoothstep(0.,.35,fall)*smoothstep(1.,.94,fall),rain);
 gl_Position=VP*vec4(p,1.);float d=gl_Position.w,o=abs(d-focus)/max(focus,1.)*blur,size=s*px/d,big=size+o*px*.006;gl_PointSize=clamp(big,1.2,42.);
 float thin=min(1.,size/1.2);col=vec4(c.rgb,c.a*thin*thin*min(1.,(size*size+1.)/(big*big+1.)*1.6));if(c.a<.004)gl_Position=vec4(2.,2.,2.,1.);}`,
`in vec4 col;out vec4 o;void main(){vec2 q=gl_PointCoord*2.-1.;float r=dot(q,q);if(r>1.)discard;float a=col.a*smoothstep(1.,.35,r);o=vec4(col.rgb*a,a);}`);

// A slice: one distribution cut from solid material. Along it runs the value, its height is the density, and colour starts at `cut`.
const M = 128, ROWS = 64;
const slice = program(`layout(location=0)in vec4 at;layout(location=1)in vec4 place;layout(location=2)in vec4 paint;layout(location=3)in vec4 more;uniform highp sampler2D HT;uniform float flip;out vec3 p,n;out vec4 c;out vec3 k;
float h(int i){return texelFetch(HT,ivec2(clamp(i,0,${M - 1}),int(more.x)),0).r;}
void main(){int i=int(at.x);float dx=place.z/${M - 1}.,y=h(i),s=(h(i+1)-h(i-1))/(2.*dx),b=min(.022,place.w*.3),edge=at.y>.5?1.:0.;
 p=vec3(place.x+(at.x/${M - 1}.-.5)*place.z,edge*y,place.y+at.z*(place.w*.5-(at.w>.5?b:0.)));if(at.y>.5&&at.w<.5)p.y=max(0.,y-b);
 n=abs(at.w-2.)<.5?normalize(vec3(-s,1.,0.)):at.w>.5?normalize(vec3(-s,1.,at.z*1.)):vec3(0.,0.,sign(at.z));c=paint;k=vec3(at.x/${M - 1}.,more.y,more.z);vec3 w=p;w.y*=flip;gl_Position=VP*vec4(w,1.);if(y<.004&&h(i+1)<.004&&h(i-1)<.004)gl_Position=vec4(2.,2.,2.,1.);}`,
`in vec3 p,n,k;in vec4 c;uniform float flip;out vec4 o;${STUDIO}void main(){vec3 N=normalize(n);float a=fwidth(k.x)*.8+.0005,on=k.y<0.?smoothstep(-k.y+a,-k.y-a,k.x):smoothstep(k.y-a,k.y+a,k.x);vec3 m=mix(mix(CLAY,c.rgb,k.z),c.rgb,on);
 vec3 b=lit(p,N,m,.75,eye);b*=mix(.66,1.,smoothstep(0.,.5,p.y));b+=c.rgb*on*.10*smoothstep(.0,1.6,p.y);b=mix(FLOOR,b,c.a);if(flip<0.)b=mix(FLOOR,b,.16*exp(-p.y*1.1));o=vec4(b,1.);}`);

const solid = program(`layout(location=0)in vec3 pos;layout(location=1)in vec3 nor;layout(location=2)in vec4 at;layout(location=3)in vec4 tint;uniform float flip;out vec3 p,n;out vec4 c;
void main(){float r=abs(at.w);vec3 q=at.w>0.?vec3(pos.x*r,pos.y<=1.?pos.y*at.y:at.y+(pos.y-1.)*r,pos.z*r)+vec3(at.x,0.,at.z):(pos-vec3(0.,1.,0.))*r+at.xyz;p=q;n=nor;c=tint;q.y*=flip;gl_Position=VP*vec4(q,1.);}`,
`in vec3 p,n;in vec4 c;uniform float flip;out vec4 o;${STUDIO}void main(){vec3 N=normalize(n);vec3 b=lit(p,N,c.rgb,.8,eye);b=mix(FLOOR,b,c.a);if(flip<0.)b=mix(FLOOR,b,.14*exp(-p.y*.9));o=vec4(b,1.);}`);

const thread = program(`layout(location=0)in vec4 pos;layout(location=1)in vec4 tint;uniform float grow;out vec4 c;void main(){vec3 p=pos.xyz;p.y+=.02*sin(t*1.3+pos.z*9.+p.x*.8);gl_Position=VP*vec4(p,1.);c=tint;c.a*=smoothstep(grow,grow-.05,pos.w);
 c.a*=1.+1.8*exp(-pow((pos.w-fract(t*.12+pos.z*.35))*12.,2.));}`, `in vec4 c;out vec4 o;void main(){o=vec4(c.rgb*c.a,c.a);}`);

const floor = program(`layout(location=0)in vec2 q;out vec3 p;uniform float ground;void main(){p=vec3(q.x*70.,ground,q.y*70.);gl_Position=VP*vec4(p,1.);}`,
`in vec3 p;out vec4 o;${STUDIO}void main(){float d=length(p.xz)*.8;vec3 c=FLOOR*mix(.60,1.,shade(p,vec3(0.,1.,0.)));c=mix(c,FLOOR,smoothstep(9.,20.,d));float far=smoothstep(48.,16.,d);o=vec4(c*far,.93*far);}`);

// post: bloom from a chain of half-sized pictures, then film
const QUAD = `out vec2 uv;void main(){uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(uv*2.-1.,0.,1.);}`;
const down = program(QUAD, `in vec2 uv;uniform sampler2D s;uniform vec2 d;uniform float cut;out vec4 o;void main(){vec3 c=vec3(0.);for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++){float w=(2.-abs(float(x)))*(2.-abs(float(y)))/16.;c+=min(texture(s,uv+vec2(x,y)*d).rgb,vec3(12.))*w;}float l=max(c.r,max(c.g,c.b));if(cut>0.)c*=smoothstep(cut*.4,cut*1.8,l);o=vec4(c,1.);}`);
const up = program(QUAD, `in vec2 uv;uniform sampler2D s;uniform vec2 d;out vec4 o;void main(){vec3 c=vec3(0.);for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)c+=texture(s,uv+vec2(x,y)*d*1.3).rgb*(2.-abs(float(x)))*(2.-abs(float(y)))/16.;o=vec4(c,1.);}`);
const film = program(QUAD, `in vec2 uv;uniform sampler2D s,b;uniform float glow;uniform vec2 res;out vec4 o;float r(vec2 p){return fract(sin(dot(p,vec2(12.99,78.23)))*43758.5);}
void main(){vec3 c=texture(s,uv).rgb;c+=max(texture(b,uv).rgb,vec3(0.))*glow;c=max(c,vec3(0.));c/=pow(1.+pow(c,vec3(5.)),vec3(.2));c=pow(clamp(c,0.,1.),vec3(1./2.2));vec2 q=uv-.5;c*=1.-.10*dot(q,q);c+=(r(uv*res+fract(t)*61.)-.5)*.010;o=vec4(c,1.);}`);

// geometry --------------------------------------------------------------------------------------------
const buffer = (data, target = gl.ARRAY_BUFFER, use = gl.STATIC_DRAW) => { const b = gl.createBuffer(); gl.bindBuffer(target, b); gl.bufferData(target, data, use); return b; };
const attr = (b, loc, n, stride = 0, off = 0, div = 0, type = gl.FLOAT) => { gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, n, type, type !== gl.FLOAT, stride, off); gl.vertexAttribDivisor(loc, div); };
const vao = fn => { const v = gl.createVertexArray(); gl.bindVertexArray(v); fn(); gl.bindVertexArray(null); return v; };
const rand = (s => () => { s |= 0; s = s + 0x6D2B79F5 | 0; let x = Math.imul(s ^ s >>> 15, 1 | s); x = x + Math.imul(x ^ x >>> 7, 61 | x) ^ x; return ((x ^ x >>> 14) >>> 0) / 4294967296; })(11);

// points: two poses and two colours per point, so any picture can turn into any other
const seeds = Float32Array.from({length: COUNT}, rand);
let pose = [new Float32Array(COUNT * 4), new Float32Array(COUNT * 4)], paint = [new Float32Array(COUNT * 4), new Float32Array(COUNT * 4)];
for (let i = 0; i < COUNT; i++) pose[0].set([(rand() - .5) * 30, rand() * 9, (rand() - .5) * 16, .012], i * 4); pose[1].set(pose[0]);
const DYN = gl.DYNAMIC_DRAW, AB = gl.ARRAY_BUFFER, bp = pose.map(x => buffer(x, AB, DYN)), bc = paint.map(x => buffer(x, AB, DYN));
const vDust = vao(() => { attr(bp[0], 0, 4); attr(bp[1], 1, 4); attr(bc[0], 2, 4); attr(bc[1], 3, 4); attr(buffer(seeds), 4, 1); });

// lathe a profile of [radius, height] into a rounded solid
const lathe = (prof, seg) => { const v = [], ix = []; prof.forEach(([r, y], j) => { const a = prof[Math.max(0, j - 1)], b = prof[Math.min(prof.length - 1, j + 1)], dr = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dr, dy) || 1; for (let i = 0; i <= seg; i++) { const w = i / seg * 6.2831853, c = Math.cos(w), s = Math.sin(w); v.push(r * c, y, r * s, dy / l * c, -dr / l, dy / l * s); if (j && i) { const q = seg + 1, n = j * q + i; ix.push(n, n - 1, n - q, n - 1, n - q - 1, n - q); } } }); return [new Float32Array(v), new Uint32Array(ix)]; };
const solidOf = (prof, seg) => { const [v, ix] = lathe(prof, seg), inst = gl.createBuffer(); let n = ix.length, count = 0; const a = vao(() => { const b = buffer(v); attr(b, 0, 3, 24, 0); attr(b, 1, 3, 24, 12); attr(inst, 2, 4, 32, 0, 1); attr(inst, 3, 4, 32, 16, 1); buffer(ix, gl.ELEMENT_ARRAY_BUFFER); }); return {set(d) { count = d.length / 8; gl.bindBuffer(AB, inst); gl.bufferData(AB, d, DYN); }, draw() { if (count) { gl.bindVertexArray(a); gl.drawElementsInstanced(gl.TRIANGLES, n, gl.UNSIGNED_INT, 0, count); } }}; };
const arc = (n, r, y0) => Array.from({length: n + 1}, (_, i) => [r * Math.cos(i / n * Math.PI / 2), y0 + r * Math.sin(i / n * Math.PI / 2)]);
const rods = solidOf([[1, 0], [1, 1], ...arc(6, 1, 1).slice(1)], 20), balls = solidOf(Array.from({length: 15}, (_, i) => [Math.sin(i / 14 * Math.PI), 1 - Math.cos(i / 14 * Math.PI)]), 20);

// slices share one strip; their heights live in a texture so every shape can melt into the next
const heights = gl.createTexture(), HN = new Float32Array(M * ROWS), HG = new Float32Array(M * ROWS); gl.bindTexture(gl.TEXTURE_2D, heights); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.R32F, M, ROWS); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
const slices = (() => { const v = [], ix = [], strip = (a, b) => { const o = v.length / 4; for (let i = 0; i < M; i++) v.push(i, ...a, i, ...b); for (let i = 0; i < M - 1; i++) { const q = o + i * 2; ix.push(q, q + 2, q + 1, q + 1, q + 2, q + 3); } };
  strip([0, 1, 0], [1, 1, 0]); strip([1, 1, 0], [1, 1, 1]); strip([1, 1, 2], [1, -1, 2]); strip([1, -1, 1], [1, -1, 0]); strip([1, -1, 0], [0, -1, 0]);
  const inst = gl.createBuffer(), a = vao(() => { attr(buffer(new Float32Array(v)), 0, 4); attr(inst, 1, 4, 48, 0, 1); attr(inst, 2, 4, 48, 16, 1); attr(inst, 3, 4, 48, 32, 1); buffer(new Uint16Array(ix), gl.ELEMENT_ARRAY_BUFFER); }); let n = 0;
  return {set(list) { n = list.length; const d = new Float32Array(n * 12); list.forEach((r, i) => d.set(r, i * 12)); gl.bindBuffer(AB, inst); gl.bufferData(AB, d, DYN); }, draw() { if (n) { gl.bindVertexArray(a); gl.drawElementsInstanced(gl.TRIANGLES, ix.length, gl.UNSIGNED_SHORT, 0, n); } }}; })();
const blank = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, blank); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
const bLine = [gl.createBuffer(), gl.createBuffer()], vLine = vao(() => { attr(bLine[0], 0, 4); attr(bLine[1], 1, 4); }), vFloor = vao(() => attr(buffer(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])), 0, 2)), vNone = gl.createVertexArray();
let nLine = 0;

// targets ---------------------------------------------------------------------------------------------
let W = 0, H = 0, ms, hdr, mips = [], sharp = Math.min(devicePixelRatio || 1, 1.75);
const picture = (w, h) => { const x = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, x); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, x, 0); return {x, f, w, h, free() { gl.deleteTexture(x); gl.deleteFramebuffer(f); }}; };
function resize() { const w = Math.max(2, Math.round(innerWidth * sharp)), h = Math.max(2, Math.round(innerHeight * sharp)); if (w === W && h === H) return; W = canvas.width = w; H = canvas.height = h; [hdr, ...mips].forEach(m => m?.free()); if (ms) { gl.deleteFramebuffer(ms.f); ms.r.forEach(r => gl.deleteRenderbuffer(r)); }
  hdr = picture(w, h); mips = Array.from({length: 6}, (_, i) => picture(Math.max(2, w >> i + 1), Math.max(2, h >> i + 1))); const f = gl.createFramebuffer(), r = [gl.createRenderbuffer(), gl.createRenderbuffer()]; gl.bindFramebuffer(gl.FRAMEBUFFER, f);
  [[gl.RGBA16F, gl.COLOR_ATTACHMENT0], [gl.DEPTH_COMPONENT24, gl.DEPTH_ATTACHMENT]].forEach(([k, at], i) => { gl.bindRenderbuffer(gl.RENDERBUFFER, r[i]); gl.renderbufferStorageMultisample(gl.RENDERBUFFER, 4, k, w, h); gl.framebufferRenderbuffer(gl.FRAMEBUFFER, at, gl.RENDERBUFFER, r[i]); }); ms = {f, r}; }

// light and night: the same studio with the lamps turned down
const LOOK = {light: {CLAY: [.74, .76, .81], FLOOR: [.845, .872, .93], SKY: [.90, .92, .97], INKED: [.07, .073, .092]}, dark: {CLAY: [.10, .107, .13], FLOOR: [.0068, .0078, .011], SKY: [.038, .043, .060], INKED: [.56, .59, .66]}};
let tone = LOOK.light; const SM = 2048, dark = gl.createTexture(), darkF = gl.createFramebuffer(); gl.bindTexture(gl.TEXTURE_2D, dark); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT32F, SM, SM); for (const [a, b] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b);
gl.bindFramebuffer(gl.FRAMEBUFFER, darkF); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, dark, 0); gl.drawBuffers([gl.NONE]); gl.readBuffer(gl.NONE);
const SUNDIR = unit([-.52, .78, .46]), R = 11, box = new Float32Array([1 / R, 0, 0, 0, 0, 1 / R, 0, 0, 0, 0, -1 / 30, 0, 0, 0, -1, 1]);

// state that moves ------------------------------------------------------------------------------------
const ease = x => x * x * (3 - 2 * x), cam = {eye: [9, 4, 15], at: [0, 3, 0], fov: .62, shift: [0, 0], focus: 14, blur: 1, grow: 0, glow: 1, rain: 0}, goal = structuredClone(cam), vel = {};
const mouse = [0, 0, 0, 0]; let k = 1, turn = 1, rod = {now: [], to: []}, ball = {now: [], to: []}, cut = {now: [], to: []}, labels = [], VP = new Float32Array(16), eye = [0, 0, 1], before = 0, clock = 0, spun = [0, 0], frames = 0;
function chase(key, dt, stiff) { const a = cam[key], b = goal[key], w = Math.exp(-stiff * dt); if (typeof a === 'number') { const v = vel[key] ??= 0, x = a - b, j = (v + stiff * x) * dt; vel[key] = (v - stiff * j) * w; cam[key] = b + (x + j) * w; } else { const v = vel[key] ??= a.map(() => 0); a.forEach((_, i) => { const x = a[i] - b[i], j = (v[i] + stiff * x) * dt; v[i] = (v[i] - stiff * j) * w; a[i] = b[i] + (x + j) * w; }); } }
const glide = (now, to, dt, s = 7) => { const w = 1 - Math.exp(-s * dt); for (let i = 0; i < to.length; i++) now[i] += (to[i] - now[i]) * w; };

/** Freeze the points where they are, then send them to the next picture. */
function gather(put) { for (let i = 0; i < COUNT; i++) { const x = Math.min(1, Math.max(0, k * 1.7 - seeds[i] * .7)), e = ease(x); for (let j = i * 4; j < i * 4 + 4; j++) { pose[0][j] += (pose[1][j] - pose[0][j]) * e; paint[0][j] += (paint[1][j] - paint[0][j]) * e; } }
  const p = [0, 0, 0, .015], c = [0, 0, 0, 0]; for (let i = 0; i < COUNT; i++) { c[3] = 0; put?.(i, p, c, seeds[i]); if (!put || !c[3]) { p[0] = pose[0][i * 4]; p[1] = pose[0][i * 4 + 1]; p[2] = pose[0][i * 4 + 2]; } pose[1].set(p, i * 4); paint[1].set(c, i * 4); }
  [[bp[0], pose[0]], [bp[1], pose[1]], [bc[0], paint[0]], [bc[1], paint[1]]].forEach(([b, d]) => { gl.bindBuffer(AB, b); gl.bufferSubData(AB, 0, d); }); k = 0; }
const flatten = list => { const o = new Float32Array(list.length * 8); list.forEach((r, i) => o.set(r, i * 8)); return o; };
const matchUp = (s, list, rise) => { s.to = list.map(r => Float32Array.from(r)); s.now = s.to.map((r, i) => { const old = s.now[i]; if (old) return old; const x = r.slice(); if (rise) x[1] = 0; else x[3] = -.001; return x; }); };

/** Show a scene: any of cam, slices, rods, balls, threads, points. Missing parts leave the stage.
 *  A slice is {h: heights along it, x, z, width, thick, tint: [r, g, b], show, cut: where colour starts, 0 to 1 (negative: where it ends), wash: colour before it}. */
function scene(s) { Object.assign(goal, structuredClone({blur: 1, shift: [0, 0], glow: 1, rain: s.rain || 0}), structuredClone(s.cam || {}));
  const list = (s.slices || []).slice(0, ROWS); HG.fill(0); list.forEach((q, i) => HG.set(q.h, i * M));
  cut.to = list.map((q, i) => Float32Array.of(q.x || 0, q.z, q.width, q.thick ?? .12, ...q.tint, q.show ?? 1, i, q.cut ?? 0, q.wash ?? 0, 0)); while (cut.to.length < cut.now.length) cut.to.push(cut.now[cut.to.length].slice()); cut.now = cut.to.map((r, i) => cut.now[i] || r.slice()); cut.now.forEach((r, i) => { if (r[9] < 0 !== cut.to[i][9] < 0) r[9] = cut.to[i][9]; });   // the sign says which side is coloured, so it cannot glide
  matchUp(rod, s.rods || [], true); matchUp(ball, s.balls || [], false);
  if (s.points !== undefined) gather(s.points);
  if (s.threads) { nLine = s.threads.pos.length / 4; gl.bindBuffer(AB, bLine[0]); gl.bufferData(AB, s.threads.pos, DYN); gl.bindBuffer(AB, bLine[1]); gl.bufferData(AB, s.threads.tint, DYN); if (!s.keep) { cam.grow = 0; vel.grow = 0; } goal.grow = 1.1; } else { goal.grow = 0; }
  if (still) { for (const q in goal) cam[q] = structuredClone(goal[q]); HN.set(HG); cut.now = cut.to.map(r => r.slice()); rod.now = rod.to.map(r => r.slice()); ball.now = ball.to.map(r => r.slice()); k = 1; } }
const project = p => { const m = VP, w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15]; return [(1 + (m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12]) / w) / 2 * innerWidth, (1 - (m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13]) / w) / 2 * innerHeight, w]; };
/** Where a screen point meets the plane z. */
function unproject(x, y, z = 0) { const f = unit(sub(aim, eye)), r = unit(cross(f, [0, 1, 0])), u = cross(r, f), h = Math.tan(cam.fov / 2), a = (x / innerWidth * 2 - 1 - cam.shift[0]) * h * innerWidth / innerHeight, b = (1 - y / innerHeight * 2 - cam.shift[1]) * h, d = f.map((v, i) => v + r[i] * a + u[i] * b), n = (z - eye[2]) / d[2]; return [eye[0] + d[0] * n, eye[1] + d[1] * n]; }
let aim = [0, 0, 0], pace = 5;

function step(dt) { if (!still) clock += dt;
  ['eye', 'at', 'fov', 'shift', 'focus', 'blur', 'glow', 'rain'].forEach(q => chase(q, dt, 2.6)); chase('grow', dt, goal.grow ? 1.9 : 6); k = Math.min(1, k + dt / 1.7); cut.now.forEach((r, i) => glide(r, cut.to[i], dt, 5)); glide(HN, HG, dt, pace);
  rod.now.forEach((r, i) => glide(r, rod.to[i], dt, 10)); ball.now.forEach((r, i) => glide(r, ball.to[i], dt, 8)); mouse[2] += (mouse[0] - mouse[2]) * dt * 3; mouse[3] += (mouse[1] - mouse[3]) * dt * 3; spun[0] *= Math.exp(-dt * (held ? 0 : 1.6)); spun[1] *= Math.exp(-dt * (held ? 0 : 1.6));
}
function frame(now) { if (!api.ok) return; requestAnimationFrame(frame); if (document.hidden) return; step(Math.min(.05, (now - before) / 1000 || .016)); before = now; resize(); frames++;
  const o = sub(cam.eye, cam.at), a = (still ? 0 : mouse[2] * .10 * cam.fov / .42) + spun[0] + (still ? 0 : Math.sin(clock * .13) * .018), ca = Math.cos(a), sa = Math.sin(a), len = Math.hypot(...o); eye = [cam.at[0] + o[0] * ca + o[2] * sa, Math.max(.25, cam.at[1] + o[1] + ((still ? 0 : mouse[3] * .05) + spun[1]) * len), cam.at[2] + o[2] * ca - o[0] * sa]; aim = cam.at;
  VP = mul(lens(cam.fov, W / H, cam.shift[0], cam.shift[1], len), look(eye, cam.at));
  const mid = [cam.at[0], 1.2, cam.at[2]], LP = mul(box, look(mid.map((v, i) => v + SUNDIR[i] * 30), mid)); let view = VP;
  const use = p => { gl.useProgram(p.p); gl.uniformMatrix4fv(p.u.VP, false, view); for (const q in tone) p.u[q] && gl.uniform3fv(p.u[q], tone[q]); if (p.u.dark) { gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, view === VP ? dark : blank); gl.uniform1i(p.u.dark, 2); gl.uniformMatrix4fv(p.u.LP, false, LP); } p.u.eye && gl.uniform3fv(p.u.eye, eye); p.u.t && gl.uniform1f(p.u.t, clock); return p.u; };
  rods.set(flatten(rod.now)); slices.set(cut.now); gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, heights); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, M, ROWS, gl.RED, gl.FLOAT, HN); balls.set(flatten(ball.now));
  const solids = flip => { { const u = use(slice); gl.uniform1i(u.HT, 3); gl.uniform1f(u.flip, flip); slices.draw(); } const u = use(solid); gl.uniform1f(u.flip, flip); rods.draw(); balls.draw(); };
  gl.enable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.depthMask(true); gl.bindFramebuffer(gl.FRAMEBUFFER, darkF); gl.viewport(0, 0, SM, SM); gl.clear(gl.DEPTH_BUFFER_BIT); view = LP; solids(1); view = VP;
  gl.bindFramebuffer(gl.FRAMEBUFFER, ms.f); gl.viewport(0, 0, W, H); gl.clearColor(...tone.FLOOR, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.enable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.depthMask(true);
  solids(-1); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.clear(gl.DEPTH_BUFFER_BIT); { const u = use(floor); gl.uniform1f(u.ground, 0); gl.bindVertexArray(vFloor); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); }
  gl.disable(gl.BLEND); solids(1); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
  if (nLine && cam.grow > .02) { const u = use(thread); gl.uniform1f(u.grow, cam.grow); gl.bindVertexArray(vLine); gl.drawArrays(gl.LINES, 0, nLine); }
  { const u = use(dust); gl.uniform1f(u.k, k); gl.uniform1f(u.rain, still ? 0 : cam.rain); gl.uniform1f(u.px, H / Math.tan(cam.fov / 2)); gl.uniform1f(u.focus, cam.focus); gl.uniform1f(u.blur, cam.blur); gl.bindVertexArray(vDust); gl.drawArrays(gl.POINTS, 0, COUNT); }
  gl.bindFramebuffer(gl.READ_FRAMEBUFFER, ms.f); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, hdr.f); gl.blitFramebuffer(0, 0, W, H, 0, 0, W, H, gl.COLOR_BUFFER_BIT, gl.NEAREST); gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.bindVertexArray(vNone);
  const pass = (p, from, to, more) => { gl.bindFramebuffer(gl.FRAMEBUFFER, to ? to.f : null); gl.viewport(0, 0, to ? to.w : W, to ? to.h : H); gl.useProgram(p.p); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, from.x); gl.uniform1i(p.u.s, 0); p.u.d && gl.uniform2f(p.u.d, 1 / from.w, 1 / from.h); more?.(p.u); gl.drawArrays(gl.TRIANGLES, 0, 3); };
  mips.forEach((m, i) => pass(down, i ? mips[i - 1] : hdr, m, u => gl.uniform1f(u.cut, i ? 0 : 1.05))); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); for (let i = mips.length - 1; i; i--) pass(up, mips[i], mips[i - 1]); gl.disable(gl.BLEND);
  pass(film, hdr, null, u => { gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, mips[0].x); gl.uniform1i(u.b, 1); gl.uniform1f(u.glow, .10 * cam.glow); gl.uniform2f(u.res, W, H); gl.uniform1f(u.t, clock); });
  const put = []; for (const l of labels) { let [x, y, w] = project(l.at()); if (l.room) { const [wide, tall, way] = l.room; for (const p of put) if (Math.abs(p[0] - x) < (p[2] + wide) / 2 && Math.abs(p[1] - y) < tall) y = p[1] + way * tall; put.push([x, y, wide]); } l.el.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; l.el.style.opacity = w > 0 ? '' : 0; } }
let held = false;
addEventListener('pointermove', e => { mouse[0] = e.clientX / innerWidth * 2 - 1; mouse[1] = e.clientY / innerHeight * 2 - 1; if (held) { spun[0] -= e.movementX * .005; spun[1] = Math.max(-.3, Math.min(.5, spun[1] + e.movementY * .003)); } });
canvas.addEventListener('pointerdown', e => { if (!canvas.dataset.lock) held = true; }); addEventListener('pointerup', () => held = false);
const api = {ok: true, skip(seconds) { for (let i = 0; i < seconds * 30; i++) step(1 / 30); }, M, pace(v) { pace = v; }, tone(name) { tone = LOOK[name]; }, COUNT, scene, project, unproject, label(list) { labels = list; }, get frames() { return frames; }};
canvas.addEventListener('webglcontextlost', () => {
  Object.assign(api, fallback());
  dispatchEvent(new Event('studio-flat'));
}, {once:true});
requestAnimationFrame(frame);
return api;
} catch (error) {
  console.warn('Studio graphics unavailable', error);
  return fallback();
}
})();
