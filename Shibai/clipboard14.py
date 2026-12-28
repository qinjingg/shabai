"""Clipboard formats used by Windows editors that understand image transparency."""
import io,struct,ctypes,time
from PIL import Image

CF_BITMAP,CF_DIB,CF_DIBV5,CF_HDROP=2,8,17,15

def dib_to_image(buf):
    """DIB（不含 BITMAPFILEHEADER）→ PIL.Image：补一个文件头交给 PIL 自己解析"""
    if len(buf)<40:return None
    hs=struct.unpack_from('<I',buf,0)[0]
    if hs==12:
        bc=struct.unpack_from('<H',buf,10)[0];comp=0;used=0
    else:
        bc=struct.unpack_from('<H',buf,14)[0]
        comp=struct.unpack_from('<I',buf,16)[0]
        used=struct.unpack_from('<I',buf,32)[0] if hs>=40 else 0
    extra=0
    if hs==12:
        extra=(1<<bc)*3 if bc<=8 else 0
    elif bc<=8:
        extra=(used or (1<<bc))*4
    elif comp==3 and hs==40:
        extra=12          # BI_BITFIELDS 的 3 个掩码跟在头后面
    elif comp==6 and hs==40:
        extra=16          # BI_ALPHABITFIELDS 4 个掩码
    off=14+hs+extra
    fh=b'BM'+struct.pack('<IHHI',14+len(buf),0,0,off)
    im=Image.open(io.BytesIO(fh+buf))
    im.load()
    return im

def read_image(tries=4,gap=0.2):
    """从剪贴板取图，返回 PIL.Image 或 None。
    优先 真 PNG（浏览器/截图工具），其次 CF_DIBV5 / CF_DIB / CF_BITMAP
    （Photoshop 复制只给 DIB，而且走延迟渲染，所以要重试几次）。"""
    for i in range(max(1,tries)):
        im=_read_once()
        if im is not None:return im
        if i+1<max(1,tries):time.sleep(gap)
    return None

