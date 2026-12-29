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
import re
import string
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

KIT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(KIT/'tools'))
from sparkle_release import validate_sparkle, verify_signature
from installer_icons import prepare_icons
from release_history import merge_older, notes_from_git, read_history
from verify_installer import verify_links, verify_live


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


def release_notes_markdown(notes):
    """Keep plain-text metadata literal inside native Markdown list paragraphs."""
    items = []
    for note in notes:
        lines = []
        for line in note.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            escaped = re.sub(r"([" + re.escape(string.punctuation) + r"])", r"\\\1", line)
            # Leading whitespace must not turn a metadata paragraph into a code block.
            escaped = re.sub(r"^[ \t]+", lambda match: "".join(
                "&#32;" if character == " " else "&#9;" for character in match[0]), escaped)
            lines.append(escaped)
        items.append("- " + "\n  ".join(lines))
    return "### What’s new\n\n" + "\n\n".join(items)


def appcast(metadata, origin):
    mac = metadata.get('macos', {})
    if 'sparkle' not in mac:
        return None
    import xml.etree.ElementTree as ET
    signature = validate_sparkle(mac['sparkle'])
    if not re.fullmatch(r'\d{1,4}(?:\.\d{1,4}){0,2}', mac['minimum_os_version']):
        raise ValueError('Invalid minimum macOS version')
    if mac.get('feed_url') != origin+'/appcast.xml':
        raise ValueError('Signed Sparkle feed URL differs from publication origin')
    ns='http://www.andymatuschak.org/xml-namespaces/sparkle'
    ET.register_namespace('sparkle',ns)
    rss=ET.Element('rss',{'version':'2.0'})
    channel=ET.SubElement(rss,'channel')
    ET.SubElement(channel,'title').text='App updates'
    item=ET.SubElement(channel,'item')
    ET.SubElement(item,'title').text='Version '+mac['version']
    minimum=mac['minimum_os_version'].split('.')
    ET.SubElement(item,'{'+ns+'}minimumSystemVersion').text='.'.join(minimum+['0']*(3-len(minimum)))
    architectures = mac.get('architectures')
    if not isinstance(architectures,list) or not architectures or len(set(architectures)) != len(architectures) or set(architectures) - {'arm64','x86_64'}:
        raise ValueError('Appcast requires verified Mac architectures')
    if architectures == ['x86_64']:
        raise ValueError('Intel-only Sparkle feeds cannot safely exclude Apple silicon. Publish a universal or arm64 update, or use a separately verified architecture-specific feed.')
    if architectures == ['arm64']:
        ET.SubElement(item,'{'+ns+'}hardwareRequirements').text = 'arm64'
    if metadata['notes']:
        ET.SubElement(item,'description',{'{'+ns+'}format':'markdown'}).text=release_notes_markdown(metadata['notes'])
    ET.SubElement(item,'enclosure',{
        'url':origin+'/'+mac['zip'],'length':str(mac['size_bytes']),'type':'application/octet-stream',
        '{'+ns+'}version':mac['build_number'],'{'+ns+'}shortVersionString':mac['version'],
        '{'+ns+'}edSignature':signature['ed_signature']})
    return ET.tostring(rss,encoding='utf-8',xml_declaration=True)


def write_appcast(metadata, origin, output):
    feed=appcast(metadata,origin)
    if feed is not None:
        (output/'public/appcast.xml').write_bytes(feed)


def write_metadata(output, metadata):
    data=(json.dumps(metadata,separators=(',', ':'),ensure_ascii=False)+'\n').encode()
    if len(data)>16_384:
        raise ValueError('Release metadata exceeds the iOS update client 16 KiB limit. Shorten release notes before publishing.')
    for path in [output/'lib/current-release.json',output/'public/release.json']:
        path.write_bytes(data)


