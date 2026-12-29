import os,sys,io,json,tempfile,traceback
from datetime import date,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
temp=tempfile.TemporaryDirectory(prefix='Shibai-',ignore_cleanup_errors=True)
CACHE=Path(temp.name)
from PySide6.QtCore import Qt,QMimeData,QByteArray,QProcess,QUrl,QTimer,QSize
from PySide6.QtGui import QPixmap,QImage,QImageReader,QPainter,QKeySequence,QShortcut,QDesktopServices,QIcon,QColor
from PySide6.QtWidgets import *
from PIL import Image,ImageChops,ImageDraw,ImageOps,ImageEnhance
from worker import source,render,export,enhance
from clipboard14 import clean_image,encode_png,write_windows,read_image
import lic
import updater
from version import APP_TITLE,__version__ as APP_VERSION
CONF=Path(os.environ.get('LOCALAPPDATA') or Path.home())/'Shibai'/'settings.json'
LICFILE=Path(os.environ.get('LOCALAPPDATA') or Path.home())/'Shibai'/'license.txt'
def settings():
    try:return json.loads(CONF.read_text('utf-8')) or {}
    except Exception:return {}
def remember(**kv):
    try:
        d=settings();d.update(kv);CONF.parent.mkdir(parents=True,exist_ok=True)
        CONF.write_text(json.dumps(d,ensure_ascii=False,indent=1),'utf-8')
    except Exception:pass
from PySide6.QtCore import QObject,QEvent

def btn(text,fn,primary=False):
    b=QPushButton(text)
    b.clicked.connect(lambda checked=False:fn())
    if primary:b.setObjectName('action')
    return b

def row(layout,*items):
    h=QHBoxLayout()
    for item in items:
        if item is None:h.addStretch()
        else:h.addWidget(item)
    layout.addLayout(h)

def combo(*items):
    c=QComboBox();c.addItems(items);return c

def alert(e):
    QMessageBox.warning(QApplication.activeWindow(),'拾白',str(e))

def thumb(path,box=40):
    """列表用的小缩略图：用 QImageReader 限尺寸解码，大图不会吃内存"""
    try:
        rd=QImageReader(str(path));rd.setAutoTransform(True)
        sz=rd.size()
        if not sz.isValid() or sz.width()<1:return QIcon()
        k=min(box/sz.width(),box/sz.height())
        rd.setScaledSize(QSize(max(1,int(sz.width()*k)),max(1,int(sz.height()*k))))
        im=rd.read()
        if im.isNull():return QIcon()
        pm=QPixmap.fromImage(im)
        cv=QPixmap(box,box);cv.fill(QColor('#F1F6F4'))
        p=QPainter(cv);p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(int((box-pm.width())/2),int((box-pm.height())/2),pm);p.end()
        return QIcon(cv)
    except Exception:
        return QIcon()

def show_image(a):
    return QImage(a.tobytes(),a.width,a.height,a.width*4,QImage.Format_RGBA8888).copy()

def copy_image(a):
    a=clean_image(a)
    if os.name=='nt':
        win=QApplication.activeWindow()
        write_windows(int(win.winId()) if win else 0,a)
        return
    mime=QMimeData()
    mime.setData('image/png',QByteArray(encode_png(a)))
    mime.setImageData(show_image(a))
    QApplication.clipboard().setMimeData(mime)

class CopyKeys(QObject):
    # 跨软件粘贴透明图受对方软件限制（不支持 alpha 的软件只会拿到 RGB），
    # 复制功能已从界面移除，按 Ctrl+C 不再复制，避免又粘出一张白底/黑底图。
    def eventFilter(self,obj,e):return False

def slider(lo,hi,value):
    s=QSlider(Qt.Horizontal);s.setRange(lo,hi);s.setValue(value);return s

class Canvas(QWidget):
    def __init__(self,editor):
        super().__init__()
        self.editor=editor
        self.setFocusPolicy(Qt.StrongFocus);self.setMouseTracking(True)
    def paintEvent(self,e):self.editor.paint(e)
    def mousePressEvent(self,e):self.setFocus();self.editor.begin(e)
    def mouseMoveEvent(self,e):self.editor.drag(e)
    def mouseReleaseEvent(self,e):self.editor.end(e)
    def wheelEvent(self,e):
        self.editor.zoom_at(e.angleDelta().y(),e.position());e.accept()
    def leaveEvent(self,e):
        self.editor.hover=None;self.update();super().leaveEvent(e)
    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Space and not e.isAutoRepeat():self.editor.set_pan(True);return
        super().keyPressEvent(e)
    def keyReleaseEvent(self,e):
        if e.key()==Qt.Key_Space and not e.isAutoRepeat():self.editor.set_pan(False);return
        super().keyReleaseEvent(e)

