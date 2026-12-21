import math
CX, CY = 135.5, 136.0   # Orca places each object's origin at the plate centre
def box(x0,y0,z0,x1,y1,z1):
    v=[(x0,y0,z0),(x1,y0,z0),(x1,y1,z0),(x0,y1,z0),(x0,y0,z1),(x1,y0,z1),(x1,y1,z1),(x0,y1,z1)]
    f=[(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,1,5),(0,5,4),(1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,0,4),(3,4,7)]
    return [(v[a],v[b],v[c]) for a,b,c in f]
def cyl(cx,cy,r,h,n=64):
    t=[]
    for i in range(n):
        a0=2*math.pi*i/n; a1=2*math.pi*(i+1)/n
        p0=(cx+r*math.cos(a0),cy+r*math.sin(a0)); p1=(cx+r*math.cos(a1),cy+r*math.sin(a1))
        t.append(((cx,cy,0),(p1[0],p1[1],0),(p0[0],p0[1],0)))
        t.append(((cx,cy,h),(p0[0],p0[1],h),(p1[0],p1[1],h)))
        t.append(((p0[0],p0[1],0),(p1[0],p1[1],0),(p1[0],p1[1],h)))
        t.append(((p0[0],p0[1],0),(p1[0],p1[1],h),(p0[0],p0[1],h)))
    return t
def write(name,tris):
    def n(a,b,c):
        ux,uy,uz=[b[i]-a[i] for i in range(3)]; vx,vy,vz=[c[i]-a[i] for i in range(3)]
        nx,ny,nz=uy*vz-uz*vy,uz*vx-ux*vz,ux*vy-uy*vx; l=math.sqrt(nx*nx+ny*ny+nz*nz) or 1
        return nx/l,ny/l,nz/l
    with open(name,'w') as f:
        f.write('solid %s\n'%name)
        for a,b,c in tris:
            # plate coordinates -> object coordinates around the plate centre
            a,b,c=[(p[0]-CX,p[1]-CY,p[2]) for p in (a,b,c)]
            f.write(' facet normal %.6f %.6f %.6f\n  outer loop\n'%n(a,b,c))
            for p in (a,b,c): f.write('   vertex %.4f %.4f %.4f\n'%p)
            f.write('  endloop\n endfacet\n')
        f.write('endsolid %s\n'%name)
# test parts in front of the sweeper (all print support-free; swept area X 25-245, Y 3-193)
parts = box(50,150,0, 65,165,15)            # 15 mm cube
parts += cyl(135,160,6,20)                  # tall cylinder d12 h20
parts += cyl(210,160,12.5,2)                # flat disc d25 h2
parts += box(130,80,0, 140,90,4)            # small 10x10x4 block
parts += box(60,30,0, 100,36,5)             # long thin bar 40x6x5 near the front
write('U1_eject_test_parts.stl', parts)
print('ok')
