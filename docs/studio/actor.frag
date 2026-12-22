#version 300 es
precision highp float;
precision highp int;
uniform sampler2D rawLayer;
uniform vec2 origin;
uniform vec4 scene;
uniform vec4 lightColor;  // linear RGB, amount
uniform vec4 settings;    // exposure, temperature, side, rim
out vec4 result;

vec3 linearize(vec3 c) {
    return mix(c/12.92,pow((c+0.055)/1.055,vec3(2.4)),greaterThan(c,vec3(0.04045)));
}
vec3 encodeColor(vec3 c) {
    return mix(12.92*c,1.055*pow(max(c,vec3(0.0)),vec3(1.0/2.4))-0.055,greaterThan(c,vec3(0.0031308)));
}
float opacityAt(vec2 uv) {
    return texture(rawLayer,uv).a;
}
void main(){
    ivec2 pos=ivec2(gl_FragCoord.xy-origin);
    vec2 inv=1.0/vec2(textureSize(rawLayer,0));
    vec4 src=texelFetch(rawLayer,pos,0);
    if(src.a<=0.0){result=vec4(0.0);return;}
    vec3 c=linearize(clamp(src.rgb/src.a,0.0,1.0));
    vec2 uv=(vec2(pos)+0.5)*inv;
    vec2 model=scene.xy+vec2(uv.x,1.0-uv.y)*scene.zw;
    // A broad fill in character coordinates. A crop or a pan should not move the light.
    float side=clamp((model.x-.5)*2.45,-1.0,1.0);
    vec3 gain=exp2(vec3(settings.x+settings.z*side*.79)+settings.y*vec3(.39,.015,-.54));
    vec3 fill=mix(vec3(1),.36+lightColor.rgb*.75,lightColor.a);
    c*=gain*fill;
    // Light wraps inside the existing silhouette. Do not emit alpha into empty pixels.
    if(settings.w>0.0){
        vec2 d=normalize(vec2(settings.z*2.5,.64));
        vec2 off=d*max(inv,vec2(.0048)/scene.zw);
        vec2 crossDir=vec2(-off.y*scene.w/scene.z,off.x*scene.z/scene.w);
        float support=.38*opacityAt(uv+off*.52)+.28*opacityAt(uv+off*1.7)+
                      .17*opacityAt(uv+2.9*off+crossDir)+.17*opacityAt(uv+2.9*off-crossDir);
        float mask=max(0.0,src.a-support)*settings.w;
        c+=mask*(.25+.75*lightColor.rgb)*.72;
    }
    // Roll off only highlights that are being boosted.
    vec3 over=max(c-.82,vec3(0));
    vec3 soft=min(c,vec3(.82))+over/(1.+over/.18);
    float strength=clamp(abs(settings.x)*2.0+abs(settings.y)+abs(settings.z)+lightColor.a+settings.w,0.,1.);
    c=mix(c,soft,strength);
    result=vec4(min(encodeColor(c),vec3(1))*src.a,src.a);
}