class Editor(QDialog):
    def __init__(self,parent,file,mask,out,fmt,ratio,fine):
        super().__init__(parent)
        self.setWindowTitle('局部精修  /  '+file.name);self.resize(1020,740)
        self.file,self.out,self.fmt,self.ratio=file,out,fmt,ratio
        self.a=source(file)
        if mask.size!=self.a.size:raise ValueError('请使用原图尺寸的透明 PNG')
        self.original=self.a;self.corrected=None;self.base=[mask,None];self.undo=[];self.redo=[];self.line=None
        self.dirty=False
        lay=QVBoxLayout(self)
        self.tool=combo('擦除','恢复','淡化白边');self.tool.setToolTip("淡化白边用于深色头发，请避开白衣和浅色毛绒");self.widths=slider(1,240,38);self.power=slider(1,100,100)
        self.label=QLabel();self.widths.valueChanged.connect(self.labels);self.power.valueChanged.connect(self.labels);self.labels()
        row(lay,self.tool,self.label,self.widths,QLabel('力度'),self.power,btn('撤销',self.back),btn('重做',self.forward))
        self.area=QScrollArea();self.area.setAlignment(Qt.AlignCenter)
        self.scale=1;self.canvas=Canvas(self);self.canvas.setCursor(Qt.CrossCursor);self.area.setWidget(self.canvas)
        lay.addWidget(self.area,1)
        self.bg=combo('黑底','白底','原图参考')
        self.zoom=slider(5,800,100);self.zoom.setFixedWidth(150)
        self.zoom.setToolTip('拖动调整画面比例；在画面上滚动滚轮也能缩放')
        self.zoom_pct=QLabel('100%');self.zoom_pct.setMinimumWidth(46)
        self.auto_fit=True;self.pan=False;self.panning=None;self.hover=None
        self.fine=QCheckBox('发丝 / 毛绒精修 · 去白边');self.fine.setChecked(fine)
        self.bg.currentIndexChanged.connect(self.repaint_canvas);self.zoom.valueChanged.connect(self.zoom_changed)
        self.fine.toggled.connect(self.rebuild)
        self.status=QLabel('空格＋拖动＝平移　Ctrl ＋/－＝笔径')
        row(lay,self.fine,self.bg,QLabel('画面比例'),self.zoom,self.zoom_pct,btn('适应',self.fit),None,self.status,btn('另存副本',self.save,True))
        for keys,fn in [('Ctrl+Z',self.back),('Ctrl+Y',self.forward),('Ctrl+V',self.paste_note),('Ctrl+=',self.bigger),('Ctrl++',self.bigger),('Ctrl+-',self.smaller)]:
            try:QShortcut(QKeySequence(keys),self,activated=fn)
            except Exception:pass
        self.mask=mask
        self.rebuild(False,False)
        QTimer.singleShot(0,self.fit)
        QTimer.singleShot(0,self.canvas.setFocus)
    def labels(self):
        self.label.setText('笔径 %d px'%self.widths.value())
        c=getattr(self,'canvas',None)
        if c is not None:c.update()
    def resizeEvent(self,e):
        super().resizeEvent(e)
        if getattr(self,'auto_fit',False):self.fit()
    def paste_note(self):
        self.status.setText('精修窗口不支持粘贴，请关闭后在主窗口按 Ctrl+V 添加图片')
    def rebuild(self,unused=False,dirty=True):
        i=int(self.fine.isChecked())
        if self.base[i] is None:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:self.corrected,self.base[i]=enhance(self.original,self.base[0])
            finally:QApplication.restoreOverrideCursor()
        self.a=self.corrected if i else self.original
        self.mask=self.base[i].copy()
        for line in self.undo:self.apply(line)
        self.dirty|=dirty;self.refresh()
    def apply(self,line):
        points,w,k,tool=line
        layer=Image.new('L',self.a.size);d=ImageDraw.Draw(layer)
        if len(points)>1:d.line(points,fill=abs(k),width=w,joint='curve')
        for x,y in [points[0],points[-1]]:
            r=w//2;d.ellipse((x-r,y-r,x+w-r-1,y+w-r-1),fill=abs(k))
        if tool==2:
            # White-background residue: attenuate highlights locally without cutting dark strands.
            luma=self.original.convert('L').point(lambda v:max(0,min(255,(v-65)*1.45)))
            layer=ImageChops.multiply(layer,luma)
            k=-1
        self.mask.paste(255 if k>0 else 0,(0,0,*self.a.size),layer)
    def refresh(self,*_):
        self.apply_scale(self.scale)
    def repaint_canvas(self,*_):
        self.canvas.update()
    def fit_scale(self):
        v=self.area.viewport();w,h=self.a.size
        if not w or not h:return 1.0
        return max(0.05,min(8.0,min(v.width()/w,v.height()/h)))
    def fit(self):
        self.auto_fit=True
        self.apply_scale(self.fit_scale())
        self.area.horizontalScrollBar().setValue(0);self.area.verticalScrollBar().setValue(0)
    def zoom_changed(self,value):
        self.auto_fit=False;self.apply_scale(value/100)
    def zoom_at(self,delta,pos):
        if not delta:return
        self.auto_fit=False
        self.apply_scale(self.scale*(1.25 if delta>0 else 0.8),pos)
    def apply_scale(self,scale,anchor=None):
        scale=max(0.05,min(8.0,scale));old=self.scale
        self.scale=scale
        # Only allocate the visible area at high magnification.
        self.canvas.setFixedSize(max(1,int(self.a.width*scale)),max(1,int(self.a.height*scale)))
        pct=int(round(scale*100))
        self.zoom_pct.setText('%d%%'%pct)
        if pct!=self.zoom.value():
            self.zoom.blockSignals(True);self.zoom.setValue(pct);self.zoom.blockSignals(False)
        if anchor is not None and old>0:
            hb,vb=self.area.horizontalScrollBar(),self.area.verticalScrollBar()
            ix,iy=anchor.x()/old,anchor.y()/old
            vx,vy=anchor.x()-hb.value(),anchor.y()-vb.value()
            hb.setValue(int(round(ix*scale-vx)));vb.setValue(int(round(iy*scale-vy)))
        self.canvas.update()
    def paint(self,event):
        from PySide6.QtGui import QPainter,QPen,QColor
        r=event.rect();s=self.scale
        box=(int(r.left()/s),int(r.top()/s),min(self.a.width,int(r.right()/s)+2),min(self.a.height,int(r.bottom()/s)+2))
        a=self.a.crop(box)
        bg=Image.new('RGBA',a.size,['#000000','white','#414247'][self.bg.currentIndex()])
        if self.bg.currentIndex()==2:bg=Image.blend(bg,a,.48)
        a.putalpha(ImageChops.darker(self.mask.crop(box),a.getchannel('A')))
        bg.alpha_composite(a)
        pic=show_image(bg)
        p=QPainter(self.canvas);p.setRenderHint(QPainter.SmoothPixmapTransform,True)
        from PySide6.QtCore import QRectF,QPointF
        p.drawImage(QRectF(box[0]*s,box[1]*s,a.width*s,a.height*s),pic)
        h=self.hover
        if h and not self.pan:
            # 画笔范围：白圈 + 深色描边，任何底色上都看得见
            rad=max(2.0,self.widths.value()*s/2.0);c=QPointF(h[0],h[1])
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0,0,0,190),1.0));p.drawEllipse(c,rad+1.0,rad+1.0)
            p.setPen(QPen(QColor(255,255,255,235),1.6));p.drawEllipse(c,rad,rad)
            p.setPen(QPen(QColor(0,0,0,120),1.0))
            p.drawLine(QPointF(c.x()-4,c.y()),QPointF(c.x()+4,c.y()));p.drawLine(QPointF(c.x(),c.y()-4),QPointF(c.x(),c.y()+4))
        p.end()
    def point(self,e):
        p=e.position();s=self.scale or 1
        return (int(p.x()/s),int(p.y()/s))
    def begin(self,e):
        pos=e.position()
        if e.button()==Qt.MiddleButton or (self.pan and e.button()==Qt.LeftButton):
            # 抓手：空格＋左键（或中键）拖动平移画面
            self.panning=(pos,self.area.horizontalScrollBar().value(),self.area.verticalScrollBar().value())
            self.canvas.setCursor(Qt.ClosedHandCursor);return
        if e.button()!=Qt.LeftButton:return
        self.hover=(pos.x(),pos.y())
        self.line=([self.point(e)],self.widths.value(),round(self.power.value()*2.55)*(1 if self.tool.currentIndex() else -1),self.tool.currentIndex())
        self.before=self.mask;self.redo=[];self.drag(e)
    def drag(self,e):
        pos=e.position()
        if self.panning:
            p0,h0,v0=self.panning
            self.area.horizontalScrollBar().setValue(int(round(h0-(pos.x()-p0.x()))))
            self.area.verticalScrollBar().setValue(int(round(v0-(pos.y()-p0.y()))))
            return
        self.hover=(pos.x(),pos.y())
        if self.line is None:self.canvas.update();return
        if self.point(e)!=self.line[0][-1]:self.line[0].append(self.point(e))
        self.mask=self.before.copy();self.apply(self.line);self.dirty=True;self.canvas.update()
    def end(self,e):
        if self.panning:
            self.panning=None;self.canvas.setCursor(Qt.OpenHandCursor if self.pan else Qt.CrossCursor);return
        if self.line:self.undo.append(self.line);self.line=None;self.before=None
    def set_pan(self,on):
        if self.pan==on:return
        self.pan=on
        if not self.panning:self.canvas.setCursor(Qt.OpenHandCursor if on else Qt.CrossCursor)
        self.canvas.update()
    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Space and not e.isAutoRepeat():self.set_pan(True);return
        super().keyPressEvent(e)
    def keyReleaseEvent(self,e):
        if e.key()==Qt.Key_Space and not e.isAutoRepeat():self.set_pan(False);return
        super().keyReleaseEvent(e)
    def changeEvent(self,e):
        # 切走窗口时松开空格收不到 keyRelease，这里兜底复位，避免抓手卡住
        if e.type()==QEvent.WindowDeactivate:self.panning=None;self.set_pan(False)
        super().changeEvent(e)
    def bigger(self):self.widths.setValue(min(240,max(self.widths.value()+1,int(round(self.widths.value()*1.25)))))
    def smaller(self):self.widths.setValue(max(1,min(self.widths.value()-1,int(self.widths.value()/1.25))))
    def back(self):
        if self.undo:self.redo.append(self.undo.pop());self.rebuild()
    def forward(self):
        if self.redo:self.undo.append(self.redo.pop());self.rebuild()
    def result(self):return ImageChops.darker(self.mask,self.a.getchannel('A'))
    def save(self):
        try:
            self.out.mkdir(parents=True,exist_ok=True)
            export(self.a.copy(),self.result(),self.out,self.file.stem+'_精修.png',self.fmt,self.ratio)
            self.dirty=False;self.status.setText('已另存副本')
        except Exception as e:alert(e)
    def reject(self):
        if not self.dirty or QMessageBox.question(self,'关闭','未另存的修改将丢失，确认关闭？')==QMessageBox.Yes:super().reject()

