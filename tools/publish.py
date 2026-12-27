#!/usr/bin/env python3
"""Prepare/deploy one app's signed packaging result without reserving another build."""
import argparse
import datetime
import hashlib
import html
import json
import os
import pathlib
import plistlib
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

KIT = pathlib.Path(__file__).resolve().parents[1]


class SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(req.full_url)[:2] != urllib.parse.urlsplit(newurl)[:2]:
            raise ValueError('Refusing cross-origin redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(origin, path, value=None, token=None):
    headers = {'Content-Type':'application/json'}
    if token:
        headers['Authorization'] = 'Bearer '+token
    req = urllib.request.Request(origin+path, data=None if value is None else json.dumps(value).encode(), headers=headers)
    with urllib.request.build_opener(SameOriginRedirect()).open(req, timeout=60) as reply:
        return json.load(reply)


def prepare(result, origin, output, notes):
    if result.get('schema_version') != 1 or result.get('status') != 'packaged':
        raise ValueError('Expected packager result.json schema 1')
    targets = result['targets']
    if len({t['id'] for t in targets}) != len(targets) or any(t['platform'] not in ('ios','macos','catalyst') for t in targets):
        raise ValueError('Unique target IDs and supported platforms required')
    ios = [target for target in targets if target['platform'] == 'ios']
    mac = [target for target in targets if target['platform'] in ('macos','catalyst')]
    if len(ios) > 1 or len(mac) > 1 or not targets:
        raise ValueError('Publish one iOS and/or one Mac target per app site')
    primary = (ios or mac)[0]
    if any(not t.get('minimum_os_version') for t in targets):
        raise ValueError('Signed receipt must supply minimum_os_version for every target')
    build = str(result['build_number'])
    source = result['source_commit']
    if not build.isdigit() or not 1 <= int(build) <= 9999 or len(source) not in (40, 64) or any(c not in "0123456789abcdef" for c in source):
        raise ValueError('Invalid source/build')
    output.mkdir(parents=True, exist_ok=False)
    files = ['package.json','package-lock.json','vercel.json','public/installer.js',
             'lib/current-release.json','lib/published-builds.json','lib/installer.html']
    files += ['api/'+name for name in ['bootstrap.js','symbol-status.js','build-number.js','diagnostics.js','download.js','installer.js','releases.js','reports.js','symbols.js']]
    files += ['lib/'+name for name in ['build-counter.js','current-release.js','release-history.js','symbolicate.js']]
    for name in files:
        destination=output/name
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(KIT/'site'/name,destination)
    public = output/'public'
    artifacts = {}
    for target in targets:
        import re
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',target['id']): raise ValueError('Invalid target id')
        if target.get('source_commit',source) != source or str(target['build_number']) != build:
            raise ValueError('Mixed build numbers')
        artifact = pathlib.Path(target['artifact'])
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        if digest != target['sha256'] or artifact.stat().st_size != target['size_bytes']:
            raise ValueError('Artifact differs from verified packaging receipt')
        name = f'app-{digest[:16]}.ipa' if target['platform']=='ios' else f'app-mac-{digest[:16]}.zip'
        shutil.copyfile(artifact, public/name)
        artifacts[target['id']] = name
    filename = artifacts[primary['id']]
    metadata = {'bundle_identifier':primary['bundle_identifier'],'version':primary['version'],'build_number':build,
        'minimum_os_version':primary['minimum_os_version'],'source_commit':source,
        'published_at':datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
        'sha256':primary['sha256'],'size_bytes':primary['size_bytes'],'ipa':filename,
        'manifest':f'manifest-{primary["sha256"][:16]}.plist','notes':notes,'ios':bool(ios)}
    if mac:
        target=mac[0]
        metadata['macos']={'bundle_identifier':target['bundle_identifier'],'version':target['version'],'build_number':build,
            'source_commit':source,'sha256':target['sha256'],'size_bytes':target['size_bytes'],
            'zip':artifacts[target['id']],'minimum_os_version':target['minimum_os_version'],
            'architectures':target.get('architectures',['arm64'])}
    if ios:
        manifest={'items':[{'assets':[{'kind':'software-package','url':origin+'/api/download?build='+build}],
            'metadata':{'bundle-identifier':primary['bundle_identifier'],'bundle-version':build,
                        'kind':'software','title':primary.get('display_name') or primary['bundle_identifier']}}]}
        (public/metadata['manifest']).write_bytes(plistlib.dumps(manifest))
    for path in [output/'lib/current-release.json',public/'release.json']:
        path.write_text(json.dumps(metadata,indent=2)+'\n')
    (output/'lib/published-builds.json').write_text(json.dumps([build]))
    (output/'lib/installer.html').write_text(render_page(result, metadata, origin))
    return metadata


def render_page(result, metadata, origin, history=()):
    primary = next((t for t in result['targets'] if t['platform']=='ios'), result['targets'][0])
    name = html.escape(primary.get('display_name') or primary['bundle_identifier'])
    build = metadata['build_number']
    links = []
    def size(value):
        return f'{value/1000000:.1f} MB' if value>=1000000 else f'{value:,} bytes'
    for target in result['targets']:
        if target['platform']=='ios':
            url='itms-services://?action=download-manifest&url='+urllib.parse.quote(origin+'/'+metadata['manifest'],safe='')
            label='Install on iPhone or iPad'
            css='install'
        else:
            url='/api/download?build='+build+'&platform=mac'
            label='Download for Mac'
            css='download'
        links.append('<div><a class="'+css+'" href="'+html.escape(url,quote=True)+'">'+label+'</a><p class="muted">Version '+html.escape(target['version'])+' · Build '+build+' · '+size(target['size_bytes'])+'</p></div>')
    records=[metadata]+[r for r in history if r['build_number']!=build]
    bootstrap=json.dumps({'releases':records}).replace('<','\\u003c')
    notes='<ul>'+''.join('<li>'+html.escape(note)+'</li>' for note in metadata['notes'])+'</ul>'
    older=''.join('<article><h3>Version '+html.escape(r['version'])+' · Build '+html.escape(r['build_number'])+'</h3><time datetime="'+html.escape(r['published_at'],quote=True)+'">'+html.escape(r['published_at'])+'</time><ul>'+''.join('<li>'+html.escape(n)+'</li>' for n in r['notes'])+'</ul></article>' for r in records[1:])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name} beta downloads</title>
