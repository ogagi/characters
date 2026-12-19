from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates, gaussian_filter
from scipy.interpolate import RBFInterpolator
root=Path(__file__).resolve().parents[2]
ref=np.asarray(Image.open(root/'characters/commander-reference.png').convert('RGB'),float)
skin=np.array(Image.open(root/'Saved/CommanderDemo/look/skin.png').convert('RGB'),float)
# UV and portrait anchors in 768 and 500 high proxy space.
pairs=[(384,100,273,78),(384,240,273,148),(384,294,273,181),(384,383,273,237),(384,449,273,278),(384,565,273,335)]
for s in [-1,1]:
    for u,v,a,b in [(133,144,78,94),(185,240,90,151),(160,321,89,198),(142,414,83,242),(122,490,69,292),(70,555,46,325),(45,384,22,236),(65,450,40,278),(57,293,23,179),(96,293,44,177),(141,293,68,179),(94,324,44,195),(94,260,44,159),(31,266,15,164),(100,408,54,249),(135,393,63,228),(169,350,77,214)]:
        pairs.append((384+s*u,v,273+s*a,b))
p=np.array(pairs)
warp=RBFInterpolator(p[:,:2],p[:,2:],smoothing=15)
detail=ref-gaussian_filter(ref,(11,11,0))
for i in range(0,2048,64):
    y,x=np.mgrid[i:i+64,:2048]*768./2048
    a,b=warp(np.stack([x,y],-1).reshape(-1,2)).T.reshape(2,*x.shape)
    def sample(img):
        return np.stack([map_coordinates(c,[b*len(ref)/500,a*len(ref)/500],order=1) for c in img.transpose(2,0,1)],-1)
    def fade(z): return np.clip(z,0,1)
    d=abs(x-384)
    eye=np.sqrt(((d-96)/53)**2+((y-293)/21)**2)
    mouth=np.sqrt((d/80)**2+((y-450)/39)**2)
    mask=fade((185-d)/39)*fade((y-130)/40)*fade((571-y)/32)*fade((eye-.91)*4)*fade((mouth-.9)*4)
    mask*=fade((82-abs(a-273)-.24*np.maximum(b-211,0))/12)*fade((321-b)/20)*fade((np.hypot(d/76,(y-380)/27)-.86)*3)
    brow=np.exp(-((d-94)/72)**4-((y-260)/18)**2)
    beard=fade((y-393)/70)*fade((mouth-.82)*4)
    base=skin[i:i+64]
    base[:]=base*.88+base.mean(2,keepdims=True)*.12
    base+=mask[...,None]*(.89*sample(detail)+.32*(sample(ref)-[163,123,103])-(23*brow+12*beard)[...,None])
    base-=beard[...,None]*[12,6,3]
Image.fromarray(skin.clip(0,255).astype('uint8')).save(root/'demo/look/PortraitSkin.png')

