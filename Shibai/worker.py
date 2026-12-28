import os,sys,json,tempfile,io
from pathlib import Path
root=Path(__file__).resolve().parent
os.environ.update(REMBG_HOME=str(root),OMP_NUM_THREADS="4",NUMBA_CACHE_DIR=str(root/'.jit'))
os.environ.pop('U2NET_HOME',None)
def emit(*args):
    print(json.dumps(args),flush=True)
def describe(e,path=None):
    if isinstance(e,FileNotFoundError):
        if path:
            return '输出目录不可用，请点“更改输出目录”后重试' if Path(path).exists() else '源文件不存在或已被移动'
        return '文件或目录不存在'
    if isinstance(e,PermissionError):return '文件被占用或没有访问权限，请关闭占用该文件的软件后重试'
    if isinstance(e,OSError) and getattr(e,'winerror',None)==112:return '磁盘空间不足'
    return str(e)
def save(img,folder,name,white):
    if white:
        bg=Image.new('RGB',img.size,'white')
        bg.paste(img,mask=img.getchannel('A'))
        img=bg
    with tempfile.NamedTemporaryFile(dir=folder) as tmp:
        img.save(tmp,format='JPEG' if white else 'PNG',quality=97,subsampling=0)
        tmp.flush()
        i=1
        while True:
            dest=folder/(name+('_白底' if white else '_透明')+(f'_{i}' if i>1 else '')+('.jpg' if white else '.png'))
            try:
                with dest.open('xb') as out:
                    tmp.seek(0)
                    import shutil
                    shutil.copyfileobj(tmp,out)
                return str(dest)
            except FileExistsError: i+=1
from PIL import Image,ImageOps,ImageChops,ImageCms
import pillow_heif
pillow_heif.register_heif_opener()

def source(path):
    with Image.open(path) as src:
        src.load()
        a=ImageOps.exif_transpose(src).convert('RGBA')
        if src.info.get('icc_profile'):
            try: a=ImageCms.profileToProfile(a,ImageCms.ImageCmsProfile(io.BytesIO(src.info['icc_profile'])),ImageCms.createProfile('sRGB'),outputMode='RGBA')
            except ImageCms.PyCMSError: pass
    return a

