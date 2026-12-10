// Original optical bath: analytic inverse advection of a marbled mica sheet
// around two counter-rotating cores; viscous memory is shared with the CPU path.
function pearlBath(canvas,guard,swatches) {
 const halo=[guard.x/W,guard.y/H,guard.rx/W,guard.ry/H];
 const oil={suspension:.33,velocity:0,offset:0,t:0,last:-1};
 const rgb = value=>value.split(",").map(n=>Number(n)/255);
 let device=null,readCore=null,resizeFilm=null,kind="canvas2d",lastDraw=-1;
 let budgetEMA=1/60,level=1,held=0;
 const phone=matchMedia("(max-width:650px)").matches;
 function fallback(c){
  const g=c.getContext("2d",{alpha:true});c.width=315;c.height=440;
  readCore=()=>g.getImageData(Math.round(halo[0]*c.width),Math.round(halo[1]*c.height),1,1).data[3];
  return state=>{
   const {suspension:k,offset:v,t}=oil,w=c.width,h=c.height;
   g.clearRect(0,0,w,h);
   // Translucent folded ribbons at different densities. Their shared streamline
   // tangent makes them read as oil rather than disconnected drifting specks.
   for(let band=0;band<3;band++) {
    const tint=swatches[(band+1)%swatches.length],sediment=h*(.82-k*.35);
    for(let j=0;j<67;j++){
     const u=j/67, start=sediment+h*(u-.57)*(.31+.66*k),drift=v*14+Math.sin(t*.23+band)*6;
     g.beginPath(); g.moveTo(-18,start);
     g.bezierCurveTo(w*.24+drift,start-42*Math.sin(u*3+band),w*.17,start-88*k,w*.45,start+22*Math.sin(u*5+t*.15));
     g.bezierCurveTo(w*.66+drift*.5,start+61*Math.sin(u*4+band),w*.58,start-48,w+15,start+30*Math.sin(u*5+band));
     g.lineWidth=.5+(1-u)*1.4;
     g.strokeStyle="rgba("+tint+","+(Math.pow(.5+.5*Math.cos(j*.74+band),2)*.19+.024)+")";g.stroke();
    }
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
uniform vec3 rose,gold,lilac;
float hash(vec2 p){vec3 v=fract(p.xyx*vec3(.1031,.0973,.1099));v+=dot(v,v.yzx+31.19);return fract((v.x+v.y)*v.z);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);}
vec2 fold(vec2 p,vec2 c,float spin,float extent){
 vec2 d=p-c;float a=spin*exp(-dot(d,d)/extent);float s=sin(a),b=cos(a);
 return c+mat2(b,s,-s,b)*d;
}
void main(){
 vec2 uv=vec2(gl_FragCoord.x/resolution.x,1.-gl_FragCoord.y/resolution.y);
 float k=flow.y,t=flow.x;vec2 p=uv*vec2(1.,1.3968);
 float h=uv.y+.14*tilt.x*(uv.x-.5)+.033*sin(uv.x*9.+flow.z);
 // Settled mica pools at the lower end. A gesture suspends the pigment
 // throughout the chamber before a longer exponential settling time.
 float bed=smoothstep(.67-.58*k,.81-.20*k,h);
 vec2 q=p+vec2(0.,-.09*t)-.035*tilt;
 q=fold(q,vec2(.30,.77-.09*t+.08*sin(flow.z)),2.4+2.9*k+flow.z,.089);
 q=fold(q,vec2(.72,.92-.09*t+.06*cos(flow.z)),-2.5-2.7*k-flow.z*.6,.085);
 float warp=noise(q*3.5+vec2(t*.09,0.));
 float strata=q.y+.075*sin(q.x*12.+warp*4.)+.11*warp+.027*noise(q*13.);
 float fil=.5+.5*cos(76.*strata+5.*noise(q*7.));
 // Pigment blooms and breaks ridges: a mica slurry is not a stack of perfect sine rings.
 float cloud=noise(q*8.+vec2(3.3*warp,0.));
 float satin=(.15+.85*pow(fil,1.8))*(.18+.52*noise(q*vec2(6,29))+.48*cloud);
 float vein=.5+.5*cos(272.*strata+8.*noise(q*18.));vein*=vein;
 vec2 grainUV=p*vec2(420.)+q*8.;float micro=hash(floor(grainUV));
 float mica=pow(micro,7.)*smoothstep(.18,1.,abs(sin(micro*16.+tilt.x*3.+flow.z)));
 float ink=bed*(.11+.62*satin+.13*vein+.38*mica)*(.53+.79*cloud)+(.07+.16*k)*satin;
 float path=uv.x*.78+uv.y*.51+tilt.x*.40-tilt.y*.25;
 float spec=pow(max(0.,cos(path*7.6)),10.);
 vec3 spectrum=.54+.46*cos(6.283*(path*1.65+vec3(.02,.35,.68)));
 vec3 pigment=mix(lilac,rose,smoothstep(.25,.75,warp));
 pigment=mix(pigment,gold,clamp(satin*.86+vein*.18,0.,1.));
 pigment=mix(pigment,spectrum,.095+spec*.20);
 pigment+=mica*.36+spec*.12;
 vec2 d=(uv-guard.xy)/guard.zw;float zone=smoothstep(1.,1.62,length(d));
 float a=zone*clamp(ink*.76+spec*.13,0.,.82);
 color=vec4(pigment,a);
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
  for(const [idx,name] of ["rose","gold","lilac"].entries()) gl.uniform3fv(u(name),rgb(swatches[idx%swatches.length]));
  gl.viewport(0,0,c.width,c.height);
  readCore=()=>{const px=new Uint8Array(4);gl.readPixels(Math.round(halo[0]*c.width),Math.round((1-halo[1])*c.height),1,1,gl.RGBA,gl.UNSIGNED_BYTE,px);return px[3];};
  return state=>{gl.uniform2f(ut,state.yaw/28,state.pitch/20);gl.uniform4f(uf,oil.t,oil.suspension,oil.offset,0);gl.drawArrays(gl.TRIANGLES,0,3);};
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
   oil.suspension=Math.min(1,oil.suspension*Math.exp(-dt/5.0)+stress*.60+shake*.9);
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
  info(){return {backend:kind,renderScale:level,suspension:oil.suspension,advection:oil.offset};}
 };
}
