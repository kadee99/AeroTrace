// Original deterministic aircraft art generator. Run from frontend: node scripts/generate-aircraft.mjs
import { writeFileSync, readFileSync } from 'node:fs'
function aircraftSvg() {
  // Units are illustrative, not a model of a specific certified airframe.
  // x = forward, y = starboard, z = up; all surfaces share one projection.
  const add=(a,b)=>a.map((v,i)=>v+b[i]), sub=(a,b)=>a.map((v,i)=>v-b[i]), mul=(a,s)=>a.map(v=>v*s);
  const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
  const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const unit=a=>mul(a,1/(Math.hypot(...a)||1));
  const cam=unit([.39,.87,.36]), right=unit([cam[1],-cam[0],0]), up=cross(right,cam), light=unit([-.2,-.25,1]);
  const project=p=>[dot(p,right),-dot(p,up)];
  const faces=[];
  const color=(rgb,n)=>{const shade=.61+.35*Math.max(0,dot(n,light))+.09*Math.max(0,dot(n,cam));return '#'+rgb.map(v=>Math.round(Math.min(255,v*shade)).toString(16).padStart(2,'0')).join('')};
  function face(points,rgb,outward,bias=0,flat=false) {
    let normal=unit(cross(sub(points[1],points[0]),sub(points[2],points[0])));
    if(dot(normal,outward)<0)normal=mul(normal,-1);
    if(dot(normal,cam)<-.015)return;
    const depth=points.reduce((s,p)=>s+dot(p,cam),0)/points.length+bias;
    faces.push({depth,points:points.map(project),fill:flat?'#'+rgb.map(v=>v.toString(16).padStart(2,'0')).join(''):color(rgb,normal)});
  }
  const white=[239,242,239], wing=[204,218,226], orange=[209,104,74], dark=[49,72,89], window=[36,59,77];
  function tube(rings,y,z,rgb,n=28){
    const vertex=(r,i)=>[r[0],y+r[1]*Math.cos(i*2*Math.PI/n),z+r[2]*Math.sin(i*2*Math.PI/n)];
    for(let j=0;j<rings.length-1;j++)for(let i=0;i<n;i++){
      const a=(i+.5)*2*Math.PI/n;
      face([vertex(rings[j],i),vertex(rings[j+1],i),vertex(rings[j+1],i+1),vertex(rings[j],i+1)],rgb,[0,Math.cos(a),Math.sin(a)]);
    }
  }
  function prism(top,bottom,rgb){
    const center=top.concat(bottom).reduce((a,p)=>add(a,mul(p,1/(top.length*2))),[0,0,0]);
    const poly=p=>face(p,rgb,sub(p.reduce((a,q)=>add(a,mul(q,1/p.length)),[0,0,0]),center));
    poly(top);poly([...bottom].reverse());
    for(let i=0;i<top.length;i++){let j=(i+1)%top.length;poly([top[i],top[j],bottom[j],bottom[i]])}
  }
  // Low-mounted swept wings. Each nacelle is beneath its local wing plane.
  for(const side of [-1,1]){
    const top=[[24,side*13,-1],[-48,side*13,-1],[-110,side*122,9],[-91,side*127,10],[-45,side*65,4]];
    const bottom=top.map(p=>add(p,[0,0,-3]));
    prism(top,bottom,wing);
    prism([[-110,side*122,9],[-91,side*127,10],[-96,side*132,23],[-104,side*129,23]],[[-110,side*121,9],[-91,side*126,10],[-96,side*131,23],[-104,side*128,23]],orange);
    const wingZ=1, engineZ=-19, engineY=side*46, radius=10;
    if(engineZ+radius>=wingZ-3)throw Error("nacelle must clear wing underside");
    prism([[2,engineY-3,wingZ],[-22,engineY-3,wingZ],[-22,engineY+3,wingZ],[2,engineY+3,wingZ]],[[2,engineY-3,-10],[-22,engineY-3,-10],[-22,engineY+3,-10],[2,engineY+3,-10]],wing);
    tube([[-40,5,5],[-34,8,8],[-25,10,10],[-3,10,10],[5,9,9],[7,7,7]],engineY,engineZ,white,24);
    // Inlet rim and dark recessed fan face, perpendicular to forward axis.
    for(let i=0;i<24;i++){
      const a=i*Math.PI/12,b=(i+1)*Math.PI/12;
      const v=(x,r,t)=>[x,engineY+r*Math.cos(t),engineZ+r*Math.sin(t)];
      face([v(7,7,a),v(7,7,b),v(7,5.8,b),v(7,5.8,a)],wing,[1,0,0],.04);
      face([[6.8,engineY,engineZ],v(6.8,5.8,a),v(6.8,5.8,b)],dark,[1,0,0],.05,true);
      face([v(7,1.7,a),v(7,4.9,a),v(7,4.9,a+.055)], [126,151,165],[1,0,0],.08,true);
    }
    // Horizontal tail.
    const tail=[[-103,side*6,5],[-139,side*7,5],[-161,side*50,10],[-146,side*52,10]];
    prism(tail,tail.map(p=>add(p,[0,0,-2])),wing);
  }
  // Tail fin and fuselage in the same 3D coordinate system.
  prism([[-116,-1.4,8],[-151,-1.4,5],[-150,-1.4,47],[-137,-1.4,48],[-114,-1.4,21]],[[-116,1.4,8],[-151,1.4,5],[-150,1.4,47],[-137,1.4,48],[-114,1.4,21]],orange);
  const body=[[-158,.8,1.5],[-147,4,5],[-133,9,10],[-111,14,14],[-75,15,16],[-20,15,16],[45,15,16],[94,14.8,15.7],[112,13.6,14.5],[126,10,11],[137,6,7],[144,1,2]];
  tube(body,0,0,white,36);
  // Cabin window panels and a thin orange livery stripe lie on the body surface.
  const surface=(x,a,extra=.13)=>{
    let i=body.findIndex((r,j)=>j<body.length-1&&r[0]<=x&&x<=body[j+1][0]);if(i<0)i=0;
    const l=body[i],r=body[i+1],t=(x-l[0])/(r[0]-l[0]);
    return [x,(l[1]+(r[1]-l[1])*t+extra)*Math.cos(a),(l[2]+(r[2]-l[2])*t+extra)*Math.sin(a)];
  };
  function patch(x1,x2,a1,a2,rgb){
    face([surface(x1,a1),surface(x2,a1),surface(x2,a2),surface(x1,a2)],rgb,[0,Math.cos((a1+a2)/2),Math.sin((a1+a2)/2)],.22,true);
  }
  for(let x=-105;x<=98;x+=8.4)patch(x,x+3.6,.19,.42,window);
  for(let x=-121;x<118;x+=4)patch(x,x+4,-.34,-.22,orange);
  patch(111,124,.33,.64,window);patch(125,131,.36,.58,window);
  faces.sort((a,b)=>a.depth-b.depth);
  const n=v=>v.toFixed(2).replace(/\.?0+$/,'')||'0';
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-205 -105 410 210" role="img" aria-label="Illustrative twin-engine swept-wing passenger jet"><g stroke-linejoin="round">'+faces.map(f=>'<path d="M'+f.points.map(p=>p.map(n).join(' ')).join('L')+'Z" fill="'+f.fill+'" stroke="'+f.fill+'" stroke-width=".35"/>').join('')+'</g></svg>\n';
}
const target = new URL('../public/aircraft.svg',import.meta.url)
const svg = aircraftSvg()
if(process.argv.includes('--check')) { if(readFileSync(target,'utf8')!==svg)throw Error('Aircraft SVG differs from generator') } else writeFileSync(target,svg)
