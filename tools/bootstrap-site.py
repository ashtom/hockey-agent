#!/usr/bin/env python3
"""Deploy an empty site and initialize its immutable starting counter."""
import argparse
import json
import os
import pathlib
import subprocess
import urllib.request
import urllib.error
import urllib.parse
from publish import SameOriginRedirect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--project', required=True)
    parser.add_argument('--scope', required=True)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--deploy', action='store_true', help='Deploy empty site before initialization')
    args = parser.parse_args()
    origin=urllib.parse.urlsplit(args.origin)
    if origin.scheme!='https' or not origin.netloc or origin.username or origin.password or origin.path not in ('','/') or origin.query or origin.fragment or not 0 <= args.seed < 9999:
        parser.error('HTTPS origin and seed 0..9998 required')
    token = os.environ['OTA_BUILD_TOKEN']
    if args.deploy:
        # Never replace an existing installer with the empty first-deploy template.
        try:
            with urllib.request.build_opener(SameOriginRedirect()).open(args.origin.rstrip('/')+'/api/build-number', timeout=30) as reply:
                existing=json.load(reply)
            if 'build_number' in existing:
                raise RuntimeError('Site already initialized; omit --deploy and preserve its installer')
        except urllib.error.HTTPError as error:
            if error.code not in (404,503): raise
        try:
            with urllib.request.build_opener(SameOriginRedirect()).open(args.origin.rstrip('/')+'/release.json', timeout=30):
                raise RuntimeError('A release already exists; refusing empty deployment')
        except urllib.error.HTTPError as error:
            if error.code!=404: raise
        subprocess.run(['npx','--yes','vercel@65.14.0','deploy',str(pathlib.Path(__file__).resolve().parents[1]/'site'),
                        '--project',args.project,'--scope',args.scope,'--prod','--yes'], check=True)
    request = urllib.request.Request(args.origin.rstrip('/')+'/api/bootstrap',
        data=json.dumps({'build_number':args.seed}).encode(),
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.build_opener(SameOriginRedirect()).open(request, timeout=30) as reply:
        print(reply.read().decode())


if __name__ == '__main__':
    main()