class Activate(QDialog):
    def __init__(self,parent=None,why=''):
        super().__init__(parent)
        self.setWindowTitle('拾白  ·  激活');self.setMinimumWidth(580)
        lay=QVBoxLayout(self);lay.setSpacing(10)
        tip=QLabel('把下面这串机器码发给提供方，换回激活码后粘贴到下面。');tip.setWordWrap(True)
        self.mc=QLabel(lic.machine_display())
        self.mc.setStyleSheet('font-size:22px;font-weight:bold;color:#087b69;letter-spacing:1px')
        self.mc.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(tip);lay.addWidget(self.mc)
        row(lay,btn('复制机器码',self.copy_mc),None)
        lay.addWidget(QLabel('激活码'))
        self.code=QPlainTextEdit();self.code.setPlaceholderText('粘贴以 SB1. 开头的一整串激活码');self.code.setFixedHeight(92)
        lay.addWidget(self.code)
        self.msg=QLabel(why);self.msg.setWordWrap(True);self.msg.setStyleSheet('color:#b3541e')
        lay.addWidget(self.msg)
        row(lay,None,btn('退出',self.reject),btn('激活',self.activate,True))
        self.payload=None
    def copy_mc(self):
        QApplication.clipboard().setText(lic.machine_display());self.msg.setText('机器码已复制，发给提供方即可')
    def activate(self):
        code=self.code.toPlainText().strip()
        if not code:self.msg.setText('先粘贴激活码');return
        ok,p,why=lic.check(code)
        if not ok:self.msg.setText(why);return
        st=lic.remote_state(p)
        if st=='deny':self.msg.setText('这张激活码已被停用，请联系提供方。');return
        try:
            LICFILE.parent.mkdir(parents=True,exist_ok=True);LICFILE.write_text(code,'utf-8')
        except Exception as e:self.msg.setText('激活信息保存失败：%s'%e);return
        if st=='ok':remember(last_ok=date.today().isoformat())
        self.payload=p;self.accept()

def read_license():
    try:return LICFILE.read_text('utf-8').strip()
    except Exception:return ''

def license_info():
    """返回 (侧栏文字, 是否已正式授权)"""
    ok,p,why=lic.check(read_license())
    if ok:return '授权：%s\n到期 %s'%(p.get('n') or p.get('id'),p.get('exp')),True
    t=lic.trial()
    if t['expired']:return '试用已结束 · 需要激活码',False
    return '试用中 · 还剩 %d 天'%t['left'],False

