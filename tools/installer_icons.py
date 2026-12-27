"""Package browser icons from developer-provided artwork using macOS sips."""
import json
import hashlib
import re
import pathlib
import struct
import subprocess
import xml.etree.ElementTree as ET


def prepare_icons(source, output, *, maskable=None, pinned=None):
    public = pathlib.Path(output)/'public'
    icons = public/'icons'
    icons.mkdir(exist_ok=True)
    source = pathlib.Path(source)
    if source.read_bytes()[:8] != b'\x89PNG\r\n\x1a\n' or source.stat().st_size>4*1024*1024:
        raise ValueError('App icon must be a PNG no larger than 4 MiB')
    paths = [(32,'favicon-32.png'),(192,'app-192.png'),(512,'app-512.png'),(180,'apple-touch-icon.png'),(150,'mstile-150.png')]
    for size, name in paths:
        subprocess.run(['sips','-z',str(size),str(size),str(source),'--out',str(icons/name)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    frames=[]
    for size in (16,32,48):
        path=icons/f'favicon-{size}.png'
        subprocess.run(['sips','-z',str(size),str(size),str(source),'--out',str(path)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        frames.append((size,path.read_bytes()))
    offset=6+16*len(frames)
    entries=[]
    for size,data in frames:
        entries.append(struct.pack('<BBBBHHII',size,size,0,0,1,32,len(data),offset));offset+=len(data)
    (public/'favicon.ico').write_bytes(struct.pack('<HHH',0,1,len(frames))+b''.join(entries)+b''.join(data for _,data in frames))
    manifest={'name':'App downloads','short_name':'App','start_url':'/','scope':'/','display':'browser','icons':[
        {'src':'/icons/app-192.png','sizes':'192x192','type':'image/png','purpose':'any'},
        {'src':'/icons/app-512.png','sizes':'512x512','type':'image/png','purpose':'any'}]}
    if maskable:
        maskable=pathlib.Path(maskable)
        if maskable.read_bytes()[:8]!=b'\x89PNG\r\n\x1a\n': raise ValueError('Maskable icon must be a PNG')
        subprocess.run(['sips','-z','512','512',str(maskable),'--out',str(icons/'app-maskable-512.png')],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        manifest['icons'].append({'src':'/icons/app-maskable-512.png','sizes':'512x512','type':'image/png','purpose':'maskable'})
    links='<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48"><link rel="icon" href="/icons/favicon-32.png" sizes="32x32" type="image/png"><link rel="apple-touch-icon" href="/icons/apple-touch-icon.png" sizes="180x180"><link rel="manifest" href="/site.webmanifest"><meta name="msapplication-config" content="/browserconfig.xml">'
    if pinned:
        tree=ET.parse(pinned)
        allowed={'svg','g','path','rect','circle','ellipse','polygon','polyline','line'}
        for element in tree.iter():
            if element.tag.split('}')[-1] not in allowed or any(key.lower().startswith('on') or 'href' in key.lower() or 'url(' in str(value).lower() for key,value in element.attrib.items()):
                raise ValueError('Pinned icon must contain only self-contained SVG shapes')
        if tree.getroot().get('viewBox') != '0 0 16 16':
            raise ValueError('Pinned SVG viewBox must be 0 0 16 16')
        tree.write(icons/'safari-pinned-tab.svg',encoding='utf-8',xml_declaration=True)
        links+='<link rel="mask-icon" href="/icons/safari-pinned-tab.svg" color="#333333">'
    artwork=source.read_bytes()+(pathlib.Path(maskable).read_bytes() if maskable else b'')+(pathlib.Path(pinned).read_bytes() if pinned else b'')
    version=hashlib.sha256(artwork).hexdigest()[:16]
    for icon in manifest['icons']: icon['src']+='?v='+version
    links=re.sub(r'((?:href|content)=")(/[^"]+)(")',lambda match:match[1]+match[2]+'?v='+version+match[3],links)
    (public/'site.webmanifest').write_text(json.dumps(manifest,indent=2)+'\n')
    (public/'browserconfig.xml').write_text('<?xml version="1.0"?><browserconfig><msapplication><tile><square150x150logo src="/icons/mstile-150.png?v=VERSION"/><TileColor>#ffffff</TileColor></tile></msapplication></browserconfig>'.replace('VERSION',version))
    return links
