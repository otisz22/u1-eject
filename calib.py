# camera model of the U1 chamber camera: point (X, Y on the plate, height above the nozzle plane) -> pixel
import numpy as np, json
from scipy.optimize import least_squares
A=[((150,54,0),(765,462)),((200,54,0),(990,500)),((200,76,0),(1145,482)),((150,76,0),(905,455)),((212,55,0),(1095,500)),((248,55,0),(1410,555)),((248,75,0),(1525,515)),((212,75,0),(1215,487)),((226,135,0),(1570,470)),
 ((85,191.3,-19),(1190,505)),((185,191.3,-19),(1510,537)),
 ((248,24,-19.05),(1103,832)),((98,24,-19.05),(440,555)),((98,12,-19.05),(382,560)),((248,12,-19.05),(995,885)),
 ((188,56,-19.05),(966,643)),((248,56,-19.05),(1375,745)),((248,80,-19.05),(1517,672)),((188,80,-19.05),(1105,601)),
 ((194,108.5,-19.05),(1270,575)),((194,163.5,-19.05),(1458,543)),((94,108.5,-19.05),(877,513)),((52,136,-19.05),(860,485)),
 ((94.5,65,0),(650,447)),((127.8,65,0),(752,455)),((135,16,0),(455,478)),((40,68,-19.05),(577,512)),((101,68,-19.05),(705,560)),((47,18,-19.05),(360,540)),((159.7,68,-19.05),(886,598)),((227,136,-19.05),(1628,612))]
W=np.array([a for a,_ in A],float); U=np.array([b for _,b in A],float)
def rot(r):
    t=np.linalg.norm(r)
    if t<1e-9: return np.eye(3)
    k=r/t; K=np.array([[0,-k[2],k[1]],[k[2],0,-k[0]],[-k[1],k[0],0]]); return np.eye(3)+np.sin(t)*K+(1-np.cos(t))*K@K
def proj(p,W):
    f,cx,cy,k1=p[0],960+p[8],540+p[9],p[1]; X=(W-p[2:5])@rot(p[5:8]).T
    z=np.maximum(X[:,2],1e-3); x,y=X[:,0]/z,X[:,1]/z; r2=x*x+y*y; d=1+k1*r2
    return np.stack([cx+f*x*d,cy+f*y*d],1)
if __name__=='__main__':
    best=None; rng=np.random.default_rng(0)
    from numpy.linalg import svd
    def look(c,t):
        z=np.array(t,float)-c; z/=np.linalg.norm(z); x=np.cross(z,[0,0,1]); x/=np.linalg.norm(x); y=np.cross(z,x); R=np.stack([x,y,z])
        th=np.arccos(np.clip((np.trace(R)-1)/2,-1,1)); v=np.array([R[2,1]-R[1,2],R[0,2]-R[2,0],R[1,0]-R[0,1]]); return v/(2*np.sin(th)+1e-9)*th
    for i in range(120):
        c=np.array([rng.uniform(260,420),rng.uniform(-120,60),rng.uniform(5,120)]); p0=np.r_[rng.uniform(600,1500),0,c,look(c,(120,140,10)),0,0]
        r=least_squares(lambda p:(proj(p,W)-U).ravel(),p0,loss='soft_l1',f_scale=8,max_nfev=300)
        if best is None or r.cost<best.cost: best=r
    e=np.linalg.norm(proj(best.x,W)-U,axis=1); print('cost',best.cost,'err',e.round(0)); print(best.x.round(3).tolist())
    json.dump(best.x.tolist(),open('cam_u1.json','w'))
