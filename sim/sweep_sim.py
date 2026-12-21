#!/usr/bin/env python3
"""Friction model of the sweeper walk (quasi-static, 2D, needs numpy and a C compiler).

Every bit of the sweeper and every part resists with a force proportional to its weight; parts can
only be pushed, not pulled. "v1" is the first design (two pockets pushed in turn), "v2" the current
one (push at the load centre, then trim both ends). It compares designs; it does not know real
adhesion, so it is no proof that a plate clears.

  gcc -O3 -ffast-math -shared -fPIC push.c -o pushlib.so -lm && python3 sweep_sim.py
"""
import ctypes, math, os, numpy as np
lib=ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pushlib.so'));D=ctypes.POINTER(ctypes.c_double);p=lambda a:a.ctypes.data_as(D);d=ctypes.c_double
SEATF=52.  # seat to blade front
def body(kind):
    R=[(-115,-SEATF,115,-49,5),(-115,-67,-112,-SEATF,5),(112,-67,115,-SEATF,5)]
    if kind=='v1': R+=[(s*80-4,-49,s*80+4,-4,2) for s in(-1,1)]+[(s*80-18,-4,s*80+18,0,2) for s in(-1,1)]+[(s*80+q*12-4,0,s*80+q*12+4,12,1.6) for s in(-1,1) for q in(-1,1)]
    else: R+=[(s*97-4,-49,s*97+4,-4,2) for s in(-1,1)]+[(-115,-4,115,0,2)]+[(s*97+q*11-3,0,s*97+q*11+5,7,1.4) for s in(-1,1) for q in(-1,1)]
    P=[];W=[]
    for x0,y0,x1,y1,h in R:
        nx=max(1,int((x1-x0)/8));ny=max(1,int((y1-y0)/8))
        for i in range(nx):
            for j in range(ny):P+=[x0+(i+.5)*(x1-x0)/nx,y0+(j+.5)*(y1-y0)/ny];W.append((x1-x0)*(y1-y0)*h/nx/ny*1.24e-3*.85)
    return np.array(P),np.array(W)
BOD={k:body(k) for k in('v1','v2')}
def run(kind,parts,step,err=0.,rng=None,stop=1.0,verbose=False,ys0=247.,xm=135.):
    """parts: (x centre, width, y of rear face, grams). err: relative error of the assumed masses."""
    B,W=BOD[kind];lx=[];lm=[];ly=[];own=[]
    for i,(x,w,y,m) in enumerate(parts):
        for f in(-.4,0,.4):lx.append(x+f*w);lm.append(m/3.);ly.append(y);own.append(i)
    lx,lm,ly=map(lambda a:np.array(a,float),(lx,lm,ly))
    if not len(lx):lx=np.array([135.]);lm=np.array([0.]);ly=np.array([0.])
    gm=[m*(1+(rng.uniform(-err,err) if rng else 0)) for *_,m in parts]
    S=np.array([xm,ys0,0,0.]);y=ys0;cl=99;off=0;fail=0
    def push(bx,yt):
        return lib.push(len(W),p(B),p(W),len(lx),p(lx),p(lm),p(ly),d(-SEATF),p(S),d(bx),d(0.),d(yt),d(.5))
    side=0;hx=18 if kind=='v1' else 18
    dx=80 if kind=='v1' else 97;tip=12 if kind=='v1' else 7
    while y-step>35 and not fail:   # below 35 the sweeper tips off the edge
        y-=step
        if kind=='v1': seq=[(-1,1)[side]*dx];side^=1
        else:
            blade=y-SEATF;en=[i for i,q in enumerate(parts) if q[2]>=blade]
            ws=W.sum();cx=(ws*0+sum(gm[i]*(parts[i][0]-xm) for i in en))/(ws+sum(gm[i] for i in en))
            seq=[max(-75,min(75,cx)),-dx,dx]
        for bx in seq:
            c,s=math.cos(S[2]),math.sin(S[2])
            if abs(bx)==dx:
                o=S[0]+c*bx-(xm+bx);off=max(off,abs(o))
                if abs(o)>2:S[0]-=o-math.copysign(2,o)
            rear=max(S[1]+s*(q*dx+r*hx)+c*tip for q in(-1,1) for r in(-1,1))
            back=y+step+tip+8
            cl=min(cl,min(265,back)-rear-1)
            fail|=push(bx,y)
        if fail:break
    return dict(turn=math.degrees(S[3]),off=off,cl=cl,fail=bool(fail) or cl<0)
if __name__=='__main__':
    test=[(57.5,15,165,2.2),(135,12,166,1.6),(210,25,172.5,1.2),(135,10,90,.4),(80,40,36,1.0)]
    head=[(135.5,126,205-15,18.)]
    C=[('empty',[]),('test plate',test),('kids headband 18 g',head),('20 g middle',[(135,20,190,20)]),('60 g middle',[(135,40,190,60)]),('150 g left',[(50,40,190,150)]),('60 g at x=190',[(190,30,190,60)]),('100 g L + 30 g R',[(50,30,190,100),(225,20,190,30)]),('6 x 25 g spread',[(50+34*i,25,190-20*(i%3),25) for i in range(6)])]
    for k,s in(('v1',8),('v2',8),('v2',5),('v2',4)):
        print('---',k,'step',s)
        for n,l in C:
            r=run(k,l,s);print('%-24s turn %5.1f deg'%(n,r['turn']) + ('' if k=='v1' else '  %s'%('FAIL' if r['fail'] else 'ok')))
    rng=np.random.default_rng(1)
    N=400;pl=[]
    for _ in range(N):
        n=rng.integers(1,9);tot=np.exp(rng.uniform(np.log(5),np.log(200)));m=rng.dirichlet(np.ones(n))*tot
        pl.append([(rng.uniform(35,235),rng.uniform(8,50),rng.uniform(30,190),mm) for mm in m])
    for k,s in(('v1',8),('v2',8),('v2',5)):
        q=[run(k,l,s,.2,np.random.default_rng(i)) for i,l in enumerate(pl)]
        print(k,'step',s,'random plates 5-200 g:','' if k=='v1' else 'ok %d / %d'%(sum(not r['fail'] for r in q),N),' median turn %.1f, 95%% %.1f'%tuple(np.percentile([r['turn'] for r in q],[50,95])))
