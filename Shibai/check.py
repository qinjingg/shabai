import os,sys,hashlib
from pathlib import Path
print('拾白 Windows 11 x64 离线自检',flush=True)
from app import *
qt=QApplication([])
window=Main()
print('界面加载成功',flush=True)
import rembg,onnxruntime,numpy,scipy.ndimage
print('推理组件正常',flush=True)
for name,digest in [('portrait','c3a64a6abf20250d090cd055f12a3b67'),('general','7a35a0141cbbc80de11d9c9a28f52697')]:
    path=ROOT/'models'/('birefnet-'+name)/('birefnet-'+name+'.onnx')
    with path.open('rb') as f:
        if hashlib.file_digest(f,'md5').hexdigest()!=digest:raise RuntimeError('模型文件不完整，请重新安装 拾白 '+name)
    print(name,'模型完整',flush=True)
from PIL import ImageDraw
p=CACHE/'test.png';a=Image.new('RGB',(512,512),'white')
ImageDraw.Draw(a).polygon([(150,65),(215,65),(256,110),(297,65),(362,65),(485,180),(400,255),(360,224),(360,449),(152,449),(152,224),(112,255),(27,180)],fill='navy')
a.save(p)
window.out=CACHE/'out';window.add([p]);window.mode.setCurrentIndex(1)
print('正在试跑平铺抠图，首次加载可能需要几分钟…',flush=True)
window.start()
from PySide6.QtCore import QThread
while window.proc:
    qt.processEvents();QThread.msleep(40)
if not window.results:
    raise RuntimeError(window.info.text()+' '+window.table.item(0,1).toolTip())
with Image.open(window.results[0]) as img:print('输出',img.mode,img.size)
print('自检通过，可以正常使用 拾白。')