def validate_symbol_inputs(result):
    for target in result['targets']:
        if target.get('symbols'):
            path=pathlib.Path(target['symbols'])
            digest=target.get('symbols_sha256')
            if not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest) or not 0 < path.stat().st_size <= 1024**3:
                raise ValueError('Private symbols require a bounded artifact and its packaging receipt SHA-256')
            with path.open('rb') as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=digest:
                    raise ValueError('Private symbols differ from packaging provenance')
        if target.get('symbol_maps'):
            directory=pathlib.Path(target['symbol_maps'])
            entries=target.get('symbol_maps_manifest')
            if not isinstance(entries,list): raise ValueError('Symbol maps require a packaging provenance manifest')
            names=[]
            for entry in entries:
                name=entry.get('file','')
                if not re.fullmatch(r'[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}\.json\.gz',name):
                    raise ValueError('Symbol map filename must identify its binary UUID')
                path=directory/name
                if not isinstance(entry.get('size_bytes'),int) or not 0 < entry['size_bytes'] <= 128*1024**2 or path.stat().st_size!=entry['size_bytes']:
                    raise ValueError('Symbol map exceeds its receipt size bounds')
                with path.open('rb') as stream:
                    if hashlib.file_digest(stream,'sha256').hexdigest()!=entry.get('sha256'):
                        raise ValueError('Symbol map differs from packaging provenance')
                names.append(name)
            if len(set(names))!=len(names) or set(names)!={p.name for p in directory.glob('*.json.gz')}:
                raise ValueError('Symbol map set differs from packaging provenance')


def prepare(result, origin, output, notes):
    if result.get('schema_version') != 1 or result.get('status') != 'packaged':
        raise ValueError('Expected packager result.json schema 1')
    validate_symbol_inputs(result)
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
    files = ['package.json','vercel.json','public/installer.js','public/installer.css',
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
        if not isinstance(target['size_bytes'],int) or isinstance(target['size_bytes'],bool) or not 0 < target['size_bytes'] <= 1024**3:
            raise ValueError('Artifact must contain between 1 byte and 1 GiB')
        with artifact.open('rb') as stream:
            digest = hashlib.file_digest(stream,'sha256').hexdigest()
        if digest != target['sha256'] or artifact.stat().st_size != target['size_bytes']:
            raise ValueError('Artifact differs from verified packaging receipt')
        if 'sparkle' in target:
            verify_signature(artifact,target['sparkle'])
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
            'architectures':sorted(target['architectures'])}
        if 'sparkle' in target:
            metadata['macos']['sparkle']=target['sparkle']
            metadata['macos']['feed_url']=target.get('feed_url')
        elif target.get('feed_url'):
            raise ValueError('Updater-enabled receipt is missing its Sparkle signature')
    if ios:
        manifest={'items':[{'assets':[{'kind':'software-package','url':origin+'/api/download?build='+build}],
            'metadata':{'bundle-identifier':primary['bundle_identifier'],'bundle-version':build,
                        'kind':'software','title':primary.get('display_name') or primary['bundle_identifier']}}]}
        (public/metadata['manifest']).write_bytes(plistlib.dumps(manifest))
    write_metadata(output,metadata)
    (output/'lib/published-builds.json').write_text(json.dumps([build]))
    write_appcast(metadata,origin,output)
    (output/'lib/installer.html').write_text(render_page(result, metadata, origin))
    manifest = (public/metadata['manifest']).read_bytes() if ios else None
    verify_links((output/'lib/installer.html').read_text(), metadata, origin, manifest)
    return metadata


