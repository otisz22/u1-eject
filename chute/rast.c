// tiny z-buffer rasteriser: flat-shaded triangles, opaque pass then alpha pass
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
int main(int argc,char**argv){
  FILE*f=fopen(argv[1],"rb"); int W,H,N; if(fread(&W,4,1,f)!=1||fread(&H,4,1,f)!=1||fread(&N,4,1,f)!=1) return 1;
  float*T=malloc((size_t)N*13*sizeof(float)); if(fread(T,sizeof(float),(size_t)N*13,f)!=(size_t)N*13) return 1; fclose(f);
  float*zb=malloc((size_t)W*H*sizeof(float)); float*im=malloc((size_t)W*H*3*sizeof(float));
  float bg[3]={atof(argv[3]),atof(argv[4]),atof(argv[5])};
  for(long i=0;i<(long)W*H;i++){zb[i]=1e30f; im[3*i]=bg[0]; im[3*i+1]=bg[1]; im[3*i+2]=bg[2];}
  for(int pass=0;pass<2;pass++) for(int t=0;t<N;t++){ float*p=T+(size_t)t*13; float a=p[12]; if((pass==0)!=(a>=0.999f)) continue;
    float x0=p[0],y0=p[1],z0=p[2],x1=p[3],y1=p[4],z1=p[5],x2=p[6],y2=p[7],z2=p[8];
    float area=(x1-x0)*(y2-y0)-(x2-x0)*(y1-y0); if(fabsf(area)<1e-9f) continue;
    int xa=(int)floorf(fminf(x0,fminf(x1,x2))),xb=(int)ceilf(fmaxf(x0,fmaxf(x1,x2))),ya=(int)floorf(fminf(y0,fminf(y1,y2))),yb=(int)ceilf(fmaxf(y0,fmaxf(y1,y2)));
    if(xa<0)xa=0; if(ya<0)ya=0; if(xb>W-1)xb=W-1; if(yb>H-1)yb=H-1;
    for(int y=ya;y<=yb;y++) for(int x=xa;x<=xb;x++){ float px=x+0.5f,py=y+0.5f;
      float w0=((x1-px)*(y2-py)-(x2-px)*(y1-py))/area, w1=((x2-px)*(y0-py)-(x0-px)*(y2-py))/area, w2=1-w0-w1;
      if(w0<0||w1<0||w2<0) continue; float z=w0*z0+w1*z1+w2*z2; long i=(long)y*W+x;
      if(z>=zb[i]) continue;
      if(pass==0){ zb[i]=z; im[3*i]=p[9]; im[3*i+1]=p[10]; im[3*i+2]=p[11]; }
      else { im[3*i]=im[3*i]*(1-a)+p[9]*a; im[3*i+1]=im[3*i+1]*(1-a)+p[10]*a; im[3*i+2]=im[3*i+2]*(1-a)+p[11]*a; } } }
  f=fopen(argv[2],"wb"); fprintf(f,"P6\n%d %d\n255\n",W,H);
  for(long i=0;i<(long)W*H*3;i++){ float v=im[i]; if(v<0)v=0; if(v>1)v=1; fputc((int)(v*255+0.5f),f);} fclose(f); return 0; }
