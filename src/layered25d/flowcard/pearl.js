// Translucent optical fluid: only advected mica grains scatter light.
function pearlBath(canvas,guard) {
 const halo=[guard.x/W,guard.y/H,guard.rx/W,guard.ry/H];
 const oil={suspension:.27,velocity:0,offset:0,t:0,jolt:0};

 let device=null,readCore=null,resizeFilm=null,kind="canvas2d",lastDraw=-1;
 let budgetEMA=1/60,level=1,held=0;
 const phone=matchMedia("(max-width:650px)").matches;
 function fallback(c){
  const g=c.getContext("2d",{alpha:true});c.width=315;c.height=440;
  readCore=()=>g.getImageData(Math.round(halo[0]*c.width),Math.round(halo[1]*c.height),1,1).data[3];
  let seed=19139;
  const rng=()=>((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
  const powder=Array.from({length:1950},()=>[rng(),rng(),rng(),rng()]);
  return state=>{
   const {suspension:k,offset:v,t}=oil,w=c.width,h=c.height;
   g.clearRect(0,0,w,h);
   const sweep=.36-state.yaw*.016+state.pitch*.014;
   const prism=g.createLinearGradient(0,0,w,h*.52);
   const at=(x,a)=>prism.addColorStop(Math.max(0,Math.min(1,sweep+x)),a);
   at(-.12,"#d779ff00");at(-.075,"#f4a6ff43");at(-.03,"#8cb3ff3b");
   at(.018,"#9bfeff45");at(.060,"#ffcfc731");at(.12,"#ffd8b700");
   g.fillStyle=prism;g.fillRect(0,0,w,h);
   const s=Math.sin(t*.54),xShift=state.yaw*.0023;
   for(let i=0;i<powder.length;i++) {
    const [u,jitter,size,tint]=powder[i];
    const x=((u+xShift+.036*Math.sin(jitter*14+t+v)+1)%1);
    const lift=Math.min(.71,.077+k*.65);
    const stream=Math.sin(9*x+jitter*3-v+t*.14)*lift*.16;
    const y=.80-lift*jitter+stream+Math.sin(jitter*8+s*.7)*lift*.11;
    const power=(.070+k*.83)*(.3+.7*size)*(.35+.65*Math.pow(.5+.5*Math.cos(t*1.3+tint*46+state.yaw*.091),5));
    g.fillStyle="rgba("+(tint<.48?"203,224,255":tint<.86?"232,190,252":"255,235,217")+","+power+")";
    g.fillRect(x*w,y*h,.3+size*.82,.32+size*.60);
   }
   g.save();g.translate(halo[0]*w,halo[1]*h);g.scale(halo[2]*w,halo[3]*h);
   const feather=g.createRadialGradient(0,0,1,0,0,1.6);feather.addColorStop(0,"#000");feather.addColorStop(1,"#0000");
   g.globalCompositeOperation="destination-out";g.fillStyle=feather;g.fillRect(-2,-2,4,4);g.restore();
  };
 }
 function gpu(c){
  const gl=c.getContext("webgl2",{alpha:true,depth:false,stencil:false,antialias:false,premultipliedAlpha:false,powerPreference:"low-power"});
  if(!gl)return null;
  // Pick an actual display-size drawing buffer; retain single small mobile pass.
  const cssWidth=Math.min(600,Math.max(200,(c.getBoundingClientRect().width||410)*(phone?.76:1)));
  c.width=Math.round(cssWidth);c.height=Math.round(cssWidth*H/W);
  const vertex=`#version 300 es
  void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0,1);}`;
  const frag=`#version 300 es
precision highp float;
out vec4 color;
uniform vec2 resolution,tilt;
uniform vec4 flow,guard;
float hash(vec2 p){vec3 v=fract(p.xyx*vec3(.1031,.0973,.1099));v+=dot(v,v.yzx+31.19);return fract((v.x+v.y)*v.z);}
vec2 twist(vec2 p,vec2 center,float moment,float radius){
 vec2 d=p-center;
 float a=moment*exp(-dot(d,d)/radius);
 return center+mat2(cos(a),sin(a),-sin(a),cos(a))*d;
}
float dust(vec2 p,float spacing,float seed,float angle){
 vec2 cell=floor(p*spacing);
 float n=hash(cell+seed);
 vec2 site=vec2(.22+.56*n,.22+.56*hash(cell+19.+seed));
 vec2 d=fract(p*spacing)-site;
 float r=.043+.125*n*n;
 float aa=min(.21,spacing/resolution.x*.37);
 float spot=1.-smoothstep(r,r+aa,length(d*vec2(.90,1.12)));
 float flash=.24+.76*pow(.5+.5*cos(angle+n*31.4),4.);
 return spot*flash*smoothstep(.05,.52,n);
}
void main(){
 vec2 uv=vec2(gl_FragCoord.x/resolution.x,1.-gl_FragCoord.y/resolution.y);
 float k=flow.y,t=flow.x,burst=flow.w;
 vec2 p=uv*vec2(1.,1.3968);
 vec2 q=twist(p,vec2(.31,.91-.34*k),k*2.9+flow.z*.45+burst*1.8,.074);
 q=twist(q,vec2(.74,.89-.17*k),-k*2.7-flow.z*.58-burst*1.65,.059);
 q-=vec2(.07*sin(flow.z),.08*t);
 vec2 r=twist(p,vec2(.60,1.02-.31*k),-2.2*k+flow.z*.31,.088);
 r-=vec2(.09*tilt.x,.051*t);
 // A dilute suspension over a narrow sediment bed, then transient streamwise
 // concentration. Density modulates discrete grains, never an opaque stripe.
 float bed=exp(-pow((uv.y-.786+.052*tilt.x*(uv.x-.5))/(.040+.244*k),2.));
 float lanes=.5+.5*cos(q.y*34.+q.x*2.6+sin(r.x*7.)*2.8);
 float plume=(.055+.33*lanes+.79*burst*pow(lanes,3.2))*smoothstep(.12,.59,uv.y+.40*k);
 float density=(.059+.40*k)*bed+plume*k*.58;
 float m=dust(q,150.,1.,tilt.x*2.8+tilt.y*1.7+flow.z+t*.22);
 float n=dust(r,213.,37.,tilt.x*4.-tilt.y*1.6+t*.17);
 float mica=clamp(density*(m*.77+n*.83),0.,.78);
 float zone=smoothstep(1.,1.62,length((uv-guard.xy)/guard.zw));
 // A single separated diffraction lobe moving with incidence; the source
 // image remains untinted in the middle of the optical window.
 float g=uv.x*.83+uv.y*.42- .37*tilt.x+.27*tilt.y;
 float shift=g-.48;
 vec3 spectral=exp(-pow((vec3(shift)-vec3(.059,.016,-.040))/vec3(.029,.042,.040),vec3(2.)));
 vec3 white=vec3(.81,.85,1.);
 vec3 pearl=mix(white,vec3(1.,.84,.96),smoothstep(.30,.63,q.x+.16*sin(r.x*12.)));
 float edge=.20+.80*smoothstep(.15,.45,abs(uv.x-.5));
 float film=length(spectral)*.15*edge;
 vec3 rgb=(pearl*mica+(.46+.54*spectral)*film)/max(1e-4,mica+film);
 color=vec4(clamp(rgb,0.,1.),zone*min(.84,mica+film));
}`;
  const prog=gl.createProgram();
  for(const [type,source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,frag]]){
   const shader=gl.createShader(type);gl.shaderSource(shader,source);gl.compileShader(shader);
   if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));
   gl.attachShader(prog,shader);gl.deleteShader(shader);
  }
  gl.linkProgram(prog);
  if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(prog));
  gl.useProgram(prog);
  const u=name=>gl.getUniformLocation(prog,name),ut=u("tilt"),uf=u("flow"),ur=u("resolution");
  resizeFilm=factor=>{
   c.width=Math.round(cssWidth*factor);c.height=Math.round(c.width*H/W);
   gl.viewport(0,0,c.width,c.height);gl.uniform2f(ur,c.width,c.height);
  };
  gl.uniform2f(u("resolution"),c.width,c.height);gl.uniform4fv(u("guard"),halo);
  gl.viewport(0,0,c.width,c.height);
  readCore=()=>{const px=new Uint8Array(4);gl.readPixels(Math.round(halo[0]*c.width),Math.round((1-halo[1])*c.height),1,1,gl.RGBA,gl.UNSIGNED_BYTE,px);return px[3];};
  return state=>{gl.uniform2f(ut,state.yaw/28,state.pitch/20);gl.uniform4f(uf,oil.t,oil.suspension,oil.offset,oil.jolt);gl.drawArrays(gl.TRIANGLES,0,3);};
 }
 function dropToCPU(){
  const copy=canvas.cloneNode(false);canvas.replaceWith(copy);canvas=copy;
  kind="canvas2d";resizeFilm=null;device=fallback(canvas);lastDraw=-1;
 }
 try{device=gpu(canvas);}catch(err){/* A rejected driver falls back locally. */}
 if(device){kind="webgl2";canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();dropToCPU();});}
 else dropToCPU();
 return {
  update(dt,turn,roll,shake){
   // Only the translucent bath buffer scales. Never reduce portrait, frame
   // or browser resolution. Hysteresis avoids buffer churn on transient stalls.
   if(dt>0&&resizeFilm){
    budgetEMA+=(dt-budgetEMA)*(1-Math.exp(-dt*.9));held+=dt;
    const goal=budgetEMA>1/28?.52:budgetEMA>1/43?.74:1;
    if(held>1.4&&goal!==level){level=goal;resizeFilm(level);held=0;}
   }
   const stress=Math.min(1,Math.abs(turn)/24+Math.abs(roll)/18);
   oil.suspension=Math.min(1,oil.suspension*Math.exp(-dt/4.2)+stress*.20+shake*.95);
   oil.jolt=Math.min(1,oil.jolt*Math.exp(-dt/1.7)+shake*.96);
   oil.velocity=oil.velocity*Math.exp(-dt/1.35)+turn*.043+shake*1.38;
   oil.offset+=dt*oil.velocity;oil.t+=dt*(.08+.95*oil.suspension);
  },
  draw(state){
   if(!device||state.flipped&&state.angle>100)return;
   // Cap a settled chamber at 20 Hz; geometry gestures still run at display refresh.
   if(state.clock-lastDraw<(oil.suspension>.45?(phone?1/24:1/32):1/20)&&lastDraw>=0)return;
   lastDraw=state.clock;device(state);
  },
  inspectFace(state){device(state);return readCore();},
  info(){return {backend:kind,renderScale:level,suspension:oil.suspension,advection:oil.offset,stirring:oil.jolt};}
 };
}