def render_page(result, metadata, origin, history=(), *, icon_links=''):
    targets = result['targets']
    ios = next((t for t in targets if t['platform'] == 'ios'), None)
    mac = next((t for t in targets if t['platform'] != 'ios'), None)
    primary = ios or mac
    name = html.escape(primary.get('display_name') or primary['bundle_identifier'])
    build = metadata['build_number']
    links = []
    def size(value):
        return f'{value/1000000:.1f} MB' if value>=1000000 else f'{value:,} bytes'
    if ios:
        manifest_url = urllib.parse.quote(origin + '/' + metadata['manifest'], safe='')
        links.append(f'<a class="button button-primary install" '
                     f'href="itms-services://?action=download-manifest&amp;url={manifest_url}">'
                     'Install on iPhone or iPad</a>')
    if mac:
        css = 'button download' if ios else 'button button-primary download'
        links.append(f'<a class="{css}" href="/api/download?build={build}&amp;platform=mac">Download for Mac</a>')
    ipa_link = f'<p><a class="download" href="/api/download?build={build}">Download the iOS IPA</a></p>' if ios else ''
    mac_instructions = ''
    if mac:
        architectures = ' or '.join({'arm64': 'Apple silicon', 'x86_64': 'Intel'}.get(arch, html.escape(arch)) for arch in mac.get('architectures', []))
        requirements = 'Requires macOS ' + html.escape(mac['minimum_os_version']) + ' or later' if mac.get('minimum_os_version') else ''
        if architectures:
            requirements += ' on ' + architectures
        mac_instructions = f'<p><strong>Mac.</strong> {requirements}. Open the ZIP, move the app to Applications, then open it from there.</p>'
    records = [metadata] + [r for r in history if r['build_number'] != build]
    bootstrap = json.dumps({'releases': records}).replace('<', '\\u003c')
    def notes_html(record, css):
        items = ''.join('<li>' + html.escape(note) + '</li>' for note in record['notes'])
        return f'<ul class="{css}">{items}</ul>' if items else '<p class="empty-notes">No release notes.</p>'
    notes = notes_html(metadata, 'current-notes')
    older_items = []
    for record in records[1:]:
        version = html.escape(record['version'])
        number = html.escape(record['build_number'])
        date = html.escape(record['published_at'], quote=True)
        count = record.get('download_count')
        count_label = str(count) if type(count) is int and count >= 0 else 'Unavailable'
        file_size = size(record['size_bytes']) if record.get('size_bytes') is not None else 'File size unavailable'
        older_items.append(f'<article class="history-item"><h3>Version {version} <span class="build-label">· Build {number}</span></h3><p class="history-meta"><time datetime="{date}">{date}</time><span>{file_size}</span><span>Downloads: {count_label}</span></p>{notes_html(record, "history-notes")}</article>')
    older = ''.join(older_items)
    sizes = []
    show_versions = ios and mac and ios['version'] != mac['version']
    for label, target in (('iOS', ios), ('Mac', mac)):
        if target:
            version = f" · Version {html.escape(target['version'])}" if show_versions else ''
            sizes.append(f"<dd>{label} · {size(target['size_bytes'])}{version}</dd>")
    ios_instructions = ''
    if ios and ios.get('minimum_os_version'):
        minimum = html.escape(ios['minimum_os_version'])
        ios_instructions = (f'<p><strong>iPhone and iPad.</strong> Requires iOS {minimum} or later '
                            'and a registered test device. Open this page in Safari, tap Install on '
                            'iPhone or iPad, then confirm.</p>')
    touch_icon = re.search(r'<link[^>]+rel="apple-touch-icon"[^>]+href="([^"]+)"', icon_links)
    wordmark_icon = '<img src="' + touch_icon.group(1) + '" alt="">' if touch_icon else ''
    published = html.escape(metadata['published_at'], quote=True)
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>{name} beta downloads</title>{icon_links}
<link rel="stylesheet" href="/installer.css"><script type="module" src="/installer.js"></script></head>
<body data-current-build="{build}"><div class="shell">
<header class="site-header"><div class="wordmark">{wordmark_icon}{name}</div><span>Downloads</span></header>
<main><div class="intro"><h1>Download {name}</h1><p>The latest build, release notes, and version history.</p></div>
<section class="release-card" aria-labelledby="current-release-title">
<div class="release-heading"><p class="eyebrow"><span class="status-dot" aria-hidden="true"></span>Latest release</p>
<h2 id="current-release-title">Version {html.escape(metadata['version'])} <span class="build-label">· Build {build}</span></h2></div>
<dl class="metadata"><div><dt>Published</dt><dd><time datetime="{published}">{published}</time></dd></div>
<div><dt>File size</dt>{''.join(sizes)}</div>
<div><dt>Downloads</dt><dd data-current-download-count data-count-state="pending">Unavailable</dd><small data-current-tracking>Checking download count…</small></div></dl>
<div class="actions">{''.join(links)}</div>
<div class="release-notes"><h3>What’s new</h3><div data-current-notes>{notes}</div></div></section>
<details class="installation"><summary>Installation help and requirements</summary>
{ios_instructions}
{ipa_link}{mac_instructions}</details>
<section class="history-section" aria-labelledby="history-title"><div class="section-heading"><h2 id="history-title">Version history</h2></div>
<p id="timezone-note">Times shown in UTC.</p><div id="release-history">{older or '<p class="history-empty">No earlier releases.</p>'}</div></section></main>
<footer><p>{name}</p><p>Download counts record requests, not completed installations.</p></footer>
<script type="application/json" id="release-data">{bootstrap}</script></div></body></html>'''


def verify_update_continuity(previous, result):
    if previous is None:
        return
    if int(result['build_number']) < int(previous['build_number']):
        raise ValueError('Refusing to publish an older build')
    ios = next((target for target in result['targets'] if target['platform'] == 'ios'), None)
    if previous.get('ios', True):
        if ios is None or previous.get('bundle_identifier') != ios['bundle_identifier']:
            raise ValueError('Preserve the published iOS bundle identity and platform artifact')
    old = previous.get('macos')
    if old:
        mac = next((target for target in result['targets'] if target['platform'] in ('macos', 'catalyst')), None)
        if mac is None or mac['bundle_identifier'] != old['bundle_identifier']:
            raise ValueError('Preserve the published Mac bundle identity and platform artifact')
        if old.get('sparkle'):
            if not mac.get('sparkle') or mac['sparkle']['public_ed_key'] != old['sparkle']['public_ed_key']:
                raise ValueError('Sparkle key continuity changed; a separately verified migration is required')


def live_release(origin):
    try:
        return request(origin, '/release.json')
    except urllib.error.HTTPError as error:
        if error.code == 404:
            error.close()
            return None
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result',type=pathlib.Path,required=True)
    parser.add_argument('--origin',required=True)
    parser.add_argument('--output',type=pathlib.Path,required=True)
    parser.add_argument('--project')
    parser.add_argument('--scope')
    parser.add_argument('--notes',type=pathlib.Path)
    parser.add_argument('--source-tree',type=pathlib.Path,help='Derive notes from this Git checkout if no notes file is supplied')
    parser.add_argument('--history',type=pathlib.Path,help='Import earlier public release metadata for this app family')
    parser.add_argument('--icon',type=pathlib.Path,help='Optional app-provided PNG icon')
    parser.add_argument('--maskable-icon',type=pathlib.Path,help='Optional app-provided maskable PNG artwork')
    parser.add_argument('--pinned-tab-icon',type=pathlib.Path,help='Optional monochrome SVG with 0 0 16 16 viewBox')
    parser.add_argument('--deploy',action='store_true')
    args=parser.parse_args()
    parsed=urllib.parse.urlsplit(args.origin)
    if parsed.scheme!='https' or parsed.username or parsed.password or not parsed.netloc or parsed.path not in ('','/') or parsed.query or parsed.fragment:
        parser.error('Origin must be an HTTPS origin')
    origin=args.origin.rstrip('/')
    result=json.loads(args.result.read_text())
    notes=args.notes.read_text().splitlines() if args.notes else []
    before=None
    if args.deploy:
        if not args.project or not args.scope:
            parser.error('--deploy requires --project and --scope')
        before=live_release(origin)
        if before and int(before['build_number'])>int(result['build_number']):
            raise ValueError('Published build is newer; preserve the current release')
    if args.source_tree and not args.notes:
        notes = notes_from_git(args.source_tree, result['source_commit'], before)
    verify_update_continuity(before,result)
    metadata=prepare(result,origin,args.output,notes)
    if args.maskable_icon or args.pinned_tab_icon:
        if not args.icon: parser.error('Additional browser artwork requires --icon')
    icon_links = ''
    if args.icon:
        icon_links = prepare_icons(args.icon,args.output,maskable=args.maskable_icon,pinned=args.pinned_tab_icon)
        (args.output/'lib/installer.html').write_text(render_page(result,metadata,origin,icon_links=icon_links))
    environment=dict(os.environ, APP_BUNDLE_IDS=','.join(t['bundle_identifier'] for t in result['targets']))
    subprocess.run(['node','--input-type=module','-e',
        "import {releaseMetadata} from './lib/release-history.js'; import {readFileSync} from 'node:fs'; releaseMetadata(JSON.parse(readFileSync(process.argv[1])));", str((args.output/'lib/current-release.json').resolve())],
        cwd=KIT/'site', env=environment,check=True)
    if before and before['build_number']==metadata['build_number']:
        for field in ('source_commit','sha256','size_bytes','macos'):
            if before.get(field)!=metadata.get(field): raise ValueError('Existing build artifact identity differs')
        metadata['published_at']=before['published_at']
        metadata['notes']=before['notes']
        write_metadata(args.output,metadata)
    imported = read_history(args.history, KIT/'site', environment) if args.history else []
    if args.deploy or imported:
        catalog = request(origin,'/api/releases')['releases'] if args.deploy else []
        history = merge_older(metadata, catalog, imported)
        builds = {record['build_number'] for record in history} | {metadata['build_number']}
        (args.output/'lib/published-builds.json').write_text(json.dumps(sorted(builds)))
        (args.output/'lib/installer.html').write_text(render_page(result, metadata, origin, history, icon_links=icon_links))
    if args.deploy:
        write_appcast(metadata,origin,args.output)
        # Only publisher credentials are read from the environment, never packaged.
        token=os.environ['OTA_BUILD_TOKEN']
        if live_release(origin) != before:
            raise ValueError('Published release advanced during preparation')
        subprocess.run(['npx','--yes','vercel','deploy',str(args.output),'--project',args.project,'--scope',args.scope,'--prod','--yes'],check=True)
        live=request(origin,'/release.json')
        verify_live(args.output,origin,metadata)
        feed_path=args.output/'public/appcast.xml'
        if feed_path.exists():
            with urllib.request.urlopen(origin+'/appcast.xml', timeout=30) as reply:
                if reply.headers.get_content_type() not in ('application/xml','text/xml') or reply.read()!=feed_path.read_bytes():
                    raise ValueError('Published appcast differs from signed package metadata')
        for target in result['targets']:
            name = metadata['ipa'] if target['platform']=='ios' else metadata['macos']['zip']
            with urllib.request.urlopen(origin+'/'+name,timeout=120) as remote:
                digest=hashlib.sha256()
                for chunk in iter(lambda:remote.read(1024*1024),b''): digest.update(chunk)
                if digest.hexdigest()!=target['sha256']: raise ValueError('Public immutable checksum mismatch')
        if live!=metadata: raise ValueError('Live metadata does not match prepared deployment')
        if imported:
            registered = {record['build_number'] for record in catalog}
            backfill = [r for r in history if r['build_number'] not in registered]
        else:
            backfill = []
        request(origin,'/api/releases',{'releases':[metadata, *backfill]},token)
        validate_symbol_inputs(result)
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
