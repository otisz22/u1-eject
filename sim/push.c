// quasi-static planar pushing. build: gcc -O3 -march=native -ffast-math -shared -fPIC
#include <math.h>
static int nb; static const double *B,*W; static int np; static const double *LX,*LM; static double *LY;
static double bf;
static double cost(double o,double px,double py,double th,double bx,double by,double d,double*nx,double*ny){
 double c=cos(th),s=sin(th),v=0; double cx=px+c*bx-s*by,cy=py+s*bx+c*by-d;
 for(int i=0;i<nb;i++){double rx=B[2*i]-bx,ry=B[2*i+1]-by;double X=c*rx-s*ry,Y=s*rx+c*ry;v+=W[i]*sqrt(o*o*Y*Y+(o*X-d)*(o*X-d)+1e-12);}
 double t=th+o,ct=cos(t),st=sin(t);*nx=cx-(ct*bx-st*by);*ny=cy-(st*bx+ct*by);
 for(int j=0;j<np;j++){double yb=*ny+ct*bf+st/ct*(LX[j]-(*nx-st*bf));double q=LY[j]-yb;if(q>0)v+=LM[j]*q;}
 return v;}
// S: px,py,th,maxth ; pushes body point b until its y = yt
int push(int nb_,const double*B_,const double*W_,int np_,const double*LX_,const double*LM_,double*LY_,double bf_,double*S,double bx,double by,double yt,double ds){
 nb=nb_;B=B_;W=W_;np=np_;LX=LX_;LM=LM_;LY=LY_;bf=bf_;
 for(;;){double c=cos(S[2]),s=sin(S[2]);double y=S[1]+s*bx+c*by;if(y<=yt+1e-9)return 0;double d=fmin(ds,y-yt),nx,ny,lo=-.05,hi=.05;
  for(int k=0;k<40;k++){double a=lo+(hi-lo)*.382,e=lo+(hi-lo)*.618;if(cost(a,S[0],S[1],S[2],bx,by,d,&nx,&ny)<cost(e,S[0],S[1],S[2],bx,by,d,&nx,&ny))hi=e;else lo=a;}
  double o=(lo+hi)/2;cost(o,S[0],S[1],S[2],bx,by,d,&nx,&ny);S[0]=nx;S[1]=ny;S[2]+=o;if(fabs(S[2])>S[3])S[3]=fabs(S[2]);
  double ct=cos(S[2]),st=sin(S[2]);for(int j=0;j<np;j++){double yb=S[1]+ct*bf+st/ct*(LX[j]-(S[0]-st*bf));if(yb<LY[j])LY[j]=yb;}
  if(fabs(S[2])>1)return 1;}}