def gate():
    code=read_license();why=''
    if code:
        ok,p,why=lic.check(code)
        if ok:
            st=lic.remote_state(p)
            if st=='deny':
                try:LICFILE.unlink()
                except Exception:pass
                alert('这张授权已被停用，软件无法继续使用。')
                return False
            if st=='ok':remember(last_ok=date.today().isoformat())
            elif st=='offline':
                last=settings().get('last_ok','')
                try:days=(date.today()-datetime.strptime(last,'%Y-%m-%d').date()).days
                except Exception:days=10**4
                if days>lic.GRACE_DAYS:
                    alert('已经 %d 天没能联网校验授权，请联网后再打开。'%days)
                    return False
            return True
        # 有码但失效（到期/不是这台机器/被停用）：说明过授权，不再给试用
        d=Activate(None,why)
        return d.exec()==QDialog.Accepted
    t=lic.trial()
    if not t['expired']:
        return True
    d=Activate(None,'未激活试用 %d 天已结束，请把机器码发给提供方换取激活码。'%lic.TRIAL_DAYS)
    return d.exec()==QDialog.Accepted

class UpdateDialog(QDialog):
    """发现新版本：看说明 → 下载带进度。落地（覆盖文件/起安装包）交给 Main。"""
    def __init__(self,rel,parent=None):
        super().__init__(parent)
        self.rel=rel;self.file='';self.th=None;self.channel=None;self.asset=None
        self.setWindowTitle('拾白  ·  发现新版本');self.setMinimumWidth(580)
        v=QVBoxLayout(self);v.setContentsMargins(22,18,22,16);v.setSpacing(9)
        t=QLabel('发现新版本 <b>v%s</b>　　当前 v%s'%(rel.version,APP_VERSION));t.setObjectName('brandName')
        v.addWidget(t)
        try:
            self.channel,self.asset=updater.plan(rel)
        except Exception as e:
            self.channel=None
            t2=QLabel(str(e));t2.setWordWrap(True);v.addWidget(t2)
        if self.channel:
            mb=self.asset.size/1048576 if self.asset.size else 0
            size=('约 %.0f MB'%mb) if mb else '体积很小'
            if self.channel=='code':
                note='小更新 · 只替换程序文件（%s），不碰模型和运行库。已抠好的成品、输出目录、激活信息都不受影响。'%size
            else:
                note='完整安装包（%s）· 覆盖安装，模型和授权保留。'%size
            n=QLabel(note);n.setObjectName('brandSub');n.setWordWrap(True);v.addWidget(n)
        if rel.notes:
            box=QPlainTextEdit();box.setReadOnly(True);box.setPlainText(rel.notes);box.setFixedHeight(148)
            v.addWidget(box)
        self.bar=QProgressBar();self.bar.setFixedHeight(14);self.bar.setValue(0);self.bar.hide();v.addWidget(self.bar)
        self.tip=QLabel('');self.tip.setObjectName('brandSub');v.addWidget(self.tip)
        h=QHBoxLayout();h.addStretch()
        self.later=btn('稍后',self.reject);self.go=btn('立即更新',self.start,True)
        if not self.channel:self.go.setEnabled(False)
        h.addWidget(self.later);h.addWidget(self.go);v.addLayout(h)
    def start(self):
        if not self.channel:return
        dst=os.path.join(tempfile.gettempdir(),self.asset.name)
        self.go.setEnabled(False)
        self.later.setText('取消')
        try:self.later.clicked.disconnect()
        except Exception:pass
        self.later.clicked.connect(lambda checked=False:self.cancel())
        self.bar.show();self.tip.setText('准备下载…')
        self.th=updater.DownloadThread(self.asset,dst,self)
        self.th.tick.connect(self.on_tick);self.th.done.connect(self.on_done);self.th.failed.connect(self.on_fail)
        self.th.start()
    def cancel(self):
        if self.th:self.th.cancel();self.tip.setText('正在取消…')
    def on_tick(self,got,total,speed):
        if total:self.bar.setMaximum(total)
        self.bar.setValue(got)
        self.tip.setText('已下载 %.1f / %.1f MB　　%.1f MB/s'%(
            got/1048576,(total or 0)/1048576,speed/1048576))
    def on_done(self,path):
        try:
            updater.verify_file(path,self.asset)
            if self.channel=='code':updater.check_code_zip(path,self.rel.version)
        except Exception as e:
            self.on_fail(str(e));return
        self.bar.setValue(self.bar.maximum());self.file=path;self.accept()
    def on_fail(self,why):
        self.bar.hide();self.tip.setText('')
        if str(why)=='已取消':
            self.reject();return
        QMessageBox.warning(self,'拾白','更新没有完成：\n\n%s'%why)
        self.go.setEnabled(True)
        self.later.setText('稍后')
        try:self.later.clicked.disconnect()
        except Exception:pass
        self.later.clicked.connect(self.reject)
    def reject(self):
        if self.th and self.th.isRunning():self.th.cancel()
        super().reject()

