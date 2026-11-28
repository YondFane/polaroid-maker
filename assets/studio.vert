#version 330
in vec2 p;out vec2 uv;void main(){uv=p;gl_Position=vec4(p,.999,1.);}