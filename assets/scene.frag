#version 330
in vec3 wp,wn,lp,ln;
out vec4 frag;
uniform vec3 baseColor;
uniform int mat;
uniform float gate, pushIn, sheen;
uniform vec2 viewShift;
uniform sampler2D depthMap;
uniform vec4 aperture;
uniform sampler2D photo;
uniform sampler2D letters;
uniform sampler2D filmInk;
uniform vec2 size;
float hash(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
void main(){
 vec3 N=normalize(wn);
 vec3 V=normalize(vec3(0,0,17)-wp);
 vec3 L=normalize(vec3(-3.5,5.,5.5));
 vec3 R=reflect(-V,N);
 float nl=max(dot(N,L),0.);
 float broad=pow(max(dot(reflect(-L,N),V),0.),13.);
 float spec=pow(max(dot(reflect(-L,N),V),0.),82.);
 vec3 c=baseColor;
 float grain=hash(floor((lp.xy+lp.yz*.3)*740.));
 float light=.61+.34*nl+.09*max(N.y,0.)+.075*max(N.x,0.);
 if(mat==0){c=c*light+(.12*broad+.13*spec)*vec3(1.,.94,.92);}
 if(mat==1){
  float stripe=exp(-pow((R.x+.68+.17*R.y)/.21,2.)) + .56*exp(-pow((R.y-.48)/.20,2.));
  c=c*(.62+.22*nl+.12*N.y)+(.07+.26*stripe+.22*spec)*vec3(1.,.98,.96)+(grain-.5)*.018;
 }
 if(mat==2){
  float leather=hash(floor((lp.xy+lp.zy*.5)*210.))*.024;
  c=c*(.65+.44*nl)+leather+.035*broad+.025*spec;
 }
 if(mat==3){
  vec2 a=lp.xy/size.x;
  float d=length(a);
  float streak=exp(-pow((a.y-.26-.34*a.x+.035*sin(a.x*8.))/.066,2.))*exp(-pow((a.x+.24)/.39,2.));
  float glint=exp(-pow((a.y+.18+.35*a.x)/.026,2.))*exp(-pow((a.x-.24)/.18,2.));
  c=mix(vec3(.042,.075,.09),vec3(.022,.031,.053),smoothstep(.21,.74,d));
  c+=vec3(.05,.13,.17)*exp(-pow((d-.81)/.13,2.))+vec3(.59,.80,.78)*streak+vec3(.78,.37,.46)*glint+.025*pow(1.-max(dot(N,V),0.),2.);
 }
 if(mat==4){vec2 uv=vec2(lp.x/size.x+.5,.5-lp.y/size.y);
  vec4 ink=texture(letters,uv);
  if(ink.a<.05)discard;
  c=ink.rgb*(.86+.14*nl); frag=vec4(c,ink.a);return;
 }
 if(mat==5){
  vec2 uv=vec2(lp.x/size.x+.5,.5-lp.y/size.y);
  if(lp.y < gate)discard;
  if(ln.z>.55){
   vec2 q=(uv-aperture.xy)/aperture.zw;
   if(all(greaterThanEqual(q,vec2(0))) && all(lessThanEqual(q,vec2(1)))){
    vec2 warped=q;
    vec2 edge=min(q,1.-q);
    float feather=smoothstep(0.,.105,min(edge.x,edge.y));
    for(int i=0;i<4;++i){
     float depth=texture(depthMap,clamp(warped,0.,1.)).r;
     vec2 displacement=viewShift*(depth-.18)+(q-vec2(.5,.47))*pushIn*depth;
     warped=mix(warped,q-displacement*feather,.78);
    }
    c=texture(photo,clamp(warped,.0001,.9999)).rgb;
    float glint=.078*exp(-pow((q.x+.25*q.y-sheen)/.17,2.));
    c=mix(c*(.975+.018*nl)+.007+.008*broad,vec3(1.,.98,.94),glint);
    float inset=min(min(q.x,1.-q.x)*size.x,min(q.y,1.-q.y)*size.y);
    c*=.92+.08*smoothstep(0.,.009,inset);
   } else {
    c=vec3(.982,.968,.938)*(.91+.08*nl)+.006*broad+(grain-.5)*.021;
    float dist=min(min(uv.x,1.-uv.x)*size.x,min(uv.y,1.-uv.y)*size.y);
    c*=.95+.05*smoothstep(0.,.011,dist);
   }
  }else if(ln.z<-.55){
   c=vec3(.106,.102,.115)*(.8+.25*nl)+(grain-.5)*.019;
   if(uv.y<.115 || uv.y>.915)c=vec3(.24,.235,.24)*(.76+.24*nl)+(grain-.5)*.030;
   if(uv.x<.017 || uv.x>.983) c+=.044;
   float line=step(.012,abs(uv.y-.132))*step(.004,abs(uv.y-.89));
   c+=.045*(1.-line);
   vec2 printUV=vec2(1.-uv.x,uv.y);
   vec2 place=(printUV-vec2(.061,.024))/vec2(.855,.054);
   if(all(greaterThanEqual(place,vec2(0))) && all(lessThanEqual(place,vec2(1)))){
    vec4 mark=texture(filmInk,place);c=mix(c,mark.rgb,.86*mark.a);
   }
   if(uv.y>.938 && uv.y<.957 && uv.x>.072 && uv.x<.22){
    float stripe=step(.36,fract(uv.x*128.));c+=stripe*.31;
   }
  }else c=vec3(.77,.73,.70)*light;
 }
 if(mat==6){
  vec2 q=lp.xy*110.;
  float ridge=.5+.5*cos(q.x*2.7+cos(q.y));
  c=mix(vec3(.57,.575,.56),vec3(.97,.94,.84),.45*ridge+.28*nl+.20*broad)+.09*spec;
 }
 frag=vec4(clamp(c,0.,1.),1.);
}