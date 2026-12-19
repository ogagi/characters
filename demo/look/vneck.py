"""Bake a V-neck onto the moving neck and shoulder UVs from the exported face."""
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt

root = Path(__file__).resolve().parents[2]
mesh = np.load(root / 'Saved/CommanderDemo/look/face-mesh.npz')
skin = np.array(Image.open(Path(__file__).with_name('NarrowScar.png')).convert('RGB'))
size = len(skin)
xyz = np.zeros((size,size,3), np.float32)
for tri, uv in zip(mesh['co'], mesh['uv']):
    if tri[:,2].min() > 1.63:
        continue
    points = np.column_stack((uv[:,0],1-uv[:,1])) * size - .5
    lo = np.maximum(0,np.floor(points.min(0)).astype(int))
    hi = np.minimum(size,np.ceil(points.max(0)).astype(int)+1)
    matrix = (points[1:] - points[0]).T
    if abs(np.linalg.det(matrix)) < 1e-7:
        continue
    rows,cols = np.mgrid[lo[1]:hi[1],lo[0]:hi[0]]
    weights = (np.stack((cols,rows),-1)-points[0]) @ np.linalg.inv(matrix).T
    valid = (weights.min(-1)>=0) & (weights.sum(-1)<=1)
    xyz[rows[valid],cols[valid]] = tri[0]+weights[valid] @ (tri[1:]-tri[0])
distance,nearest = distance_transform_edt(xyz[:,:,2]==0,return_indices=True)
r,c = np.where(distance<6)
x,y,z = xyz[nearest[0,r,c],nearest[1,r,c]].T
# Arc length around the neck keeps the binding visible from the side.
arc = np.abs(x) + .48*(y+.054)
depth = np.minimum(1.606,1.548+.76*arc)-z
binding = depth < .013
# Project the swatch in bind pose, curving the grain across the shoulders.
from scipy.ndimage import gaussian_filter, map_coordinates
fabric = np.asarray(Image.open(Path(__file__).with_name("Heather.jpg")).convert("L"), dtype=float)
fabric = gaussian_filter(fabric, .85)
u = .5 + x * 2.55
v = .5 + (1.56-z-.095*np.abs(x)+.16*y)*3.6
heather = map_coordinates(fabric,[v*len(fabric),u*fabric.shape[1]],order=1,mode="reflect")
heather = np.clip((heather-fabric.mean()) / fabric.std(), -2.6, 2.6)
rib = np.cos((arc+z)*1650)
brightness = heather * np.where(binding, 6, 14) + binding*(6+8*rib)
for edge in (0,.013):
    brightness -= 26*np.exp(-((depth-edge)/.0016)**2)
    brightness += 10*np.exp(-((depth-edge-.002)/.0013)**2)
brightness += 4*np.sin(170*x+60*z)
color = np.array([67,69,72])+brightness[:,None]
blend = np.clip(depth/.0012+.5,0,1)[:,None]
skin[r,c] = np.clip(skin[r,c]*(1-blend)+blend*color,0,255)
Image.fromarray(skin).save(Path(__file__).with_name('HeatherVNeck.png'))

