#version 330
in vec3 p;
in vec3 n;
uniform mat4 model;
uniform vec2 vsize;
out vec3 wp;
out vec3 wn;
out vec3 lp;
out vec3 ln;
void main(){
 vec4 w=model*vec4(p,1.);
 wp=w.xyz; wn=mat3(model)*n; lp=p; ln=n;
 float perspective=1.-w.z/17.;
 gl_Position=vec4(w.x/vsize.x,w.y/vsize.y,-w.z*.06,perspective);
}