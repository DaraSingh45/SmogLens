import numpy as np, cv2, sys
def scene(seed=1, w=960, h=640):
    rng=np.random.default_rng(seed)
    img=np.zeros((h,w,3),np.uint8)
    hor=int(h*0.42)
    for y in range(hor):
        c=np.array([235-40*y/hor, 200-30*y/hor, 150-20*y/hor])  # BGR sky (bluish)
        img[y,:]=c
    # buildings
    x=0
    while x<w:
        bw=rng.integers(40,120); bh=rng.integers(60,220)
        col=rng.integers(40,170,3)
        cv2.rectangle(img,(x,hor-bh),(x+bw,hor+5),col.tolist(),-1)
        for wy in range(hor-bh+8,hor,18):
            for wx in range(x+6,x+bw-6,14):
                cv2.rectangle(img,(wx,wy),(wx+6,wy+8),(int(col[0]*0.4),int(col[1]*0.4),int(col[2]*0.4)),-1)
        x+=bw+rng.integers(0,20)
    # ground
    g=rng.integers(30,120,(h-hor,w,3)).astype(np.uint8)
    g=cv2.GaussianBlur(g,(3,3),0)
    g[...,1]=np.clip(g[...,1].astype(int)+40,0,255)
    img[hor:]=g
    # road
    pts=np.array([[w*0.42,hor],[w*0.58,hor],[w*0.95,h],[w*0.05,h]],np.int32)
    cv2.fillPoly(img,[pts],(70,70,75))
    return img
if __name__=="__main__":
    cv2.imwrite(sys.argv[1], scene(int(sys.argv[2]) if len(sys.argv)>2 else 1))

def gt_depth(h=640,w=960,far=400.0,near=4.0):
    hor=int(h*0.42)
    ys=np.arange(h)[:,None].astype(np.float32)
    rel=1-np.clip((ys-hor)/(h-hor),0,1)
    rel=np.repeat(rel,w,1)
    d=near*(far/near)**rel
    d[:hor]=far
    return d
def haze_gt(img,beta,far=400.0,A=(0.80,0.80,0.80)):
    h,w=img.shape[:2]
    d=gt_depth(h,w,far)/1000
    sky=np.zeros((h,w),bool); sky[:int(h*0.42)]=(img[:int(h*0.42)].astype(int).sum(2)>500)
    d=np.where(sky,30,d)
    t=np.exp(-beta*d)[...,None]
    out=img/255*t+np.array(A)*(1-t)
    return (np.clip(out,0,1)*255).astype(np.uint8)