class Main(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('%s    Windows %s'%(APP_TITLE,APP_VERSION))
        if (ROOT/'拾白.ico').is_file():
            self.setWindowIcon(QIcon(str(ROOT/'拾白.ico')))
        screen=QApplication.primaryScreen();w,h=1060,690
        if screen:
            area=screen.availableGeometry();w=min(w,area.width()-40);h=min(h,area.height()-60)
        self.resize(w,h)
        self.setAcceptDrops(True)
        self.setObjectName('root')
        self.files=[];self.results={};self.proc=None;self.count=0
        saved=settings().get('out')
        self.out=Path(saved) if saved else Path.home()/'Shibai-Output'
        root=QHBoxLayout(self);root.setContentsMargins(16,16,16,16);root.setSpacing(14)
        # ---------- 左卡片 ----------
        side=QFrame();side.setObjectName('card');side.setFixedWidth(272);root.addWidget(side)
        l=QVBoxLayout(side);l.setContentsMargins(18,18,18,16);l.setSpacing(9)
        brand=QHBoxLayout();brand.setSpacing(10);brand.setContentsMargins(0,0,0,0)
        pic=QLabel();pic.setFixedSize(48,48)
        if (ROOT/'assets'/'logo.png').is_file():
            pm=QPixmap(str(ROOT/'assets'/'logo.png')).scaled(48,48,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            pic.setPixmap(pm);pic.setAlignment(Qt.AlignCenter)
        brand.addWidget(pic,0,Qt.AlignVCenter)
        tv=QVBoxLayout();tv.setSpacing(2);tv.setContentsMargins(0,0,0,0)
        name=QLabel('拾白');name.setObjectName('brandName')
        sub=QLabel('电商批量抠图 · 离线版');sub.setObjectName('brandSub')
        tv.addStretch();tv.addWidget(name);tv.addWidget(sub);tv.addStretch()
        brand.addLayout(tv,1)
        l.addLayout(brand)
        hr=QFrame();hr.setObjectName('hr');hr.setFixedHeight(1);l.addWidget(hr)
        self.mode=combo('真人模特','服装平铺');self.fmt=combo('透明 PNG','白底 JPG','透明 + 白底')
        self.ratio=combo('原图尺寸','宽 1500','宽 2000','宽 2500','宽 3000')
        self.fine=QCheckBox('发丝 / 毛绒精修 · 去白边')
        for text,box in [('主体类型',self.mode),('精修选项',self.fine),('导出格式',self.fmt),('画布尺寸',self.ratio)]:
            g=QLabel(text);g.setObjectName('group');l.addWidget(g);l.addWidget(box)
        self.fine.setChecked(self.mode.currentIndex()==0)
        self.fine.setToolTip('真人模特默认开启；服装平铺默认关闭，需要时手动勾选')
        self.mode.currentIndexChanged.connect(self.mode_changed)
        l.addStretch()
        g=QLabel('输出目录');g.setObjectName('group');l.addWidget(g)
        self.dest=QLabel(str(self.out));self.dest.setObjectName('pill');self.dest.setWordWrap(True)
        l.addWidget(self.dest)
        self.change=btn('更改输出目录',self.choose)
        row(l,self.change,btn('打开文件夹',self.open))
        licbar=QFrame();licbar.setObjectName('licBar')
        bl=QHBoxLayout(licbar);bl.setContentsMargins(12,7,8,7);bl.setSpacing(8)
        self.lic=QLabel('');self.lic.setObjectName('licText');self.lic.setWordWrap(True)
        self.rel=btn('更换激活码',self.reactivate);self.rel.setObjectName('mini')
        bl.addWidget(self.lic,1);bl.addWidget(self.rel)
        l.addWidget(licbar)
        foot=QHBoxLayout();foot.setContentsMargins(0,0,0,0);foot.setSpacing(6)
        ver=QLabel('v%s'%APP_VERSION);ver.setObjectName('brandSub')
        self.off=btn('离线更新',self.pick_local);self.off.setObjectName('mini')
        self.off.setToolTip('选本地的更新包（zip 代码包或 exe 安装包）直接升级，不需要联网')
        self.upd=btn('检查更新',lambda:self.check_update(False));self.upd.setObjectName('mini')
        foot.addWidget(ver);foot.addStretch();foot.addWidget(self.off);foot.addWidget(self.upd);l.addLayout(foot)
        self.sync_lic()
        # ---------- 右卡片 ----------
        card=QFrame();card.setObjectName('card');root.addWidget(card,1)
        r=QVBoxLayout(card);r.setContentsMargins(18,16,18,16);r.setSpacing(12)
        self.actions=[btn('＋  添加图片',self.pick,True),btn('添加文件夹',self.folder),btn('粘贴图片  Ctrl+V',self.paste),btn('精修已有图',self.existing),btn('清空',self.clear)]
        for b in self.actions:b.setMinimumWidth(b.sizeHint().width())
        row(r,*self.actions,None)
        self.table=QTableWidget(0,3);self.table.setHorizontalHeaderLabels(['文件','状态','操作'])
        self.table.setShowGrid(False);self.table.setFrameShape(QFrame.NoFrame)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows);self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft|Qt.AlignVCenter)
        self.table.setColumnWidth(1,96);self.table.setColumnWidth(2,276)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(50);r.addWidget(self.table)
        self.info=QLabel('拖入图片或文件夹，或按 Ctrl+V 粘贴截图');self.info.setWordWrap(True)
        self.bar=QProgressBar();self.bar.setValue(0);self.bar.setFixedHeight(16);r.addWidget(self.bar)
        self.go=btn('开始批量抠图',self.start,True);self.go.setObjectName('big')
        row(r,self.info,None,self.go)
        self.controls=self.actions+[self.mode,self.fmt,self.ratio,self.fine,self.change]
        for c in (side,card):
            sh=QGraphicsDropShadowEffect(c);sh.setBlurRadius(30);sh.setColor(QColor(16,60,50,26));sh.setOffset(0,5);c.setGraphicsEffect(sh)
        QShortcut(QKeySequence('Ctrl+V'),self,activated=self.paste)
    # ---------------- 升级 ----------------
    def check_update(self,silent=False):
        if getattr(self,'_chk',None) is not None and self._chk.isRunning():return
        if updater.CheckThread is None:return
        self._silent=bool(silent)
        self.upd.setEnabled(False);self.upd.setText('检查中…')
        self._chk=updater.CheckThread(APP_VERSION,self)
        self._chk.done.connect(self.update_found)
        self._chk.failed.connect(self.update_failed)
        self._chk.start()
    def update_failed(self,why):
        self.upd.setEnabled(True);self.upd.setText('检查更新')
        if not self._silent:alert(why)
    def update_found(self,rel):
        self.upd.setEnabled(True);self.upd.setText('检查更新')
        if rel is None:
            if not self._silent:
                alert('已经是最新版本 v%s。'%APP_VERSION)
                remember(last_check=date.today().isoformat())
            return
        if self._silent and settings().get('skip_update')==rel.version:
            return                      # 这个版本用户点过"稍后"，不再打扰
        remember(last_check=date.today().isoformat())
        d=UpdateDialog(rel,self)
        if d.exec()==QDialog.Accepted:
            self.finish_update(rel,d.channel,d.file)
        else:
            remember(skip_update=rel.version)
    def finish_update(self,rel,channel,path):
        if channel=='code':
            try:
                changed,backup=updater.apply_code_zip(path,rel.version,str(ROOT))
            except Exception as e:
                alert(str(e));return
            self.info.setText('已更新到 v%s，正在重启…'%rel.version)
            QMessageBox.information(self,'拾白',
                '已更新到 v%s，共替换 %d 个程序文件。\n\n'
                '成品、输出目录、激活信息都不受影响。\n'
                '万一新版有问题，上一版文件备份在：\n%s'
                %(rel.version,len(changed),backup))
            try:updater.restart(str(ROOT))
            except Exception as e:alert('自动重启失败，请手动打开拾白：%s'%e)
            QApplication.instance().quit()
        else:
            try:updater.schedule_installer(path,str(ROOT))
            except Exception as e:
                alert('安装程序启动失败：%s\n请手动运行安装包。'%e);return
            QMessageBox.information(self,'拾白',
                '完整安装包已开始安装，软件会关闭，装完自动打开。\n进度可以在任务栏看到。')
            QApplication.instance().quit()
    def pick_local(self):
        """离线更新：用别人发来的更新包升级，完全不联网。
        白名单校验和自动下载走的是同一套，所以手工包的坑（解压错位置、包不完整）都能挡住。"""
        p,_=QFileDialog.getOpenFileName(self,'选择更新包','',
            '更新包 (*.zip *.exe);;代码包 (*.zip);;安装包 (*.exe)')
        if p:self.apply_local(p)
    def apply_local(self,path):
        f=Path(path)
        if not f.is_file():alert('找不到这个文件：\n%s'%f);return
        restart_needed=True
        try:
            if f.suffix.lower()=='.zip':
                ver=updater.zip_version(str(f))
                if not ver:
                    alert('这个 zip 里没有 version.py，不是拾白的代码包。\n请让提供方重新发一份。');return
                files=updater.check_code_zip(str(f),ver)
                if updater.is_newer(ver,APP_VERSION):
                    q='用本地代码包把 v%s 升级到 v%s？\n\n共 %d 个程序文件，几秒完成并自动重启。\n成品、输出目录、激活信息都不受影响。'%(APP_VERSION,ver,len(files))
                else:
                    q='这个包是 v%s，和当前 v%s 相同或更旧。\n\n确定要覆盖安装吗？（万一想回退到旧版就选“是”）'%(ver,APP_VERSION)
                if QMessageBox.question(self,'拾白',q)!=QMessageBox.Yes:return
                changed,backup=updater.apply_code_zip(str(f),ver,str(ROOT))
                QMessageBox.information(self,'拾白',
                    '已更新到 v%s，共替换 %d 个程序文件。\n\n'
                    '万一新版有问题，上一版的备份在：\n%s'%(ver,len(changed),backup))
            else:
                if QMessageBox.question(self,'拾白',
                    '用这个完整安装包覆盖升级吗？\n\n安装程序会自动关闭拾白，装完自动打开。\n'
                    '大约 1.7 GB，装之前确认磁盘有空间。')!=QMessageBox.Yes:return
                updater.schedule_installer(str(f),str(ROOT))
                QMessageBox.information(self,'拾白','安装程序已启动，软件会关闭，装完自动打开。')
                restart_needed=False        # 小助手负责重新拉起
        except Exception as e:
            alert('更新包没能装上：\n\n%s'%e);return
        if restart_needed:
            try:updater.restart(str(ROOT))
            except Exception as e:alert('自动重启失败，请手动打开拾白：%s'%e)
        QApplication.instance().quit()
    def sync_lic(self):
        text,on=license_info()
        self.lic.setText(text)
        self.lic.setStyleSheet('color:#087b69' if on else 'color:#b3541e;font-weight:bold')
        self.rel.setText('更换激活码' if on else '输入激活码')
    def reactivate(self):
        if self.proc:self.info.setText('正在处理图片，请先处理完再换激活码');return
        d=Activate(self,'粘贴新的激活码即可换码；机器码不变。')
        if d.exec()==QDialog.Accepted:self.sync_lic();self.info.setText('激活码已更新')
    def mode_changed(self,i):
        # 服装平铺默认不做发丝/毛绒精修，需要时手动勾；真人模特默认勾上
        self.fine.setChecked(i==0)
    def choose(self):
        d=QFileDialog.getExistingDirectory(self,'输出目录',str(self.out))
        if d:
            self.out=Path(d);self.dest.setText(d);remember(out=str(self.out))
            self.info.setText('输出目录已记住：%s'%d)
    def open(self):
        self.out.mkdir(parents=True,exist_ok=True);QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.out)))
    def pick(self):self.add(QFileDialog.getOpenFileNames(self,'添加图片','','图片 (*.png *.jpg *.jpeg *.heic *.heif *.webp *.tif *.tiff)')[0])
    def folder(self):
        d=QFileDialog.getExistingDirectory(self,'添加文件夹')
        if d:self.add([d])
    def dragEnterEvent(self,e):
        if not self.proc and (e.mimeData().hasUrls() or e.mimeData().hasImage()):e.acceptProposedAction()
    def dropEvent(self,e):self.paste(e.mimeData());e.acceptProposedAction()
    def paste(self,m=None):
        if self.proc:return
        try:
            if m is None:m=QApplication.clipboard().mimeData()
            if m is not None:
                urls=[u.toLocalFile() for u in m.urls() if u.isLocalFile()]
                if urls:self.add(urls);return
            self.count+=1;p=CACHE/('粘贴-%03d.png'%self.count)
            # 先自己解剪贴板（Photoshop 只给 DIB，Qt 的转换在 32 位 DIB 上会失败）
            a=read_image()
            if a is not None:
                a.convert('RGBA').save(p,'PNG',compress_level=1)
            else:
                img=m.imageData() if (m is not None and m.hasImage()) else None
                if img is None or img.isNull() or not img.save(str(p),'PNG'):
                    self.info.setText('没读到图片：在 PS 里按 Ctrl+C 后等一秒，再点这里或按 Ctrl+V');return
            self.add([p])
        except Exception as e:alert(e)
    def add(self,paths):
        if self.proc:return
        known=set(self.files)
        for p in map(Path,paths):
            for f in (sorted(p.rglob('*')) if p.is_dir() else [p]):
                if f in known or f.suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.heic','.heif','.tiff','.tif') or not f.is_file():continue
                i=len(self.files);known.add(f);self.files.append(f);self.table.insertRow(i)
                item=QTableWidgetItem(f.name);item.setToolTip(str(f));item.setIcon(thumb(f));self.table.setItem(i,0,item)
                self.table.setItem(i,1,QTableWidgetItem('待处理'));self.row_actions(i)
        self.info.setText('队列共 %d 张，开始时会处理全部图片'%len(self.files))
    def row_actions(self,i):
        """操作列：有成品才给精修/查看，删除每行都有"""
        w=QWidget();l=QHBoxLayout(w);l.setContentsMargins(2,2,2,2);l.setSpacing(6)
        if i in self.results:
            b1=btn('精修',lambda i=i:self.edit(i));b1.setObjectName('mini')
            b2=btn('查看',lambda i=i:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.results[i]))));b2.setObjectName('mini')
            l.addWidget(b1);l.addWidget(b2)
        b3=btn('删除',lambda i=i:self.remove(i));b3.setObjectName('mini')
        l.addWidget(b3);l.addStretch();self.table.setCellWidget(i,2,w)
    def remove(self,i):
        """从队列里去掉一行（已经抠出来的成品文件不删，输出目录里还在）"""
        if self.proc:self.info.setText('正在处理图片，先点停止再删除');return
        if not (0<=i<len(self.files)):return
        n=self.table.rowCount()
        states=[self.table.item(r,1).text() if self.table.item(r,1) else '待处理' for r in range(n)]
        tips=[(self.table.item(r,1).toolTip() if self.table.item(r,1) else '') for r in range(n)]
        name=self.files[i].name
        del self.files[i];del states[i];del tips[i]
        self.results={(k if k<i else k-1):v for k,v in self.results.items() if k!=i}
        self.rebuild(states,tips)
        if not self.files:self.bar.setValue(0)
        self.info.setText('已移除 %s，队列剩 %d 张'%(name,len(self.files)))
    def rebuild(self,states=None,tips=None):
        """按 self.files / self.results 重画整张表，删行后按钮下标才不会错位"""
        sel=self.table.currentRow()
        self.table.setRowCount(0)
        for i,f in enumerate(self.files):
            self.table.insertRow(i)
            it=QTableWidgetItem(f.name);it.setToolTip(str(f));it.setIcon(thumb(f));self.table.setItem(i,0,it)
            st=QTableWidgetItem(states[i] if states else '待处理')
            if tips and tips[i]:st.setToolTip(tips[i])
            self.table.setItem(i,1,st);self.row_actions(i)
        if 0<=sel<self.table.rowCount():self.table.selectRow(sel)
    def refresh_actions(self):
        """处理结束后把每行的删除按钮补回来（处理中途按钮是被清掉的）"""
        n=self.table.rowCount()
        states=[self.table.item(r,1).text() if self.table.item(r,1) else '待处理' for r in range(n)]
        tips=[(self.table.item(r,1).toolTip() if self.table.item(r,1) else '') for r in range(n)]
        self.rebuild(states,tips)
    def clear(self):
        self.files.clear();self.results.clear();self.table.setRowCount(0);self.bar.setValue(0);self.info.setText('队列已清空')
    def existing(self):
        f=QFileDialog.getOpenFileName(self,'选择原图')[0]
        if not f:return
        p=QFileDialog.getOpenFileName(self,'选择原尺寸透明 PNG','','PNG (*.png)')[0]
        if not p:return
        try:Editor(self,Path(f),Image.open(p).getchannel('A'),self.out,self.fmt.currentIndex(),self.ratio.currentIndex(),self.fine.isChecked()).exec()
        except Exception as e:alert(e)
    def start(self):
        if self.proc:
            self.stopping=True;self.proc.kill();return
        if not self.files:self.info.setText('请先添加图片');return
        self.stopping=False;self.fatal='';self.results.clear();self.bar.setRange(0,len(self.files));self.bar.setValue(0)
        for i in range(len(self.files)):
            self.table.removeCellWidget(i,2);self.table.takeItem(i,2);self.table.setItem(i,1,QTableWidgetItem('等待'))
        self.batch=Path(tempfile.mkdtemp(dir=CACHE));self.idx=0
        self.opts=(self.out,self.fmt.currentIndex(),self.ratio.currentIndex(),self.fine.isChecked())
        args=[list(map(str,self.files)),str(self.out),self.mode.currentIndex(),*self.opts[1:3],str(self.batch),self.opts[3]]
        for c in self.controls:c.setEnabled(False)
        self.info.setText('加载本地模型，请稍候…');self.go.setText('停止')
        self.proc=QProcess(self);self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.finished.connect(self.finish)
        exe=Path(sys.executable).with_name('python.exe') if os.name=='nt' else Path(sys.executable)
        self.proc.start(str(exe),['-X','utf8','-u',str(ROOT/'worker.py')])
        if not self.proc.waitForStarted(5000):self.fatal='启动失败';self.finish(-1);return
        self.proc.write(json.dumps(args).encode('ascii'));self.proc.closeWriteChannel()
    def read(self):
        while self.proc and self.proc.canReadLine():
            line=bytes(self.proc.readLine())
            try:kind,val=json.loads(line)
            except Exception:continue
            if kind=='fatal':self.fatal=val;continue
            if kind=='start':
                self.idx=int(val);self.table.item(self.idx,1).setText('处理中');self.info.setText(f'正在处理 {self.idx+1} / {len(self.files)}');continue
            i=self.idx;self.bar.setValue(i+1)
            if self.files:self.info.setText('正在处理 %d / %d  ·  %d%%'%(i+1,len(self.files),round((i+1)*100/len(self.files))))
            if kind=='error':
                self.table.item(i,1).setText('失败');self.table.item(i,1).setToolTip(val)
                self.row_actions(i);continue
            if kind!='ok':continue
            self.table.item(i,1).setText('完成');self.results[i]=Path(val);self.row_actions(i)
            if len(self.results)==1:self.table.selectRow(i)
    def finish(self,code,*_):
        if not self.proc:return
        self.read();err=bytes(self.proc.readAllStandardError()).decode('utf8','replace')
        self.proc.deleteLater();self.proc=None
        for c in self.controls:c.setEnabled(True)
        self.go.setText('重新处理全部')
        self.refresh_actions()
        if self.stopping:self.info.setText('已停止，已完成的成品已保留')
        elif code or self.fatal:self.info.setText(self.fatal or err[-200:] or '引擎异常退出，请检查可用内存')
        else:self.info.setText(f'成功 {len(self.results)} 张，失败 {len(self.files)-len(self.results)} 张')
    def edit(self,i):
        try:
            batch=getattr(self,'batch',None)
            p=batch/str(i)/'base.png' if batch else None
            if not p or not p.is_file():raise RuntimeError('这一行没有可精修的中间结果（抠图可能已失败），请重新处理该图片')
            with Image.open(p) as im:m=im.convert('L')
            Editor(self,self.files[i],m,*self.opts).exec()
        except Exception as e:alert(e)
    def closeEvent(self,e):
        if self.proc:self.proc.kill();self.proc.waitForFinished(3000)
        e.accept()