def _read_once():
    from ctypes import wintypes as w
    user=ctypes.WinDLL('user32',use_last_error=True)
    gdi=ctypes.WinDLL('gdi32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    def fn(lib,name,ret,*args):
        f=getattr(lib,name);f.argtypes=args;f.restype=ret
        return f
    open_cb=fn(user,'OpenClipboard',w.BOOL,w.HWND)
    close=fn(user,'CloseClipboard',w.BOOL)
    enum=fn(user,'EnumClipboardFormats',w.UINT,w.UINT)
    getdata=fn(user,'GetClipboardData',w.HANDLE,w.UINT)
    reg=fn(user,'RegisterClipboardFormatW',w.UINT,w.LPCWSTR)
    lock=fn(kernel,'GlobalLock',ctypes.c_void_p,w.HANDLE)
    unlock=fn(kernel,'GlobalUnlock',w.BOOL,w.HANDLE)
    size=fn(kernel,'GlobalSize',ctypes.c_size_t,w.HANDLE)
    getdc=fn(user,'GetDC',w.HDC,w.HWND)
    releasedc=fn(user,'ReleaseDC',w.INT,w.HWND,w.HDC)
    getdibits=fn(gdi,'GetDIBits',w.INT,w.HDC,w.HBITMAP,w.UINT,w.UINT,ctypes.c_void_p,ctypes.c_void_p,w.UINT)
    delobj=fn(gdi,'DeleteObject',w.BOOL,w.HANDLE)

    for _ in range(12):
        if open_cb(None):break
        time.sleep(.025)
    else:return None
    try:
        have=[];f,rank=0,[]
        while True:
            f=enum(f)
            if not f:break
            have.append(f)
        png=reg('PNG')
        order=[png,CF_DIBV5,CF_DIB,CF_BITMAP]
        if png in have:
            h=getdata(png)
            if h:
                p=lock(h)
                if p:
                    try:data=ctypes.string_at(p,size(h));rank.append(data)
                    finally:unlock(h)
        for fmt in (CF_DIBV5,CF_DIB):
            if fmt not in have:continue
            h=getdata(fmt)
            if not h:continue
            p=lock(h)
            if not p:continue
            try:rank.append(ctypes.string_at(p,size(h)))
            finally:unlock(h)
        hbmp=None
        if CF_BITMAP in have:
            hbmp=getdata(CF_BITMAP)
    finally:
        close()
    # 先试 PNG 原始字节
    for i,blob in enumerate(rank):
        try:
            if i==0 and blob[:8]==b'\x89PNG\r\n\x1a\n':
                im=Image.open(io.BytesIO(blob));im.load();return im
            im=dib_to_image(blob)
            if im is not None:return im
        except Exception:
            continue
    # 只剩 CF_BITMAP：用 GetDIBits 转成 32 位 DIB
    if hbmp:
        try:
            class BIH(ctypes.Structure):
                _fields_=[('biSize',w.DWORD),('biWidth',w.LONG),('biHeight',w.LONG),('biPlanes',w.WORD),
                          ('biBitCount',w.WORD),('biCompression',w.DWORD),('biSizeImage',w.DWORD),
                          ('biXPelsPerMeter',w.LONG),('biYPelsPerMeter',w.LONG),('biClrUsed',w.DWORD),
                          ('biClrImportant',w.DWORD)]
            class BMI(ctypes.Structure):
                _fields_=[('bmiHeader',BIH),('bmiColors',w.DWORD*3)]
            bmi=BMI();bmi.bmiHeader.biSize=ctypes.sizeof(BIH)
            dc=getdc(None)
            try:
                bmi.bmiHeader.biBitCount=0;bmi.bmiHeader.biCompression=0
                getdibits(dc,hbmp,0,0,0,ctypes.byref(bmi),0)
                wdt,hgt=bmi.bmiHeader.biWidth,abs(bmi.bmiHeader.biHeight)
                if wdt<=0 or hgt<=0:return None
                bmi.bmiHeader.biBitCount=32;bmi.bmiHeader.biCompression=0
                bmi.bmiHeader.biSizeImage=wdt*hgt*4
                buf=ctypes.create_string_buffer(bmi.bmiHeader.biSizeImage)
                if not getdibits(dc,hbmp,0,hgt,buf,ctypes.byref(bmi),0):return None
                return dib_to_image(bytes(bmi.bmiHeader)+bytes(buf))
            finally:
                releasedc(None,dc)
        except Exception:
            return None
    return None

def clean_image(a):
    if 'A' not in a.getbands():
        raise ValueError('未找到透明通道，请重新处理图片')
    out=a.convert('RGBA')
    # 全透明处填白（而不是填黑）：不吃 alpha 的软件粘出来是白底，不会出现黑块
    out.paste((255,255,255,0),(0,0,*a.size),out.getchannel('A').point(lambda v:0 if v else 255))
    return out

def encode_png(a):
    b=io.BytesIO()
    a.save(b,'PNG',compress_level=2)
    return b.getvalue()

def dibv5(a):
    # BITMAPV5HEADER, sRGB, bottom-up BGRA with explicit alpha mask.
    header=bytearray(124)
    struct.pack_into('<IiiHHIIiiIIIIII',header,0,124,a.width,a.height,1,32,3,
                     4*a.width*a.height,3780,3780,0,0,0xff0000,0xff00,0xff,0xff000000)
    struct.pack_into('<I',header,56,0x73524742)
    struct.pack_into('<I',header,108,4)
    return bytes(header)+a.tobytes('raw','BGRA',0,-1)

def write_windows(hwnd,a):
    from ctypes import wintypes as w
    user=ctypes.WinDLL('user32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    def fn(lib,name,ret,*args):
        f=getattr(lib,name);f.argtypes=args;f.restype=ret
        return f
    reg=fn(user,'RegisterClipboardFormatW',w.UINT,w.LPCWSTR)
    put=fn(user,'SetClipboardData',w.HANDLE,w.UINT,w.HANDLE)
    open_cb=fn(user,'OpenClipboard',w.BOOL,w.HWND)
    empty=fn(user,'EmptyClipboard',w.BOOL)
    close=fn(user,'CloseClipboard',w.BOOL)
    alloc=fn(kernel,'GlobalAlloc',w.HANDLE,w.UINT,ctypes.c_size_t)
    lock=fn(kernel,'GlobalLock',ctypes.c_void_p,w.HANDLE)
    unlock=fn(kernel,'GlobalUnlock',w.BOOL,w.HANDLE)
    free=fn(kernel,'GlobalFree',w.HANDLE,w.HANDLE)
    formats={}
    try:
        for fmt,data in [(reg('PNG'),encode_png(a)),(17,dibv5(a))]:
            if not fmt:raise ctypes.WinError(ctypes.get_last_error())
            h=alloc(0x42,len(data))
            if not h:raise MemoryError('剪贴板内存不足')
            formats[fmt]=h
            pointer=lock(h)
            if not pointer:raise ctypes.WinError(ctypes.get_last_error())
            try:ctypes.memmove(pointer,data,len(data))
            finally:unlock(h)
        for _ in range(12):
            if open_cb(hwnd):break
            time.sleep(.025)
        else:raise RuntimeError('剪贴板正在被其他软件使用，请再试一次')
        try:
            if not empty():raise ctypes.WinError(ctypes.get_last_error())
            for fmt in list(formats):
                if not put(fmt,formats[fmt]):raise ctypes.WinError(ctypes.get_last_error())
                del formats[fmt] # system now owns this memory
        finally:close()
    finally:
        for h in formats.values():free(h)
