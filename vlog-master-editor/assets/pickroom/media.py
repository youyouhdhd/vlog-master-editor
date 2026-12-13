from pathlib import Path
import os,subprocess,json,re,mmap,shutil,hashlib,datetime,math,array
try:
 from PIL import Image,ImageOps,ExifTags
except ImportError:Image=None
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)
def run(args,timeout=1800):
 return subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=timeout,creationflags=FLAGS).stdout
def ff(src,*args):
 return run(['ffmpeg','-nostdin','-y','-loglevel','error','-protocol_whitelist','file,pipe','-threads','3','-i',str(src),*map(str,args)])
def probe(f):
 return json.loads(run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_format','-of','json',str(f)],45))
def hashfile(f):
 h=hashlib.sha256()
 with f.open('rb') as a:
  for b in iter(lambda:a.read(2**20),b''):h.update(b)
 return h.hexdigest()
def metadata(f,kind):
 m={};w=h=0;dur=0
 if kind=='图片' and Image:
  try:
   with Image.open(f) as im:
    w,h=im.size;e=im.getexif()
    if e.get(274,1)>=5:w,h=h,w
    try:ex={**dict(e),**e.get_ifd(34665)}
    except:ex=dict(e)
    for n,k in [(36867,'拍摄时间'),(306,'图像时间'),(271,'厂商'),(272,'机型'),(42036,'镜头'),(33437,'光圈'),(33434,'曝光秒'),(34855,'ISO'),(37386,'焦距 mm'),(305,'软件'),(274,'方向标记'),(270,'描述')]:
     if n in ex:m[k]=str(ex[n])[:512]
    m['格式']=str(im.format);m['色彩模式']=str(im.mode)
    return w,h,0,m
  except:pass
 if kind!='其他':
  a=probe(f);fmt=a['format'];dur=float(fmt.get('duration',0) or 0);m['容器']=fmt.get('format_name')
  for s in a['streams']:
   if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic'):
    w=s.get('width',0);h=s.get('height',0);rot=next((i.get('rotation',0) for i in s.get('side_data_list',[]) if 'rotation' in i),0)
    if rot%180:w,h=h,w
    m.update({'画面编码':s.get('codec_name'),'帧率':s.get('avg_frame_rate'),'旋转角度':rot,'像素格式':s.get('pix_fmt'),'色彩空间':s.get('color_space')})
   if s.get('codec_type')=='audio':m.update({'音频编码':s.get('codec_name'),'采样率 Hz':s.get('sample_rate'),'声道数':s.get('channels')})
   for k,v in s.get('tags',{}).items():
    if k in ('creation_time','language','title'):m[k]=str(v)[:300]
  for k,v in fmt.get('tags',{}).items():
   if k.lower() in ('artist','title','album','genre','date','comment','composer','creation_time','encoder','copyright','track','make','model','album_artist'):m[k]=str(v)[:500]
  if 'bit_rate' in fmt:m['总码率 kbps']=round(int(fmt['bit_rate'])/1000)
 return w,h,round(dur,3),{k:v for k,v in m.items() if v is not None}
def extract(f,to):
 if not f.stat().st_size:return False
 with f.open('rb') as fp,mmap.mmap(fp.fileno(),0,access=mmap.ACCESS_READ) as b:
  pos=b.find(b'ftyp',100)
  while pos>=4:
   if b[pos+4:pos+8] in (b'mp42',b'mp41',b'isom',b'qt  ',b'avc1',b'iso6',b'3gp4') and 12<=int.from_bytes(b[pos-4:pos],'big')<=1024:
    with to.open('wb') as g:
     for i in range(pos-4,len(b),2**20):g.write(b[i:i+2**20])
    try:
     if any(s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic') for s in probe(to)['streams']):return True
    except:pass
    to.unlink(missing_ok=True)
   pos=b.find(b'ftyp',pos+4)
 return False
def video(src,dst):
 ff(src,'-map','0:v:0','-map','0:a:0?','-vf','scale=1280:1080:force_original_aspect_ratio=decrease:force_divisible_by=2','-c:v','libx264','-threads','3','-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',dst)
def wave(f,d):
 a=array.array('h');a.frombytes(ff(f,'-t',min(d or 600,3600),'-vn','-ac','1','-ar','2000','-f','s16le','-'))
 n=max(1,len(a)//112);peaks=[max(map(abs,a[j*n:(j+1)*n]),default=0) for j in range(112)]
 return [round((v/max(1,max(peaks)))**.65*100) for v in peaks]
def prepare(root,k,name,path,modified,role,ext,partner=None):
 f=root/'original'/(k+ext);kind='图片' if ext in '.jpg .jpeg .png .gif .heic .heif .webp .tif .tiff .avif .bmp .dng .jpe .jfif'.split() else '视频' if ext in '.mp4 .mov .mkv .avi .m4v .webm .mts .m2ts .wmv .3gp .mpg .mpeg .flv .mxf'.split() else '音频' if ext in '.mp3 .wav .opus .aiff .aif .aac .m4a .ogg .oga .flac .wma .ac3 .amr .caf .mka'.split() else '其他'
 warn=[];w=h=dur=live=0;meta={};pic=root/'thumb'/(k+'.jpg');preview='';peaks=[]
 try:
  w,h,dur,meta=metadata(f,kind)
  if kind=='视频' and not w and meta.get('音频编码'):kind='音频'
 except Exception:warn.append('格式信息不完整')
 if kind in ('图片','视频'):
  try:
   if kind=='图片' and Image:
    try:
     with Image.open(f) as img:
      img.draft('RGB',(960,800));im=ImageOps.exif_transpose(img);im.thumbnail((960,800));im.convert('RGB').save(pic,quality=88)
    except:ff(f,'-frames:v','1','-vf','scale=960:800:force_original_aspect_ratio=decrease','-q:v','3',pic)
   else:ff(f,'-ss',min(4,dur*.22),'-frames:v','1','-vf','scale=960:800:force_original_aspect_ratio=decrease','-q:v','3',pic)
  except:warn.append('缩略图不可用')
 if kind=='视频':
  try:
   preview='preview/'+k+'.mp4';video(f,root/preview)
  except:warn.append('视频转码失败，尝试原件');preview=''
 if kind=='音频':
  try:
   peaks=wave(f,dur)
   if ext not in ('.mp3','.ogg','.wav','.m4a','.flac'):
    preview='preview/'+k+'.mp3';ff(f,'-vn','-c:a','libmp3lame','-q:a','3',root/preview)
  except:warn.append('部分音频预览不可用');preview=''
 if kind=='图片':
  raw=root/'live'/(k+'.mp4')
  try:
   if partner:shutil.copyfile(partner,raw)
   if partner or (ext in ('.jpg','.jpeg','.heic','.heif','.avif') and extract(f,raw)):
    lw,lh,live,lm=metadata(raw,'视频')
    if not lw or not live:raise ValueError()
    meta.update({'动态来源':'同名视频' if partner else '照片内嵌','动态编码':lm.get('画面编码'),'动态分辨率':f'{lw} × {lh}'})
    video(raw,root/'live_h264'/(k+'.mp4'))
  except:live=0;warn.append('动态预览转换失败')
 thumb=pic.is_file() and pic.stat().st_size>0
 if kind=='图片' and ext not in ('.jpg','.jpeg','.png','.webp','.avif','.gif','.bmp') and thumb:preview='thumb/'+pic.name
 source=next((q for q in ('拍摄时间','creation_time','图像时间') if meta.get(q)),'文件修改时间')
 stamp=meta.get('拍摄时间') or meta.get('creation_time') or meta.get('图像时间') or modified
 if stamp and ('T' in stamp):
  try:stamp=datetime.datetime.fromisoformat(stamp.replace('Z','+00:00')).astimezone().isoformat()
  except ValueError:pass
 match=re.search(r'(\d{4})[:-]?(\d\d)[:-]?(\d\d)[ T_](\d\d):?(\d\d):?(\d\d)',stamp or '')
 date,tm=('-'.join(match.groups()[:3]),':'.join(match.groups()[3:])) if match else ('','')
 return dict(id=k,kind=kind,name=name,path=path,size=f.stat().st_size,src='original/'+f.name,ext=ext,modified=modified,dateSource=source,meta=meta,w=w,h=h,orient=('横幅' if w>h else '竖幅' if h>w else '方形') if w else '',date=date,time=tm,cat=role if kind=='音频' else kind,scene=Path(name).stem,links=[],live=live,video=kind=='视频',duration=dur,preview=preview,thumb=thumb,wave=peaks,use=[],warning=' · '.join(warn))
