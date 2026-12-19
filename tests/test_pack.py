import json
import errno
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import importlib.util
from importlib.machinery import SourceFileLoader

_loader = SourceFileLoader('pack', str(Path(__file__).resolve().parents[1] / 'pack'))
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
pack = importlib.util.module_from_spec(_spec)
_loader.exec_module(pack)


class PackTests(unittest.TestCase):
    def test_source_config_symlink_shares_runtime_file_and_stays_out_of_git(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            session = Path(directory) / 'sessions' / 'example'
            source = session / 'source'
            runtime = session / 'runtime'
            runtime.mkdir(parents=True)
            (runtime / 'config.json').write_text('{"mcp": true}\n')
            pack.run('git', 'init', '--ref-format=files', source)
            pack.ensure_source_config('example')
            pack.ensure_source_config('example')
            link = source / 'config.json'
            self.assertEqual(os.readlink(link), '../runtime/config.json')
            self.assertEqual(link.read_text(), '{"mcp": true}\n')
            link.write_text('{"mcp": false}\n')
            self.assertEqual((runtime / 'config.json').read_text(), '{"mcp": false}\n')
            self.assertEqual(pack.run('git', '-C', source, 'status', '--porcelain').stdout, '')
            exclude = (source / '.git/info/exclude').read_text()
            self.assertEqual(exclude.splitlines().count('/config.json'), 1)

    def test_source_config_does_not_replace_existing_or_tracked_file(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            session = Path(directory) / 'sessions' / 'example'
            source = session / 'source'
            runtime = session / 'runtime'
            runtime.mkdir(parents=True)
            (runtime / 'config.json').write_text('{}')
            pack.run('git', 'init', '--ref-format=files', source)
            (source / 'config.json').write_text('existing config')
            with self.assertRaisesRegex(RuntimeError, 'already exists'):
                pack.ensure_source_config('example')
            pack.run('git', '-C', source, 'add', 'config.json')
            with self.assertRaisesRegex(RuntimeError, 'tracked source config'):
                pack.ensure_source_config('example')
            self.assertEqual((source / 'config.json').read_text(), 'existing config')

    def test_fresh_clones_use_latest_remote_head_and_resolve_remote_refs(self):
        # A file:// repository exercises Git transport without network access.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            remote = root / 'remote'
            pack.run('git', 'init', '--ref-format=files', '--initial-branch=main', remote)

            def git(*args):
                return pack.run('git', '-C', remote, *args).stdout.strip()

            def commit(message):
                git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                    'commit', '--allow-empty', '-m', message)
                return git('rev-parse', 'HEAD')

            first = commit('first')
            git('tag', 'v1')
            pack.clone_source(remote.as_uri(), root / 'initial')
            self.assertEqual(pack.checkout_source(root / 'initial', 'initial', 'HEAD'), first)
            latest = commit('latest')
            git('checkout', '-b', 'feature')
            feature = commit('feature')
            git('checkout', '--detach')
            hidden = commit('pull request')
            git('update-ref', 'refs/pull/123/head', hidden)
            git('checkout', 'main')
            pack.run('git', '-C', root / 'initial', 'pull', '--ff-only')
            self.assertEqual(pack.run('git', '-C', root / 'initial', 'rev-parse', 'HEAD').stdout.strip(), latest)
            for number, (ref, expected) in enumerate((('HEAD', latest), ('feature', feature),
                                                     ('v1', first), (feature, feature),
                                                     ('refs/pull/123/head', hidden))):
                destination = root / f'clone-{number}'
                pack.clone_source(remote.as_uri(), destination)
                self.assertEqual(pack.checkout_source(destination, f'agent-{number}', ref), expected)
                self.assertEqual(pack.run('git', '-C', destination, 'branch', '--show-current').stdout.strip(),
                                 f'pack/agent-{number}')
                self.assertEqual(pack.run('git', '-C', destination, 'remote', 'get-url', 'origin').stdout.strip(),
                                 remote.as_uri())
                tracking = pack.run('git', '-C', destination, 'config', '--get',
                                    f'branch.pack/agent-{number}.merge', check=False)
                if ref in ('HEAD', 'feature'):
                    self.assertEqual(tracking.stdout.strip(), 'refs/heads/main' if ref == 'HEAD' else 'refs/heads/feature')
                else:
                    self.assertNotEqual(tracking.returncode, 0)

    def test_fresh_clone_copies_host_git_identity_into_local_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            host = root / 'host'
            remote = root / 'remote'
            destination = root / 'clone'
            with patch.object(pack, 'ROOT', host), patch.dict(os.environ, {
                    'GIT_CONFIG_GLOBAL': str(root / 'gitconfig'),
                    'GIT_CONFIG_NOSYSTEM': '1'}):
                pack.run('git', 'init', '--ref-format=files', host)
                pack.run('git', 'init', '--ref-format=files', remote)
                pack.run('git', 'config', '--global', 'user.name', 'Global Name')
                pack.run('git', 'config', '--global', 'user.email', 'host@example.invalid')
                pack.run('git', '-C', host, 'config', '--local', 'user.name', 'Local Name')
                pack.clone_source(remote.as_uri(), destination)
                self.assertEqual(pack.run('git', '-C', destination, 'config', '--local',
                                          '--get', 'user.name').stdout.strip(), 'Local Name')
                self.assertEqual(pack.run('git', '-C', destination, 'config', '--local',
                                          '--get', 'user.email').stdout.strip(), 'host@example.invalid')

    def test_image_verification_clones_remote_without_local_source_mount(self):
        with patch.object(pack.sys, 'argv', ['pack', 'image', 'verify']), \
             patch.object(pack, 'run') as run:
            run.return_value.returncode = 0
            self.assertEqual(pack.main(), 0)
        arguments = run.call_args.args
        self.assertNotIn('--mount', arguments)
        self.assertEqual(arguments[-1], 'https://github.com/hound-search/hound.git')

    def test_balance_targets_new_session_and_blocks_without_client_focus(self):
        session = {'rex_session': 'session-1', 'pi_block': 'pi-1', 'shell_block': 'shell-1'}
        with patch.object(pack, 'data') as call, patch.object(pack, 'persist'):
            pack.balance_rex(session)
        arguments = call.call_args.args
        self.assertEqual(arguments[:6], ('rex', 'api', 'call', '-s', 'session-1', 'session.resize_pane'))
        self.assertEqual(json.loads(arguments[6]), {'direction': 'horizontal',
                         'before_block_id': 'pi-1', 'after_block_id': 'shell-1', 'ratio': 0.5})
        self.assertTrue(session['splits_balanced'])

    def test_switch_rex_uses_only_connected_app_and_explicit_session(self):
        listing = {'clients': [
            {'client_id': 'client-1', 'info': {'kind': 'app'}, 'connection_state': 'connected'},
            {'client_id': 'unnamed-connection', 'connection_state': 'connected'},
            {'client_id': 'cli-connection', 'info': {'kind': 'cli'}, 'connection_state': 'connected'},
            {'client_id': 'lost-app', 'info': {'kind': 'app'}, 'connection_state': 'lost'},
        ]}
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(pack, 'run') as run, \
             patch.object(pack, 'data', side_effect=[listing, {'actions': [{'name': 'session.select'}]}]) as data:
            pack.select_rex({'rex_session': 'session-1'})
        self.assertEqual(data.call_args_list[0].args, ('rex', 'client', 'ls', '--json'))
        run.assert_called_once_with('rex', '-C', 'client-1', 'do', 'session.select', 'session_id=session-1')

    def test_switch_rex_respects_explicit_client_and_environment(self):
        for supplied, expected in (('chosen-client', 'chosen-client'), (None, 'environment-client')):
            with patch.dict(os.environ, {'REX_CLIENT': 'environment-client'}), \
                 patch.object(pack, 'run') as run, \
                 patch.object(pack, 'data', return_value=[{'name': 'session.select'}]):
                pack.select_rex({'rex_session': 'session-1'}, supplied)
            run.assert_called_once_with('rex', '-C', expected, 'do', 'session.select', 'session_id=session-1')

    def test_ambiguous_rex_clients_do_not_switch_or_fail_creation(self):
        listing = {'clients': [
            {'client_id': 'client-1', 'info': {'kind': 'app'}, 'connection_state': 'connected'},
            {'client_id': 'client-2', 'info': {'kind': 'app'}, 'connection_state': 'connected'},
        ]}
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(pack, 'run') as run, \
             patch.object(pack, 'data', return_value=listing) as data, patch('builtins.print') as output:
            pack.select_rex({'rex_session': 'session-1'})
        run.assert_not_called()
        data.assert_called_once_with('rex', 'client', 'ls', '--json')
        self.assertIn('Multiple Rex apps', str(output.call_args))

    def test_rex_remote_control_failure_is_reported_without_raising(self):
        with patch.object(pack, 'run', side_effect=RuntimeError('Remote Control is disabled')), \
             patch.object(pack, 'data', return_value=[{'name': 'session.select'}]), \
             patch('builtins.print') as output:
            pack.select_rex({'rex_session': 'session-1'}, 'client-1')
        self.assertIn('Remote Control is disabled', str(output.call_args))

    def test_new_parses_stay_and_client_options(self):
        for options, stay in (([], False), (['--stay'], True), (['--client', 'my-mac'], False)):
            with tempfile.TemporaryDirectory() as directory, \
                 patch.object(pack, 'STATE', Path(directory)), \
                 patch.object(pack.sys, 'argv', ['pack', 'new', 'example', *options]), \
                 patch.object(pack, 'create') as create:
                self.assertEqual(pack.main(), 0)
            self.assertEqual(create.call_args.args[0].stay, stay)
            self.assertEqual(create.call_args.args[0].client, 'my-mac' if '--client' in options else None)

    def test_clone_and_repair_with_real_reftable_repository(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            source = Path(directory) / 'sessions' / 'example' / 'source'
            source.mkdir(parents=True)
            pack.run('git', 'init', '--ref-format=reftable', source)
            pack.run('git', '-C', source, '-c', 'user.name=Test',
                        '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-m', 'initial')
            pack.run('git', '-C', source, 'branch', 'topic')
            revision = pack.run('git', '-C', source, 'rev-parse', 'HEAD').stdout
            (source / 'staged.txt').write_text('staged version\n')
            pack.run('git', '-C', source, 'add', 'staged.txt')
            (source / 'staged.txt').write_text('unstaged version\n')
            (source / 'untracked.txt').write_text('untracked\n')
            status = pack.run('git', '-C', source, 'status', '--porcelain').stdout
            refs = pack.run('git', '-C', source, 'show-ref').stdout
            clone = Path(directory) / 'clone'
            with patch.dict(os.environ, {'GIT_DEFAULT_REF_FORMAT': 'reftable'}):
                pack.clone_source(source, clone)
            self.assertEqual(pack.run('git', '-C', clone, 'rev-parse', '--show-ref-format').stdout.strip(), 'files')
            self.assertEqual(pack.run('git', '-C', clone, 'rev-parse', 'HEAD').stdout, revision)
            with patch.object(pack, 'container', return_value={'State': {'Running': False}}), patch('builtins.print'):
                pack.repair_git({'name': 'example'})
            self.assertEqual(pack.run('git', '-C', source, 'rev-parse', '--show-ref-format').stdout.strip(), 'files')
            self.assertEqual(pack.run('git', '-C', source, 'show-ref').stdout, refs)
            self.assertEqual(pack.run('git', '-C', source, 'status', '--porcelain').stdout, status)
            self.assertEqual((source / 'staged.txt').read_text(), 'unstaged version\n')
            self.assertEqual(pack.run('git', '-C', source, 'show', ':staged.txt').stdout, 'staged version\n')

    def test_git_repair_refuses_running_session(self):
        with patch.object(pack, 'container', return_value={'State': {'Running': True}}), \
             patch.object(pack, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Stop the session first'):
                pack.repair_git({'name': 'example'})
            run.assert_not_called()

    def test_last_agent_ends_rex_session_and_clears_target(self):
        session = {'name': 'example', 'rex_session': 'session-1', 'window': 'window-1',
                   'pi_block': 'pi-1', 'shell_block': 'shell-1'}
        settings = {'rex_session': 'session-1'}
        with patch.object(pack, 'data', return_value=[{'window_id': 'window-1'}]), \
             patch.object(pack, 'records', return_value=[session]), \
             patch.object(pack, 'run') as run, patch.object(pack, 'save'), \
             patch.object(pack, 'persist'):
            pack.release_rex(session, settings)
        run.assert_called_once_with('rex', 'kill', 'session-1')
        self.assertIsNone(settings['rex_session'])
        self.assertNotIn('rex_session', session)
        self.assertNotIn('window', session)

    def test_removal_preserves_other_agents_and_unrelated_windows(self):
        for others, windows in (([{'name': 'other', 'rex_session': 'session-1'}], [{'window_id': 'window-1'}]),
                                ([], [{'window_id': 'window-1'}, {'window_id': 'unrelated'}])):
            session = {'name': 'example', 'rex_session': 'session-1', 'window': 'window-1'}
            with patch.object(pack, 'data', return_value=windows), \
                 patch.object(pack, 'records', return_value=[session, *others]), \
                 patch.object(pack, 'run') as run, patch.object(pack, 'close_window') as close, \
                 patch.object(pack, 'persist'):
                pack.release_rex(session, {'rex_session': 'session-1'})
            run.assert_not_called()
            close.assert_called_once_with(session)

    def test_remove_closes_rex_before_removing_container(self):
        session = {'name': 'example', 'container': 'container-1', 'rex_session': 'session-1', 'window': 'window-1'}
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(pack, 'STATE', Path(directory)), \
             patch.object(pack.sys, 'argv', ['pack', 'remove', 'example', '--purge']), \
             patch.object(pack, 'record', return_value=session), \
             patch.object(pack, 'container'), patch.object(pack, 'run') as run, \
             patch.object(pack, 'release_rex') as release:
            (Path(directory) / 'sessions' / 'example').mkdir(parents=True)
            run.return_value.returncode = 0
            events = []
            release.side_effect = lambda *args: events.append('rex')
            run.side_effect = lambda *args, **kwargs: (events.append('remove') if args[:2] == ('docker', 'rm') else None) or type('Result', (), {'returncode': 0})()
            self.assertEqual(pack.main(), 0)
            self.assertEqual(events, ['rex', 'remove'])

    def test_shared_store_is_private_and_existing_credentials_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            auth = pack.prepare_auth()
            path = auth / 'auth.json'
            self.assertEqual(auth.stat().st_mode & 0o777, 0o700)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.write_text('{"test": "credential-placeholder"}')
            pack.prepare_auth()
            self.assertEqual(path.read_text(), '{"test": "credential-placeholder"}')

    def test_session_profiles_share_auth_but_preserve_legacy_file(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            profile = Path(directory) / 'sessions' / 'example' / 'pi'
            profile.mkdir(parents=True)
            (profile / 'auth.json').write_text('old-credential-placeholder')
            (profile / 'settings.json').write_text('{}')
            pack.prepare_profile('example')
            pack.prepare_profile('example')
            self.assertEqual(os.readlink(profile / 'auth.json'), '/pack-auth/auth.json')
            self.assertEqual((profile / 'auth.before-shared.json').read_text(), 'old-credential-placeholder')
            self.assertEqual((profile / 'settings.json').read_text(), '{}')

    def test_login_runs_host_pi_with_shared_directory_and_propagates_failure(self):
        for status in (0, 1):
            with tempfile.TemporaryDirectory() as directory, \
                 patch.object(pack, 'STATE', Path(directory)), \
                 patch.object(pack.sys, 'argv', ['pack', 'login']), \
                 patch.object(pack.shutil, 'which', return_value='/bin/pi'), \
                 patch.object(pack, 'run') as run, patch('builtins.print'):
                run.return_value.returncode = status
                self.assertEqual(pack.main(), status)
                pi = run.call_args_list[0]
                self.assertEqual(pi.args, ('pi', 'auth', 'login', 'openai-codex'))
                self.assertEqual(pi.kwargs['env']['PI_CODING_AGENT_DIR'], str(Path(directory) / 'auth'))
                self.assertFalse(pi.kwargs['capture'])
                self.assertEqual(run.call_count, 1 if status else 2)
                if not status:
                    gh = run.call_args_list[1]
                    self.assertEqual(gh.args, ('gh', 'auth', 'login', '--hostname', 'github.com',
                                               '--web', '--git-protocol', 'https', '--insecure-storage'))
                    self.assertEqual(gh.kwargs['env']['GH_CONFIG_DIR'], str(Path(directory) / 'auth' / 'gh'))
                    self.assertEqual(gh.kwargs['env']['GIT_CONFIG_GLOBAL'], str(Path(directory) / 'auth' / 'gh' / 'gitconfig'))

    def test_github_login_failure_retains_codex_and_restricts_credentials(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(pack, 'STATE', Path(directory)), \
             patch.object(pack.shutil, 'which', return_value='/bin/tool'), \
             patch.dict(os.environ, {'GH_TOKEN': 'placeholder', 'GITHUB_TOKEN': 'placeholder'}), \
             patch.object(pack, 'run') as run, patch('builtins.print'):
            def authenticate(*args, **kwargs):
                if args[0] == 'pi':
                    (Path(directory) / 'auth' / 'auth.json').write_text('{"test": "placeholder"}')
                    return type('Result', (), {'returncode': 0})()
                self.assertNotIn('GH_TOKEN', kwargs['env'])
                self.assertNotIn('GITHUB_TOKEN', kwargs['env'])
                github = Path(kwargs['env']['GH_CONFIG_DIR'])
                (github / 'hosts.yml').write_text('placeholder')
                return type('Result', (), {'returncode': 1})()
            run.side_effect = authenticate
            self.assertEqual(pack.login(), 1)
            github = Path(directory) / 'auth' / 'gh'
            self.assertEqual(github.stat().st_mode & 0o777, 0o700)
            self.assertEqual((github / 'hosts.yml').stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads((Path(directory) / 'auth' / 'auth.json').read_text()), {'test': 'placeholder'})

    def test_github_only_login_skips_pi(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(pack, 'STATE', Path(directory)), \
             patch.object(pack.sys, 'argv', ['pack', 'login', '--github-only']), \
             patch.object(pack.shutil, 'which', side_effect=lambda name: '/bin/gh' if name == 'gh' else None), \
             patch.object(pack, 'run') as run, patch('builtins.print'):
            run.return_value.returncode = 0
            self.assertEqual(pack.main(), 0)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[:3], ('gh', 'auth', 'login'))
            self.assertEqual(run.call_args.kwargs['env']['GH_CONFIG_DIR'], str(Path(directory) / 'auth' / 'gh'))

    def test_login_checks_both_host_tools_before_authenticating(self):
        with patch.object(pack.shutil, 'which', side_effect=lambda name: '/bin/pi' if name == 'pi' else None), \
             patch.object(pack, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Install gh'):
                pack.login()
            run.assert_not_called()

    def test_container_mounts_shared_directory_read_write(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            (Path(directory) / 'sessions' / 'example').mkdir(parents=True)
            options = pack.container_options({'name': 'example', 'container': 'example', 'port': 6090})
            self.assertIn(f'type=bind,source={pack.STATE / "auth"},target=/pack-auth', options)
            info = {'Mounts': [{'Source': str((pack.STATE / 'auth').resolve()),
                                'Destination': '/pack-auth', 'RW': True}]}
            self.assertTrue(pack.has_shared_auth(info))
            info['Mounts'][0]['RW'] = False
            self.assertFalse(pack.has_shared_auth(info))

    def test_metadata_is_host_managed_and_mounted_read_only(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            session = {'name': 'example', 'container': 'hound-pack-example', 'port': 6090}
            pack.persist(session)
            metadata = Path(directory) / 'metadata' / 'example'
            legacy = Path(directory) / 'sessions' / 'example' / 'session.json'
            pack.save(legacy, {'name': '../outside', 'port': 1})
            self.assertEqual(pack.record('example'), session)
            self.assertEqual(pack.records(), [session])
            options = pack.container_options(session)
            self.assertIn(f'type=bind,source={metadata},target=/session/metadata,readonly', options)
            info = {'Mounts': [{'Source': str(metadata.resolve()),
                                'Destination': '/session/metadata', 'RW': False}]}
            self.assertTrue(pack.has_readonly_metadata(info, 'example'))
            info['Mounts'][0]['RW'] = True
            self.assertFalse(pack.has_readonly_metadata(info, 'example'))
            session['port'] = 6091
            pack.persist(session)
            self.assertEqual(json.loads((metadata / 'session.json').read_text())['port'], 6091)

    def test_legacy_record_must_match_session_identity(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            legacy = Path(directory) / 'sessions' / 'example' / 'session.json'
            pack.save(legacy, {'name': 'example', 'container': 'hound-pack-example'})
            self.assertEqual(pack.record('example')['name'], 'example')
            for name, container in (('../outside', 'hound-pack-example'),
                                    ('example', 'hound-pack-other')):
                pack.save(legacy, {'name': name, 'container': container})
                with self.assertRaisesRegex(RuntimeError, 'identity'):
                    pack.record('example')

    def test_metadata_migration_reuses_shared_authentication(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)), \
             patch.object(pack, 'container') as container, patch.object(pack, 'run') as run, \
             patch.object(pack, 'prepare_profile') as prepare_profile, patch('builtins.print'):
            session = {'name': 'example', 'container': 'hound-pack-example', 'port': 6090}
            legacy = Path(directory) / 'sessions' / 'example' / 'session.json'
            pack.save(legacy, session)
            container.return_value = {
                'State': {'Running': False}, 'Image': 'sha256:original',
                'Mounts': [{'Source': str((Path(directory) / 'auth').resolve()),
                            'Destination': '/pack-auth', 'RW': True}],
            }
            pack.migrate_auth(pack.record('example'), metadata_only=True)
            prepare_profile.assert_not_called()
            self.assertFalse(legacy.exists())
            self.assertEqual(pack.record('example')['metadata_backup_container'],
                             'hound-pack-example-pre-readonly-metadata')
            self.assertIn(f'type=bind,source={Path(directory) / "metadata" / "example"},target=/session/metadata,readonly',
                          run.call_args_list[1].args)

    def test_session_directory_cannot_be_a_symlink(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)):
            sessions = Path(directory) / 'sessions'
            sessions.mkdir()
            (sessions / 'example').symlink_to(Path(directory), target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, 'Invalid session directory'):
                pack.session_directory('example')

    def test_remove_archives_or_purges_host_metadata(self):
        for purge in (False, True):
            with tempfile.TemporaryDirectory() as directory, patch.object(pack, 'STATE', Path(directory)), \
                 patch.object(pack.sys, 'argv', ['pack', 'remove', 'example'] + (['--purge'] if purge else [])), \
                 patch.object(pack, 'container'), patch.object(pack, 'run') as run, \
                 patch.object(pack, 'release_rex'), patch('builtins.print'):
                session = {'name': 'example', 'container': 'hound-pack-example', 'port': 6090}
                (Path(directory) / 'sessions' / 'example').mkdir(parents=True)
                pack.persist(session)
                run.return_value.returncode = 0
                self.assertEqual(pack.main(), 0)
                self.assertEqual(pack.records(), [])
                archived = Path(directory) / 'archive' / 'example' / 'session.json'
                if purge:
                    self.assertFalse(archived.exists())
                else:
                    self.assertEqual(json.loads(archived.read_text()), session)

    def test_migration_requires_stopped_container(self):
        with patch.object(pack, 'container', return_value={'State': {'Running': True}}), \
             patch.object(pack, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Stop the session first'):
                pack.migrate_auth({'name': 'example', 'container': 'example'})
            run.assert_not_called()

    def test_migration_keeps_original_container_and_image(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(pack, 'STATE', Path(directory)), \
             patch.object(pack, 'container', return_value={'State': {'Running': False}, 'Image': 'sha256:original'}), \
             patch.object(pack, 'run') as run, patch('builtins.print'):
            session = {'name': 'example', 'container': 'example', 'port': 6090}
            pack.migrate_auth(session)
            self.assertEqual(run.call_args_list[0].args, ('docker', 'rename', 'example', 'example-pre-shared-auth'))
            self.assertEqual(run.call_args_list[1].args[:2], ('docker', 'create'))
            self.assertEqual(run.call_args_list[1].args[-1], 'sha256:original')
            self.assertEqual(session['auth_backup_container'], 'example-pre-shared-auth')
            self.assertEqual(session['status'], 'stopped')

    def test_failed_migration_restores_old_container_name_and_credentials(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(pack, 'STATE', Path(directory)), \
             patch.object(pack, 'container', return_value={'State': {'Running': False}, 'Image': 'sha256:original'}), \
             patch.object(pack, 'run') as run:
            profile = Path(directory) / 'sessions' / 'example' / 'pi'
            profile.mkdir(parents=True)
            (profile / 'auth.json').write_text('old-credential-placeholder')
            missing = type('Result', (), {'returncode': 1})()
            run.side_effect = [None, RuntimeError('create failed'), missing, None]
            with self.assertRaisesRegex(RuntimeError, 'create failed'):
                pack.migrate_auth({'name': 'example', 'container': 'example', 'port': 6090})
            self.assertEqual(run.call_args.args, ('docker', 'rename', 'example-pre-shared-auth', 'example'))
            self.assertFalse((profile / 'auth.json').is_symlink())
            self.assertEqual((profile / 'auth.json').read_text(), 'old-credential-placeholder')

    def test_generated_names_exclude_active_and_archived_names(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(pack, 'STATE', Path(directory)), \
             patch.object(pack, 'ADJECTIVES', ('clever',)), \
             patch.object(pack, 'NOUNS', ('fox', 'owl', 'otter')):
            (Path(directory) / 'sessions' / 'clever-fox').mkdir(parents=True)
            (Path(directory) / 'archive' / 'clever-owl').mkdir(parents=True)
            self.assertEqual(pack.generate_name(), 'clever-otter')
            pack.validate_name(pack.generate_name())
            (Path(directory) / 'sessions' / 'clever-otter').mkdir()
            with self.assertRaisesRegex(RuntimeError, 'explicit name'):
                pack.generate_name()

    def test_new_accepts_generated_and_explicit_names(self):
        for supplied, expected in (([], 'clever-otter'), (['my-session'], 'my-session')):
            with tempfile.TemporaryDirectory() as directory, \
                 patch.object(pack, 'STATE', Path(directory)), \
                 patch.object(pack.sys, 'argv', ['pack', 'new', *supplied]), \
                 patch.object(pack, 'generate_name', return_value='clever-otter') as generate, \
                 patch.object(pack, 'create') as create, \
                 patch('builtins.print'):
                self.assertEqual(pack.main(), 0)
                self.assertEqual(create.call_args.args[0].name, expected)
                self.assertEqual(generate.call_count, 0 if supplied else 1)

    def test_names_cannot_escape_session_directory(self):
        for name in ('../outside', 'UPPER', 'a/b', '', '-option'):
            with self.assertRaises(RuntimeError):
                pack.validate_name(name)
        pack.validate_name('fix-search-2')

    def test_port_allocation_skips_bound_and_reserved_ports(self):
        with patch.object(pack.socket, 'socket') as socket_mock:
            bind = socket_mock.return_value.__enter__.return_value.bind
            bind.side_effect = [OSError(errno.EADDRINUSE, 'in use'), None]
            self.assertEqual(pack.available_port(6090, {6091}), 6092)
            self.assertEqual(bind.call_args_list[1].args[0], ('127.0.0.1', 6092))

    def test_port_allocation_reports_permission_errors(self):
        with patch.object(pack.socket, 'socket') as socket_mock:
            socket_mock.return_value.__enter__.return_value.bind.side_effect = PermissionError(errno.EPERM, 'denied')
            with self.assertRaises(PermissionError):
                pack.available_port(6090, set())

    def test_state_is_private_and_round_trips(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'session.json'
            pack.save(path, {'name': 'example'})
            self.assertEqual(json.loads(path.read_text()), {'name': 'example'})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_container_ownership_is_checked(self):
        result = type('Result', (), {'returncode': 0, 'stdout': json.dumps([
            {'Config': {'Labels': {pack.LABEL: '/another/pack'}}}])})()
        with patch.object(pack, 'run', return_value=result):
            with self.assertRaisesRegex(RuntimeError, 'ownership'):
                pack.container({'container': 'example'})

    def test_rex_commands_target_returned_ids(self):
        session = {'name': 'example', 'port': 6090, 'container': 'example',
                   'rex_session': 'session-1', 'rex_label': 'hound-example'}
        created = {'window_id': 'window-1', 'block_ids': ['pi-1']}
        with patch.object(pack, 'data', side_effect=[[], created, {'block_ids': ['shell-1']}, {}]) as call, \
             patch.object(pack, 'persist'):
            pack.attach(session, {'rex_session': 'session-1'})
        split = call.call_args_list[2].args
        self.assertEqual(split[split.index('-s') + 1], 'session-1')
        self.assertEqual(split[split.index('-b') + 1], 'pi-1')
        self.assertEqual(session['shell_block'], 'shell-1')
        balance = call.call_args_list[3].args
        self.assertEqual(balance[:6], ('rex', 'api', 'call', '-s', 'session-1', 'session.resize_pane'))
        self.assertEqual(json.loads(balance[6])['ratio'], 0.5)

    def test_stale_saved_target_creates_replacement_session(self):
        session = {'name': 'example', 'port': 6090, 'container': 'container-1', 'rex_session': 'old-session'}
        settings = {'rex_session': 'old-session'}
        created = {'session_id': 'new-session', 'initial_windows': [
            {'window_id': 'window-1', 'block_ids': ['pi-1']} ]}
        with patch.object(pack, 'data', side_effect=[
                RuntimeError('rex failed: Error: session target "old-session" not found'),
                created, {'block_ids': ['shell-1']}, {}]) as call, \
             patch.object(pack, 'persist'), patch.object(pack, 'save'), patch('builtins.print'):
            pack.attach(session, settings)
        self.assertEqual(call.call_args_list[1].args[:2], ('rex', 'new'))
        self.assertIsNone(settings['rex_session'])
        self.assertEqual(session['rex_session'], 'new-session')
        self.assertEqual(call.call_args_list[1].args[2], 'hound-example')

    def test_stale_agent_window_gets_own_session(self):
        session = {'name': 'example', 'port': 6090, 'container': 'container-1',
                   'rex_session': 'old-session', 'window': 'old-window', 'shell_block': 'old-shell'}
        settings = {'rex_session': 'current-session'}
        with patch.object(pack, 'data', side_effect=[
                RuntimeError('session target "old-session" not found'),
                {'session_id': 'new-session', 'initial_windows': [
                    {'window_id': 'new-window', 'block_ids': ['pi-1']}]},
                {'block_ids': ['shell-1']}, {}]) as call, \
             patch.object(pack, 'persist'), patch('builtins.print'):
            pack.attach(session, settings)
        self.assertEqual(call.call_args_list[1].args[:3], ('rex', 'new', 'hound-example'))
        self.assertEqual(session['rex_session'], 'new-session')
        self.assertEqual(session['window'], 'new-window')

    def test_rex_connection_errors_do_not_create_duplicate_sessions(self):
        settings = {'rex_session': 'session-1'}
        with patch.object(pack, 'data', side_effect=RuntimeError('permission denied')) as call, \
             patch.object(pack, 'save') as save:
            with self.assertRaisesRegex(RuntimeError, 'permission denied'):
                pack.attach({'name': 'example', 'rex_session': 'session-1'}, settings)
        self.assertEqual(call.call_count, 1)
        save.assert_not_called()
        self.assertEqual(settings['rex_session'], 'session-1')

    def test_new_agent_ignores_global_rex_target(self):
        session = {'name': 'example', 'port': 6090, 'container': 'container-1'}
        created = {'session_id': 'own-session', 'initial_windows': [
            {'window_id': 'window-1', 'block_ids': ['pi-1']}]}
        with patch.object(pack, 'data', side_effect=[created, {'block_ids': ['shell-1']}, {}]) as call, \
             patch.object(pack, 'persist'):
            pack.attach(session, {'rex_session': 'another-agents-session'})
        self.assertEqual(call.call_args_list[0].args[:3], ('rex', 'new', 'hound-example'))
        self.assertEqual(session['rex_session'], 'own-session')

    def test_open_renames_existing_unshared_session(self):
        session = {'name': 'example', 'port': 6090, 'container': 'container-1',
                   'rex_session': 'session-1', 'window': 'window-1', 'pi_block': 'pi-1', 'shell_block': 'shell-1'}
        with patch.object(pack, 'data', return_value=[{'window_id': 'window-1'}]), \
             patch.object(pack, 'records', return_value=[session]), \
             patch.object(pack, 'run') as run, patch.object(pack, 'persist'), patch('builtins.print'):
            pack.attach(session, {})
        run.assert_called_once_with('rex', 'session', 'rename', 'session-1', 'hound-example')
        self.assertEqual(session['rex_label'], 'hound-example')

    def test_removal_tolerates_previously_deleted_rex_session(self):
        session = {'name': 'example', 'rex_session': 'old-session', 'window': 'old-window'}
        settings = {'rex_session': 'old-session'}
        with patch.object(pack, 'data', side_effect=RuntimeError('session target "old-session" not found')), \
             patch.object(pack, 'save'), patch.object(pack, 'persist'), patch.object(pack, 'run') as run:
            pack.release_rex(session, settings)
        run.assert_not_called()
        self.assertIsNone(settings['rex_session'])
        self.assertNotIn('rex_session', session)


if __name__ == '__main__':
    unittest.main()
