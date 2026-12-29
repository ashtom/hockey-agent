"""Independent platform discovery regressions with synthetic Xcode evidence."""
import contextlib
import io
import json
import plistlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import discover


def settings(platform, *, target='App', bundle='com.example.app', helper=False):
    value={'TARGET_NAME':target,'PRODUCT_NAME':target,'EXECUTABLE_NAME':target,
           'PRODUCT_BUNDLE_IDENTIFIER':bundle,'PRODUCT_TYPE':'com.apple.product-type.application',
           'SKIP_INSTALL':'YES' if helper else 'NO','INSTALL_PATH':'/Applications','DEPLOYMENT_LOCATION':'YES',
           'SUPPORTED_PLATFORMS':'iphoneos iphonesimulator' if platform in ('ios','catalyst') else 'macosx',
           'SDKROOT':'iphoneos' if platform=='ios' else 'macosx',
           'SUPPORTS_MACCATALYST':'YES' if platform=='catalyst' else 'NO',
           'SUPPORTS_MAC_DESIGNED_FOR_IPHONE_IPAD':'NO',
           'API_SECRET':'must-not-escape'}
    if platform=='catalyst': value['EFFECTIVE_PLATFORM_NAME']='-maccatalyst'
    return {'target':target,'buildSettings':value}


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name)
        self.project=self.root/'App.xcodeproj';self.project.mkdir()
        folder=self.project/'xcshareddata/xcschemes';folder.mkdir(parents=True)
        (folder/'App.xcscheme').write_text('''<?xml version="1.0"?><Scheme version="1.7"><BuildAction><BuildActionEntries><BuildActionEntry buildForArchiving="YES"><BuildableReference BlueprintIdentifier="APP" BlueprintName="App" ReferencedContainer="container:App.xcodeproj"/></BuildActionEntry></BuildActionEntries></BuildAction><ArchiveAction buildConfiguration="Release"/></Scheme>''')

    def run_detection(self, available, outputs, **kwargs):
        def archive(path, scheme, platform, configuration):
            value=outputs.get(platform,outputs.get('ios',[]) if platform=='designed_for_ipad' else [])
            if isinstance(value,Exception): raise value
            return value
        listing={'project':{'name':'App','schemes':['App'],'targets':['App'],'configurations':['Debug','Release']}}
        with patch.object(discover,'read_destinations',return_value=set(available)),patch.object(discover,'inspect_archive',side_effect=archive),patch.object(discover,'read_xcode',return_value=listing):
            return discover.discover_platforms(self.project,**kwargs)

    def platform(self, report, name):
        schemes=report['containers'][0]['schemes'];self.assertEqual(len(schemes),1)
        return next(value for value in schemes[0]['platforms'] if value['platform']==name)

    def test_native_mac_only_ios_only_and_both_have_distinct_archive_evidence(self):
        for available in ({'macos'},{'ios'},{'ios','macos'}):
            with self.subTest(available=available):
                report=self.run_detection(available,{name:[settings(name)] for name in available})
                self.assertEqual(report['schema_version'],1)
                self.assertEqual(report['classification'], 'both' if len(available)==2 else 'ios_only' if 'ios' in available else 'mac_only')
                for name in ('ios','macos'):
                    entry=self.platform(report,name)
                    self.assertEqual(entry['status'],'supported' if name in available else 'unsupported')
                    if name in available:
                        self.assertEqual(entry['candidates'][0]['bundle_identifier'],'com.example.app')
                        self.assertEqual(entry['evidence']['action'],'archive')
                self.assertNotIn('must-not-escape',json.dumps(report))

    def test_catalyst_does_not_invent_a_native_mac_target(self):
        catalyst = settings('catalyst')
        catalyst['buildSettings']['SUPPORTED_PLATFORMS'] = 'macosx macosx'
        report = self.run_detection({'ios', 'catalyst'}, {'ios': [settings('ios')], 'catalyst': [catalyst]})
        self.assertEqual(report['classification'], 'both')
        self.assertEqual(set(report['detected_platforms']), {'ios', 'catalyst'})
        self.assertEqual(self.platform(report,'catalyst')['status'],'supported')
        self.assertEqual(self.platform(report,'macos')['status'],'unsupported')

    def test_designed_for_ipad_is_reported_without_claiming_native_mac_or_catalyst(self):
        value=settings('ios');value['buildSettings']['SUPPORTS_MAC_DESIGNED_FOR_IPHONE_IPAD']='YES'
        report=self.run_detection({'ios','designed_for_ipad'},{'ios':[value]})
        self.assertEqual(self.platform(report,'ios')['status'],'supported')
        self.assertEqual(self.platform(report,'designed_for_ipad')['status'],'supported')
        self.assertTrue(report['designed_for_ipad'])
        self.assertEqual(report['detected_platforms'], ['ios'])
        self.assertEqual(report['classification'], 'ios_only')
        self.assertEqual(self.platform(report,'macos')['status'],'unsupported')
        self.assertEqual(self.platform(report,'catalyst')['status'],'unsupported')

    def test_archive_helpers_do_not_create_shipping_candidates(self):
        report=self.run_detection({'ios'},{'ios':[settings('ios'),settings('ios',target='Helper',bundle='com.example.helper',helper=True)]})
        self.assertEqual([x['target'] for x in self.platform(report,'ios')['candidates']],['App'])
        extension=settings('ios',target='Widget');extension['buildSettings']['PRODUCT_TYPE']='com.apple.product-type.app-extension'
        report=self.run_detection({'ios'},{'ios':[extension]})
        self.assertNotEqual(self.platform(report,'ios')['status'],'supported')

    def test_ambiguous_shipping_apps_require_a_developer_selection(self):
        path=self.project/'xcshareddata/xcschemes/App.xcscheme'
        path.write_text(path.read_text().replace('</BuildActionEntries>', '<BuildActionEntry buildForArchiving="YES"><BuildableReference BlueprintName="Other"/></BuildActionEntry></BuildActionEntries>'))
        report=self.run_detection({'ios'},{'ios':[settings('ios'),settings('ios',target='Other',bundle='com.example.other')]})
        self.assertTrue(report['selection_required'])
        self.assertEqual(len(self.platform(report,'ios')['candidates']),2)

    def test_failed_or_incomplete_archive_evidence_is_unknown(self):
        invalid=settings('ios');invalid['buildSettings'].pop('SKIP_INSTALL')
        for output in [subprocess.CalledProcessError(70,['xcodebuild']),[invalid]]:
            with self.subTest(output=output):
                report=self.run_detection({'ios'},{'ios':output})
                self.assertEqual(self.platform(report,'ios')['status'],'unknown')

    def test_scheme_archive_configuration_and_nonarchive_products(self):
        path=self.project/'xcshareddata/xcschemes/App.xcscheme'
        path.write_text(path.read_text().replace('buildConfiguration="Release"','buildConfiguration="Distribution"'))
        with patch.object(discover,'read_destinations',return_value={'ios'}),patch.object(discover,'inspect_archive',return_value=[settings('ios')]) as archive,patch.object(discover,'read_xcode',return_value={'project':{'schemes':['App']}}):
            discover.discover_platforms(self.project)
        self.assertEqual(archive.call_args.args[3],'Distribution')
        path.write_text(path.read_text().replace('buildForArchiving="YES"','buildForArchiving="NO"'))
        report=self.run_detection({'ios'},{'ios':[settings('ios')]})
        self.assertNotEqual(self.platform(report,'ios')['status'],'supported')

    def test_missing_archive_action_is_unknown(self):
        path=self.project/'xcshareddata/xcschemes/App.xcscheme'
        path.write_text('<Scheme/>')
        report=self.run_detection({'ios'},{'ios':[settings('ios')]})
        self.assertTrue(report['selection_required'])
        self.assertEqual(report['containers'][0]['schemes'][0]['status'],'unknown')

    def test_destination_parser_ignores_ineligible_ios_and_separates_mac_variants(self):
        text="""Available destinations for the App scheme:
        { platform:macOS, arch:arm64, id:1, name:My Mac }
        { platform:macOS, arch:arm64, variant:Mac Catalyst, id:2, name:My Mac }
        { platform:macOS, arch:arm64, variant:Designed for [iPad,iPhone], id:3, name:My Mac }
        Ineligible destinations for the App scheme:
        { platform:iOS, id:dvtdevice-DVTiPhonePlaceholder, name:Any iOS Device }
        """
        with patch.object(discover.subprocess,'run',return_value=subprocess.CompletedProcess([],0,stdout=text)):
            self.assertEqual(discover.read_destinations(self.project,'App'),{'macos','catalyst','designed_for_ipad'})

    def test_explicit_archive_configuration_override(self):
        path=self.project/'xcshareddata/xcschemes/App.xcscheme'
        path.write_text(path.read_text().replace('buildConfiguration="Release"','buildConfiguration="Distribution"'))
        with patch.object(discover,'read_destinations',return_value={'ios'}),patch.object(discover,'inspect_archive',return_value=[settings('ios')]) as archive,patch.object(discover,'read_xcode',return_value={'project':{'schemes':['App']}}):
            discover.discover_platforms(self.project,configuration='QARelease')
        self.assertEqual(archive.call_args.args[3],'QARelease')

    def test_listing_and_destination_failures_are_unknown_without_private_diagnostics(self):
        with patch.object(discover,'read_xcode',side_effect=ValueError('token=private')):
            report=discover.discover_platforms(self.project)
        self.assertEqual(report['containers'][0]['status'],'unknown')
        self.assertNotIn('token=private',json.dumps(report))
        with patch.object(discover,'read_xcode',return_value={'project':{'schemes':['App']}}),patch.object(discover,'read_destinations',side_effect=OSError('secret path')):
            report=discover.discover_platforms(self.project)
        self.assertEqual(report['containers'][0]['schemes'][0]['status'],'unknown')
        self.assertNotIn('secret',json.dumps(report))

    def test_archive_inspection_only_requests_settings(self):
        with patch.object(discover,'read_xcode',return_value=[]) as read:
            discover.inspect_archive(self.project,'App','ios','Release')
        command=read.call_args.args[0]
        self.assertIn('archive',command)
        self.assertIn('-showBuildSettings',command)
        self.assertNotIn('-archivePath',command)
        self.assertNotIn('-allowProvisioningUpdates',command)

    def test_sdk_and_variant_mismatches_are_unknown(self):
        for platform, item in [('macos',settings('ios')),('catalyst',settings('macos')),('ios',settings('macos'))]:
            with self.subTest(platform=platform):
                report=self.run_detection({platform},{platform:[item]})
                self.assertEqual(self.platform(report,platform)['status'],'unknown')
        missing=settings('ios');missing['buildSettings'].pop('SDKROOT')
        report=self.run_detection({'ios'},{'ios':[missing]})
        self.assertEqual(self.platform(report,'ios')['status'],'unknown')

    def test_malformed_shared_scheme_is_unknown(self):
        path=self.project/'xcshareddata/xcschemes/App.xcscheme';path.write_text('<Scheme><broken>')
        report=self.run_detection({'ios'},{'ios':[settings('ios')]})
        self.assertTrue(report['selection_required'])
        self.assertEqual(report['classification'],'unknown')

    def test_app_clip_is_not_a_standalone_shipping_app(self):
        clip=settings('ios');clip['buildSettings']['PRODUCT_TYPE']='com.apple.product-type.application.on-demand-install-capable'
        report=self.run_detection({'ios'},{'ios':[clip]})
        self.assertNotEqual(self.platform(report,'ios')['status'],'supported')

    def test_cross_scheme_app_identity_ambiguity_is_explicit(self):
        path=self.project/'xcshareddata/xcschemes/Other.xcscheme'
        path.write_text((self.project/'xcshareddata/xcschemes/App.xcscheme').read_text().replace('BlueprintName="App"','BlueprintName="Other"'))
        def archive(path,scheme,platform,configuration):
            return [settings('ios',target=scheme,bundle='com.example.'+scheme.lower())]
        with patch.object(discover,'read_destinations',return_value={'ios'}),patch.object(discover,'inspect_archive',side_effect=archive),patch.object(discover,'read_xcode',return_value={'project':{'schemes':['App','Other']}}):
            report=discover.discover_platforms(self.project)
        self.assertIn('ios',report['ambiguous_platforms']);self.assertTrue(report['selection_required'])

    def test_workspace_uses_referenced_project_scheme_without_unrelated_duplicates(self):
        workspace=self.root/'App.xcworkspace';workspace.mkdir()
        (workspace/'contents.xcworkspacedata').write_text('<Workspace><FileRef location="group:App.xcodeproj"/></Workspace>')
        unrelated=self.root/'Other.xcodeproj/xcshareddata/xcschemes';unrelated.mkdir(parents=True)
        (unrelated/'App.xcscheme').write_text('<Scheme/>')
        with patch.object(discover,'read_destinations',return_value={'ios'}),patch.object(discover,'inspect_archive',return_value=[settings('ios')]),patch.object(discover,'read_xcode',return_value={'workspace':{'schemes':['App']}}):
            report=discover.discover_platforms(workspace)
        self.assertEqual(self.platform(report,'ios')['status'],'supported')
        self.assertEqual(report['classification'],'ios_only')

    def test_missing_eligible_sdk_keeps_declared_platform_unknown(self):
        item=settings('ios');item['buildSettings']['SUPPORTED_PLATFORMS']='iphoneos iphonesimulator macosx'
        report=self.run_detection({'ios'},{'ios':[item]})
        self.assertEqual(self.platform(report,'macos')['status'],'unknown')
        self.assertEqual(report['classification'],'unknown');self.assertTrue(report['selection_required'])

    def test_helper_platform_flags_do_not_pollute_shipping_classification(self):
        helper=settings('macos',target='Helper',bundle='com.example.helper',helper=True)
        report=self.run_detection({'ios'},{'ios':[settings('ios'),helper]})
        self.assertEqual(report['classification'],'ios_only')
        self.assertEqual(self.platform(report,'macos')['status'],'unsupported')

    def test_cli_detect_platforms_outputs_structured_report(self):
        expected={'schema_version':1,'containers':[],'selection_required':True}
        with patch.object(discover,'discover_platforms',return_value=expected) as detect,patch('sys.argv',['discover.py',str(self.project),'--detect-platforms']),contextlib.redirect_stdout(io.StringIO()) as output:
            discover.main()
        self.assertEqual(json.loads(output.getvalue()),expected)
        detect.assert_called_once()

    def sandbox_candidate(self, platform='macos', **values):
        item = settings(platform)
        item['buildSettings'].update(values)
        report = self.run_detection({platform}, {platform: [item]})
        return self.platform(report, platform)['candidates'][0]

    def test_sandbox_effective_flags_and_missing_evidence(self):
        for values, expected in [({}, 'unknown'),
                                 ({'ENABLE_APP_SANDBOX': 'YES'}, 'enabled'),
                                 ({'ENABLE_APP_SANDBOX': 'NO', 'CODE_SIGN_ENTITLEMENTS': ''}, 'disabled'),
                                 ({'ENABLE_APP_SANDBOX': 'NO'}, 'disabled'),
                                 ({'ENABLE_APP_SANDBOX': 'NO', 'OTHER_CODE_SIGN_FLAGS': '--entitlements custom.xcent'}, 'unknown')]:
            with self.subTest(values=values):
                self.assertEqual(self.sandbox_candidate(**values)['app_sandbox'], expected)

    def test_sandbox_entitlement_booleans_strings_and_conflicting_flags(self):
        entitlement = self.root / 'App.entitlements'
        for value in (True, 'YES', 'true', False, 'NO', 'false'):
            entitlement.write_bytes(plistlib.dumps({'com.apple.security.app-sandbox': value}))
            for flag in ('YES', 'NO'):
                with self.subTest(value=value, flag=flag):
                    actual = self.sandbox_candidate(ENABLE_APP_SANDBOX=flag,
                        CODE_SIGN_ENTITLEMENTS=str(entitlement))['app_sandbox']
                    self.assertEqual(actual, 'enabled' if flag == 'YES' or value in (True, 'YES', 'true') else 'disabled')

    def test_sandbox_invalid_or_unreadable_entitlements_remain_unknown(self):
        entitlement = self.root / 'App.entitlements'
        for payload in (b'not a plist', plistlib.dumps(['not a dictionary']),
                        plistlib.dumps({'com.apple.security.app-sandbox': 1}),
                        plistlib.dumps({'com.apple.security.app-sandbox': '$(UNDEFINED)'})):
            entitlement.write_bytes(payload)
            with self.subTest(payload=payload):
                self.assertEqual(self.sandbox_candidate(ENABLE_APP_SANDBOX='NO',
                    CODE_SIGN_ENTITLEMENTS=str(entitlement))['app_sandbox'], 'unknown')
        for path in (str(self.root / 'missing.entitlements'), '$(MISSING)/App.entitlements'):
            self.assertEqual(self.sandbox_candidate(ENABLE_APP_SANDBOX='NO',
                CODE_SIGN_ENTITLEMENTS=path)['app_sandbox'], 'unknown')

    def test_sandbox_uses_effective_project_root_not_workspace_root(self):
        project_root = self.root / 'Sources'; project_root.mkdir()
        (project_root / 'App.entitlements').write_bytes(plistlib.dumps({'com.apple.security.app-sandbox': True}))
        workspace = self.root / 'App.xcworkspace'; workspace.mkdir()
        (workspace / 'contents.xcworkspacedata').write_text('<Workspace><FileRef location="group:App.xcodeproj"/></Workspace>')
        item = settings('macos')
        item['buildSettings'].update(SRCROOT=str(project_root), CODE_SIGN_ENTITLEMENTS='$(SRCROOT)/App.entitlements', ENABLE_APP_SANDBOX='NO')
        with patch.object(discover, 'read_destinations', return_value={'macos'}), patch.object(discover, 'inspect_archive', return_value=[item]), patch.object(discover, 'read_xcode', return_value={'workspace': {'schemes': ['App']}}):
            report = discover.discover_platforms(workspace)
        self.assertEqual(self.platform(report, 'macos')['candidates'][0]['app_sandbox'], 'enabled')

    def test_sandbox_does_not_leak_between_shipping_products_or_dependencies(self):
        ios = settings('ios')
        mac = settings('macos'); mac['buildSettings'].update(ENABLE_APP_SANDBOX='NO', CODE_SIGN_ENTITLEMENTS='')
        helper = settings('macos', target='Helper', helper=True)
        helper['buildSettings']['ENABLE_APP_SANDBOX'] = 'YES'
        extension = settings('macos', target='Widget'); extension['buildSettings'].update(PRODUCT_TYPE='com.apple.product-type.app-extension', ENABLE_APP_SANDBOX='YES')
        report = self.run_detection({'ios', 'macos'}, {'ios': [ios], 'macos': [mac, helper, extension]})
        self.assertNotIn('app_sandbox', self.platform(report, 'ios')['candidates'][0])
        self.assertEqual([x['app_sandbox'] for x in self.platform(report, 'macos')['candidates']], ['disabled'])
        self.assertEqual(self.sandbox_candidate('catalyst')['app_sandbox'], 'unknown')
        self.assertEqual(self.sandbox_candidate('catalyst', ENABLE_APP_SANDBOX='YES')['app_sandbox'], 'enabled')

    def test_xcode_settings_error_with_zero_exit_is_inconclusive(self):
        completed = subprocess.CompletedProcess([], 0, stdout=json.dumps([
            {'target': 'Writer', 'buildSettings': {}, 'error': 'Could not read the build settings cache'}
        ]))
        with patch.object(discover.subprocess, 'run', return_value=completed):
            with self.assertRaisesRegex(ValueError, 'could not read target build settings'):
                discover.read_xcode(['-showBuildSettings'])

    def test_explicit_inspection_cli_reports_shipping_app_sandbox(self):
        app = settings('macos'); app['buildSettings']['ENABLE_APP_SANDBOX'] = 'YES'
        helper = settings('macos', target='Helper', helper=True)
        with patch.object(discover, 'read_xcode', return_value=[app, helper]), patch('sys.argv', ['discover.py', str(self.project), '--scheme', 'App', '--platform', 'macos']), contextlib.redirect_stdout(io.StringIO()) as output:
            discover.main()
        targets = json.loads(output.getvalue())['targets']
        self.assertEqual(targets[0]['app_sandbox'], 'enabled')
        self.assertNotIn('app_sandbox', targets[1])

    def test_container_scan_ignores_nested_build_caches_and_symlinks(self):
        (self.root/'build').mkdir();(self.root/'build/Hidden.xcodeproj').mkdir()
        (self.root/'Link.xcodeproj').symlink_to(self.project,target_is_directory=True)
        self.assertEqual(discover.containers(self.root),['App.xcodeproj'])


if __name__=='__main__':unittest.main()
