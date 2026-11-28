#version 330
in vec2 uv;out vec4 f;uniform vec3 camShadow;uniform float lift,flash;uniform vec2 pixels;
void main(){
 vec2 u=uv;
 vec3 c=mix(vec3(.858,.775,.753),vec3(.966,.930,.891),smoothstep(-1.,.85,u.y*.46-u.x*.35+.30));
 c+=.028*exp(-dot((u-vec2(-.25,.30))*vec2(.85,1.48),(u-vec2(-.25,.30))*vec2(.85,1.48)));
 c+=vec3(.029,-.007,.002)*exp(-dot((u-vec2(.8,-.7)),(u-vec2(.8,-.7))));
 vec2 q=(u-vec2(camShadow.x,camShadow.y))/vec2(.53,.06);
 c-=vec3(.25,.225,.21)*camShadow.z*exp(-dot(q,q));
 vec2 z=(u-vec2(.09,-.62))/vec2(.43,.041);
 c-=vec3(.07,.067,.064)*lift*exp(-dot(z,z));
 float grain=fract(sin(dot(gl_FragCoord.xy,vec2(37.319,13.797)))*43758.5453);
 c+=(grain-.5)*.006;
 c=mix(c,vec3(1.,.98,.96),flash*.48);
 f=vec4(c,1.);
}