<style>body{{margin:0;background:#f5f5f5;color:#202020;font:16px/1.5 system-ui,sans-serif}}main{{max-width:760px;margin:6vh auto;padding:24px}}section{{padding:24px;background:white;border-radius:12px;margin:24px 0}}h1{{font-size:clamp(28px,5vw,40px);line-height:1.15}}h2{{font-size:22px}}.actions{{display:flex;flex-wrap:wrap;gap:20px}}a.install,a.download{{display:inline-block;padding:12px 18px;background:#202020;color:white;border-radius:6px;text-decoration:none}}a:focus-visible{{outline:3px solid #2966cc;outline-offset:3px}}.muted,small{{color:#595959}}article{{border-top:1px solid #ddd;padding:12px 0}}dd{{margin:0}}@media(prefers-color-scheme:dark){{body{{background:#171717;color:#eee}}section{{background:#252525}}.muted,small{{color:#bbb}}a.install,a.download{{background:#eee;color:#171717}}}}</style>
<script type="module" src="/installer.js"></script></head><body data-current-build="{build}"><main><h1>{name}</h1><p>Beta downloads</p><section><h2>Version {html.escape(metadata['version'])} · Build {build}</h2><p>Published <time datetime="{html.escape(metadata['published_at'],quote=True)}">{html.escape(metadata['published_at'])}</time></p><div class="actions">{''.join(links)}</div><h2>Release notes</h2><div data-current-notes>{notes}</div><dl><dt>Recorded download requests</dt><dd data-current-download-count data-count-state="pending">Unavailable</dd></dl><small data-current-tracking>Checking download count…</small></section><section><h2>Release history</h2><div id="release-history">{older or '<p>No earlier releases.</p>'}</div></section><script type="application/json" id="release-data">{bootstrap}</script></main></body></html>'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result',type=pathlib.Path,required=True)
    parser.add_argument('--origin',required=True)
    parser.add_argument('--output',type=pathlib.Path,required=True)
    parser.add_argument('--project')
    parser.add_argument('--scope')
    parser.add_argument('--notes',type=pathlib.Path)
    parser.add_argument('--deploy',action='store_true')
    args=parser.parse_args()
    parsed=urllib.parse.urlsplit(args.origin)
    if parsed.scheme!='https' or not parsed.netloc or parsed.path not in ('','/') or parsed.query or parsed.fragment:
        parser.error('Origin must be an HTTPS origin')
    origin=args.origin.rstrip('/')
    result=json.loads(args.result.read_text())
    notes=args.notes.read_text().splitlines() if args.notes else []
    before=None
    if args.deploy:
        if not args.project or not args.scope:
            parser.error('--deploy requires --project and --scope')
        try: before=request(origin,'/release.json')
        except urllib.error.HTTPError as error:
            if error.code!=404: raise
        if before and int(before['build_number'])>int(result['build_number']):
            raise ValueError('Published build is equal or newer; preserve existing release instead')
    metadata=prepare(result,origin,args.output,notes)
    environment=dict(os.environ, APP_BUNDLE_IDS=','.join(t['bundle_identifier'] for t in result['targets']))
    subprocess.run(['node','--input-type=module','-e',
        "import {releaseMetadata} from './lib/release-history.js'; import {readFileSync} from 'node:fs'; releaseMetadata(JSON.parse(readFileSync(process.argv[1])));", str((args.output/'lib/current-release.json').resolve())],
        cwd=KIT/'site', env=environment,check=True)
    if before and before['build_number']==metadata['build_number']:
        for field in ('source_commit','sha256','size_bytes','macos'):
            if before.get(field)!=metadata.get(field): raise ValueError('Existing build artifact identity differs')
        metadata['published_at']=before['published_at']
        metadata['notes']=before['notes']
        for path in [args.output/'lib/current-release.json',args.output/'public/release.json']:
            path.write_text(json.dumps(metadata,indent=2)+'\n')
    if args.deploy:
        catalog=request(origin,'/api/releases')
        builds={str(item['build_number']) for item in catalog['releases']} | {metadata['build_number']}
        (args.output/'lib/published-builds.json').write_text(json.dumps(sorted(builds)))
        (args.output/'lib/installer.html').write_text(render_page(result, metadata, origin, catalog['releases']))
    if args.deploy:
        # Only publisher credentials are read from the environment, never packaged.
        token=os.environ['OTA_BUILD_TOKEN']
        subprocess.run(['npx','--yes','vercel@65.14.0','deploy',str(args.output),'--project',args.project,'--scope',args.scope,'--prod','--yes'],check=True)
        live=request(origin,'/release.json')
        for target in result['targets']:
            name = metadata['ipa'] if target['platform']=='ios' else metadata['macos']['zip']
            with urllib.request.urlopen(origin+'/'+name,timeout=120) as remote:
                digest=hashlib.sha256()
                for chunk in iter(lambda:remote.read(1024*1024),b''): digest.update(chunk)
                if digest.hexdigest()!=target['sha256']: raise ValueError('Public immutable checksum mismatch')
        if live!=metadata: raise ValueError('Live metadata does not match prepared deployment')
        request(origin,'/api/releases',{'releases':[metadata]},token)
        for target in result['targets']:
            paths=[]
            if target.get('symbols'):
                paths.append((f'symbols/build-{metadata["build_number"]}-{metadata["source_commit"][:12]}-{target["id"]}.dSYMs.zip',target['symbols']))
            if target.get('symbol_maps'):
                paths.extend(('symbolmaps/'+p.name,str(p)) for p in pathlib.Path(target['symbol_maps']).glob('*.json.gz'))
            for name,path in paths:
                if name.startswith('symbols/'):
                    status=request(origin,'/api/symbol-status?pathname='+urllib.parse.quote(name,safe=''),token=token)
                    if status['exists']:
                        if status['size_bytes']!=pathlib.Path(path).stat().st_size: raise ValueError('Stored immutable symbols differ in size')
                        continue
                subprocess.run(['node',str(KIT/'site/upload-symbols.js'),origin,name,path],check=True)
    print(json.dumps({'status':'published' if args.deploy else 'prepared','metadata':metadata,'output':str(args.output)}))


if __name__=='__main__': main()
