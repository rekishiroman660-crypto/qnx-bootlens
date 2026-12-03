"""Re-run actual CLI commands and render their recorded output as a silent demo.
This is a terminal transcript replay, not a target-OS screen recording.
Requires Pillow and ffmpeg only for video production, not for BootLens itself.
"""
import json
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'video'
MONO='/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'
SANS='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
BOLD='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
F=lambda p,s:ImageFont.truetype(p,s)
base=[sys.executable,'-m','bootlens']
steps=[
 ('01 / DECLARE','Make application assumptions visible', ['cat','examples/robot-contract.json'],12,
 'A resource provider, its consumer, and a timeout budget.\nThis contract describes the example application; it is not an OS guarantee.'),
 ('02 / INSPECT','Catch boot configuration mistakes',base+['examples/robot-broken.build','--contract','examples/robot-contract.json','--brief'],24,
 'Eight warnings: missing executable, linker path, foreground service and ordering.\nEach finding points to a source line; the full CLI adds repair guidance.'),
 ('03 / REPAIR','Fix the image and the startup sequence',['cat','examples/robot-fixed.build'],20,
 'Map the runtime linker, start the provider in background, then wait for its path.\nPackage the consumer and reduce the configured timeout to 2 seconds.'),
 ('04 / VERIFY','Re-run the same host checks',base+['examples/robot-fixed.build','--contract','examples/robot-contract.json','--brief'],18,
 'No findings within this static subset. Four image declarations, six boot actions.\nThe 8-to-2-second change is a timeout configuration change, not a measured speedup.'),
 ('05 / BOUNDARY','Unknown syntax never gets a clean verdict',base+['examples/unsupported.build','--brief'],16,
 'Includes need further analysis. BootLens returns INCOMPLETE with exit code 2.\nNo QNX SDK build, emulator boot or hardware result is claimed.'),
 ('06 / REPRODUCE','Local, inspectable and dependency-free at runtime',[sys.executable,'-m','unittest','discover','-s','tests'],14,
 'Core and local HTTP tests exercise repaired inputs, mutations, ELF headers and limits.\nRun the CLI with Python 3.10+; export structured JSON for your build pipeline.')
]
records=[]
for label,title,cmd,duration,caption in steps:
 start=time.perf_counter();r=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True);elapsed=time.perf_counter()-start
 display=['python' if x==sys.executable else x for x in cmd]
 records.append(dict(label=label,title=title,command=display,exit_code=r.returncode,elapsed_seconds=round(elapsed,6),stdout=r.stdout,stderr=r.stderr,duration_seconds=duration,caption=caption))
(OUT/'transcript.json').write_text(json.dumps(records,indent=2))
(OUT/'transcript.txt').write_text('\n\n'.join('$ '+' '.join(x['command'])+'\n'+x['stdout']+x['stderr']+f"\nexit={x['exit_code']}" for x in records))
encoder=subprocess.Popen(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size','1280x720','-framerate','2','-i','-','-an','-c:v','libx264','-preset','veryfast','-crf','25','-pix_fmt','yuv420p','-movflags','+faststart',str(OUT/'bootlens-demo.mp4')],stdin=subprocess.PIPE)
all_frames=sum(x['duration_seconds']*2 for x in records);frame_index=0
try:
 for idx,r in enumerate(records):
  raw_lines=[]
  for line in (r['stdout']+r['stderr']).splitlines():
   raw_lines+=textwrap.wrap(line,width=119,replace_whitespace=False,drop_whitespace=False) or ['']
  for f in range(r['duration_seconds']*2):
   im=Image.new('RGB',(1280,720),'#0b101b');d=ImageDraw.Draw(im)
   d.text((34,24),'BootLens',font=F(BOLD,32),fill='#79e5d3')
   d.text((222,37),'QNX 8.0  /  HOST PREFLIGHT',font=F(SANS,13),fill='#95a5bd')
   d.rounded_rectangle((1020,25,1246,62),radius=18,outline='#33435a',width=1)
   d.text((1041,36),'LINUX CLI  ·  ACTUAL OUTPUT',font=F(SANS,11),fill='#d8e4f6')
   title_size=24
   while d.textlength(r['title'],font=F(BOLD,title_size))>960:title_size-=1
   d.text((34,85),r['title'],font=F(BOLD,title_size),fill='#eef3fa')
   d.text((1050,91),r['label'],font=F(MONO,13),fill='#79e5d3')
   d.rounded_rectangle((32,135,1248,588),radius=12,fill='#121b2a',outline='#33435a')
   d.line((32,176,1248,176),fill='#33435a')
   d.text((52,148),'bootlens / terminal transcript replay',font=F(MONO,12),fill='#95a5bd')
   d.text((998,148),f"exit {r['exit_code']}  |  {r['elapsed_seconds']:.3f} s",font=F(MONO,12),fill='#ffc17a' if r['exit_code'] else '#79e5d3')
   cmdlines=textwrap.wrap('$ '+' '.join(r['command']),width=116)
   y=192
   for line in cmdlines:d.text((52,y),line,font=F(MONO,15),fill='#79e5d3');y+=20
   y+=9
   visible=min(len(raw_lines),max(0,(f-1)*3))
   for line in raw_lines[:visible]:
    if y>567: raise RuntimeError('Terminal output exceeds frame; paginate instead of hiding it')
    color='#ffc17a' if 'WARNING' in line else '#bd9bff' if 'COVERAGE' in line else '#dbe5f5'
    d.text((52,y),line,font=F(MONO,15),fill=color);y+=18
   for j,line in enumerate(r['caption'].split('\n')):d.text((34,614+j*25),line,font=F(SANS,17),fill='#edf3fc' if j==0 else '#a6b6cd')
   d.text((34,688),'No face · No audio · No target execution claimed',font=F(SANS,11),fill='#8294ae')
   d.line((34,675,1246,675),fill='#27354b',width=3)
   d.line((34,675,34+int(1212*frame_index/all_frames),675),fill='#79e5d3',width=3)
   if f==r['duration_seconds']*2-1:im.save(OUT/f'scene-{idx+1}.png')
   encoder.stdin.write(im.tobytes());frame_index+=1
 encoder.stdin.close()
 if encoder.wait()!=0:raise RuntimeError('ffmpeg failed')
except Exception:
 encoder.kill();raise
print(json.dumps({'duration_seconds':sum(x['duration_seconds'] for x in records),'scenes':len(records),'video_bytes':(OUT/'bootlens-demo.mp4').stat().st_size}))