def style(app):
    ck=(ROOT/'assets'/'check.png').as_posix()
    app.setStyleSheet('''
    QWidget#root, QDialog {background:#F4F8F6}
    QWidget {font:13px "Microsoft YaHei UI";color:#26332f}
    QFrame#card {background:#FFFFFF;border:1px solid #E9F1EE;border-radius:18px}
    QFrame#hr {background:#EFF4F2;border:0}
    QLabel {background:transparent}
    QLabel#brandName {font-size:20px;font-weight:700;color:#0D2B25}
    QLabel#brandSub {font-size:11px;color:#8A9C97}
    QLabel#group {font-size:11px;color:#8A9C97;font-weight:600;padding-left:2px;padding-top:4px}
    QLabel#pill {background:#F3F7F5;border-radius:9px;padding:7px 10px;color:#637972;font-size:12px}
    QLabel#licText {font-size:11px;font-weight:600;color:#B3541E}
    QComboBox {background:#FFFFFF;border:1px solid #DDE9E5;border-radius:10px;padding:7px 10px;min-height:19px}
    QComboBox:hover {border-color:#A6CFC4}
    QComboBox::drop-down {border:0;width:20px}
    QComboBox QAbstractItemView {background:#FFFFFF;border:1px solid #DDE9E5;border-radius:10px;padding:4px;outline:0;selection-background-color:#E7F4F0;selection-color:#0D2B25}
    QPushButton {background:#FFFFFF;border:1px solid #DDE9E5;border-radius:11px;padding:7px 13px;color:#2A4440}
    QPushButton:hover {background:#F2F9F7;border-color:#A6CFC4}
    QPushButton:pressed {background:#E7F4F0}
    QPushButton#action {background:#087B69;border:0;color:#FFFFFF;font-weight:600}
    QPushButton#action:hover {background:#0A8E79}
    QPushButton#action:disabled {background:#C4DAD3;color:#F3F8F6}
    QPushButton#big {background:#087B69;border:0;color:#FFFFFF;font-weight:700;font-size:15px;border-radius:14px;padding:11px 26px}
    QPushButton#big:hover {background:#0A8E79}
    QPushButton#big:disabled {background:#C4DAD3;color:#F3F8F6}
    QPushButton#mini {padding:5px 10px;font-size:12px;border-radius:9px}
    QFrame#licBar {background:#EDF7F3;border:1px solid #DCEFE8;border-radius:12px}
    QCheckBox {spacing:8px;color:#2A4440}
    QCheckBox::indicator {width:17px;height:17px;border:1px solid #C6DCD5;border-radius:6px;background:#FFFFFF}
    QCheckBox::indicator:hover {border-color:#8FC6B8}
    QCheckBox::indicator:checked {background:#087B69;border-color:#087B69;image:url(%s)}
    QTableWidget {background:#FFFFFF;border:0;gridline-color:transparent;outline:0}
    QTableWidget::item {padding:2px 4px;border-bottom:1px solid #F1F6F4;color:#2A4440}
    QTableWidget::item:selected {background:#E9F6F2;color:#0D2B25}
    QTableWidget::item:hover {background:#F7FBFA}
    QHeaderView::section {background:#FFFFFF;border:0;border-bottom:1px solid #E9F1EE;color:#8A9C97;font-size:11px;font-weight:600;padding:8px 6px}
    QTableCornerButton::section {background:#FFFFFF;border:0}
    QProgressBar {border:0;background:#E8F1EE;border-radius:8px;color:transparent}
    QProgressBar::chunk {background:#087B69;border-radius:8px}
    QScrollBar:vertical {background:transparent;width:10px;margin:2px}
    QScrollBar::handle:vertical {background:#D7E6E1;border-radius:5px;min-height:30px}
    QScrollBar::handle:vertical:hover {background:#BFD8D0}
    QScrollBar::add-line,QScrollBar::sub-line {height:0;width:0}
    QScrollBar:horizontal {background:transparent;height:10px;margin:2px}
    QScrollBar::handle:horizontal {background:#D7E6E1;border-radius:5px;min-width:30px}
    QPlainTextEdit {background:#FFFFFF;border:1px solid #DDE9E5;border-radius:10px;padding:8px}
    QScrollArea {background:#F4F8F6;border:0}
    QScrollArea > QWidget > QWidget {background:#F4F8F6}
    QSlider::groove:horizontal {height:6px;background:#E4EEEA;border-radius:3px}
    QSlider::sub-page:horizontal {background:#9AD6C6;border-radius:3px}
    QSlider::handle:horizontal {width:16px;height:16px;margin:-6px 0;border-radius:8px;background:#087B69}
    ''' % ck)

def auto_check(win):
    """启动后静默检查一次（每天最多一次）：有新版才提示，没网/没配置源一律不打扰。"""
    try:
        if settings().get('last_check')==date.today().isoformat():return
        remember(last_check=date.today().isoformat())
        win.check_update(True)
    except Exception:
        pass

def main():
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    if (ROOT/'拾白.ico').is_file():
        app.setWindowIcon(QIcon(str(ROOT/'拾白.ico')))
    style(app)
    sys.excepthook=lambda t,v,tb:alert(str(v))
    if not gate():return 0
    win=Main();win.show()
    QTimer.singleShot(8000,lambda:auto_check(win))
    return app.exec()
if __name__=='__main__':sys.exit(main())