def render(a,mask,ratio):
    box=mask.point(lambda x:255 if x>20 else 0).getbbox()
    if not box: raise ValueError('未识别主体')
    a.putalpha(mask)
    if ratio:
        size=(1600,1600) if ratio==1 else (1500,2000)
        piece=ImageOps.contain(a.crop(box),tuple(int(x*.9) for x in size),Image.Resampling.LANCZOS)
        a=Image.new('RGBA',size)
        a.paste(piece,tuple((x-y)//2 for x,y in zip(size,piece.size)))
    return a

def export(a,mask,folder,path,fmt,ratio,cache=None):
    a=render(a,mask,ratio)
    if fmt==1 and cache:
        a.save(cache/'transparent.png')
    paths=[save(a,folder,Path(path).stem,w) for w in ([False,True] if fmt==2 else [bool(fmt)])]
    return paths[0]

def refine(a,mask):
    import numpy as np
    from scipy.ndimage import uniform_filter
    # Edge-aware local linear regression, tiled to bound working memory.
    r=max(4,min(16,round(max(mask.size)/180)))
    def avg(x):return uniform_filter(x,2*r+1)
    result=mask.copy()
    w,h=mask.size
    for y in range(0,h,768):
        for x in range(0,w,768):
            l,t=max(0,x-2*r),max(0,y-2*r)
            rect=(l,t,min(w,x+768+2*r),min(h,y+768+2*r))
            sub=mask.crop(rect)
            lo,hi=sub.getextrema()
            if lo==hi: continue
            g=np.asarray(a.crop(rect).convert('L'),np.float32)/255
            p=np.asarray(sub,np.float32)/255
            u,v=avg(g),avg(p)
            k=(avg(g*p)-u*v)/(np.maximum(0,avg(g*g)-u*u)+0.0008)
            q=avg(k)*g+avg(v-k*u)
            weight=np.clip(10*v*(1-v),0,1)*0.82
            detail=q-avg(v)
            delta=q-p
            weight*=np.clip(np.abs(detail)*7,0,1)*(detail*delta>0)
            m=np.clip(p+delta*weight,0,1)
            tile=Image.fromarray(np.rint(m*255).astype('uint8'))
            result.paste(tile.crop((x-l,y-t,min(x+768,w)-l,min(y+768,h)-t)),(x,y))
    return result

def enhance(a,mask):
    """Return decontaminated foreground and matte, keeping opaque fabric intact."""
    import numpy as np
    from pymatting.foreground.estimate_foreground_ml import estimate_foreground_ml
    mask=ImageChops.darker(refine(a,mask),a.getchannel('A'))
    # Limit peak memory on large catalog photos. Only edge pixels use this estimate.
    small=ImageOps.contain(a.convert('RGB'),(2048,2048),Image.Resampling.LANCZOS) if max(a.size)>2048 else a.convert('RGB')
    alpha=np.asarray(mask.resize(small.size,Image.Resampling.LANCZOS),np.float32)/255
    fg=estimate_foreground_ml(np.asarray(small,np.float32)/255,alpha)
    clean=Image.fromarray(np.rint(np.clip(fg,0,1)*255).astype('uint8'))
    if small.size!=a.size:clean=clean.resize(a.size,Image.Resampling.BILINEAR)
    # Only unmix edge colors coming from an opaque photo, not pre-existing transparency.
    weight=mask.point(lambda v:min(255,(255-v)*5) if v>0 else 0)
    weight=ImageChops.multiply(weight,a.getchannel('A').point(lambda x:255 if x==255 else 0))
    result=Image.composite(clean,a.convert('RGB'),weight)
    result.putalpha(a.getchannel('A'))
    return result,mask

def edit(action,args):
    path,cache,*opts=args
    cache=Path(cache)
    a=source(path)
    if action=='prepare':
        if opts:
            with Image.open(opts[0]) as old:
                if old.size!=a.size or 'A' not in old.getbands(): raise ValueError('请选择与原图等大的透明 PNG')
                old.getchannel('A').save(cache/'base.png')
        mask=Image.open(cache/'base.png').convert('L')
        if a.size!=mask.size:raise ValueError('原图尺寸已经变化')
        a.save(cache/'source.png')
        for name,m in [('plain',mask),('fine',refine(a,mask))]:
            layer=Image.new('RGBA',mask.size)
            layer.putalpha(m)
            layer.save(cache/(name+'.png'))
        return 'ready'
    folder,fmt,ratio=opts
    m=Image.open(cache/'brush.png').getchannel('A')
    mask=ImageChops.darker(m,a.getchannel('A'))
    if action=='copy':
        target=cache/'edited.png'
        render(a,mask,ratio).save(target)
        return str(target)
    return export(a,mask,Path(folder),Path(path).stem+'_精修.png',fmt,ratio)

def run():
    args=json.load(sys.stdin)
    if isinstance(args[0],str):
        print(edit(args[0],args[1:]))
        return
    from rembg import new_session
    files,out,mode,fmt,ratio=args[:5]
    cache=args[5] if len(args)>5 else None
    fine=len(args)>6 and args[6]
    folder=Path(out)
    folder.mkdir(parents=True,exist_ok=True)
    model='birefnet-'+['portrait','general'][mode]
    if not (root/'models'/model/(model+'.onnx')).is_file(): raise RuntimeError('缺少模型 '+model)
    session=new_session(model,providers=['CPUExecutionProvider'])
    for n,path in enumerate(files):
        emit('start',str(n))
        try:
            a=source(path)
            rgb=Image.new('RGB',a.size,'white')
            rgb.paste(a,mask=a.getchannel('A'))
            mask=ImageChops.multiply(session.predict(rgb)[0],a.getchannel('A'))
            if cache:
                d=Path(cache)/str(n)
                d.mkdir(parents=True,exist_ok=True)
                mask.save(d/'base.png')
            if fine:a,mask=enhance(a,mask)
            emit('ok',export(a,mask,folder,path,fmt,ratio,d if cache else None))
        except Exception as e:emit('error',describe(e,path))
if __name__=='__main__':
    try: run()
    except Exception as e:
        emit('fatal',str(e))
        sys.exit(1)
