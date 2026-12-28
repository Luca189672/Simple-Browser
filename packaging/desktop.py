"""Assemble Windows and macOS launchers from Linux after packaging/java.sh."""
import os
from pathlib import Path
import plistlib
import struct
import subprocess as sp
import zipfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
build = root / 'build'
dist = root / 'dist'
jar = build/'simple-browser.jar'
assert jar.exists(), "Build the jar first"
dist.mkdir(exist_ok=True)
sp.run(['sh','-n','desktop/macos.sh'],check=True)
sp.run(['convert','assets/globe.png','-define','icon:auto-resize=256,128,64,48,32,16','build/globe.ico'],check=True)
(build/'icon.rc').write_text('1 ICON "build/globe.ico"\n',encoding='ascii')
cc=os.environ.get('WIN_CC','x86_64-w64-mingw32-gcc')
sp.run(['x86_64-w64-mingw32-windres','--preprocessor=cat','build/icon.rc','-O','coff','-o','build/icon.o'],check=True)
sp.run([cc,'-Wall','-O2','-s','-municode','-mwindows','-static','desktop/windows.c','build/icon.o',
        '-o','build/Simple Browser.exe','-lbcrypt','-lurlmon','-lole32','-lshell32','-luuid'],check=True)
with zipfile.ZipFile(dist/'Simple-Browser-Windows-x64.zip','w',zipfile.ZIP_DEFLATED) as z:
    for f in [build/'Simple Browser.exe',jar]:
        z.write(f,'Simple Browser/'+f.name)
def chunk(tag, data):
    return tag+struct.pack('>I',len(data)+8)+data
icons=[]
for tag,size in [(b'icp4',16),(b'icp5',32),(b'icp6',64),(b'ic07',128),(b'ic08',256),(b'ic09',512)]:
    data=sp.check_output(['convert','assets/globe.png','-resize',str(size),'png32:-'])
    icons.append(chunk(tag,data))
prefix='Simple Browser.app/Contents/'
info=dict(CFBundleName='Simple Browser',CFBundleDisplayName='Simple Browser',
          CFBundlePackageType='APPL',CFBundleVersion='5',CFBundleShortVersionString='0.5.0',
          CFBundleExecutable='SimpleBrowser',CFBundleIconFile='globe.icns',
          CFBundleIdentifier='io.github.luca189672.SimpleBrowser', NSHighResolutionCapable=True)
with zipfile.ZipFile(dist/'Simple-Browser-macOS.zip','w',zipfile.ZIP_DEFLATED) as z:
    z.writestr(prefix+'Info.plist',plistlib.dumps(info))
    z.writestr(prefix+'Resources/globe.icns',chunk(b'icns',b''.join(icons)))
    z.write(jar,prefix+'Resources/'+jar.name)
    executable=zipfile.ZipInfo(prefix+'MacOS/SimpleBrowser')
    executable.create_system=3
    executable.external_attr=0o100755<<16
    z.writestr(executable,Path('desktop/macos.sh').read_bytes())
