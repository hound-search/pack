import json
import errno
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import importlib.util
from importlib.machinery import SourceFileLoader

_loader = SourceFileLoader('factory', str(Path(__file__).resolve().parents[1] / 'factory'))
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
factory = importlib.util.module_from_spec(_spec)
_loader.exec_module(factory)


class FactoryTests(unittest.TestCase):
    def test_clone_and_repair_with_real_reftable_repository(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(factory, 'STATE', Path(directory)):
            source = Path(directory) / 'sessions' / 'example' / 'source'
            source.mkdir(parents=True)
            factory.run('git', 'init', '--ref-format=reftable', source)
            factory.run('git', '-C', source, '-c', 'user.name=Test',
                        '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-m', 'initial')
            factory.run('git', '-C', source, 'branch', 'topic')
            revision = factory.run('git', '-C', source, 'rev-parse', 'HEAD').stdout
            (source / 'staged.txt').write_text('staged version\n')
            factory.run('git', '-C', source, 'add', 'staged.txt')
            (source / 'staged.txt').write_text('unstaged version\n')
            (source / 'untracked.txt').write_text('untracked\n')
            status = factory.run('git', '-C', source, 'status', '--porcelain').stdout
            refs = factory.run('git', '-C', source, 'show-ref').stdout
            clone = Path(directory) / 'clone'
            with patch.dict(os.environ, {'GIT_DEFAULT_REF_FORMAT': 'reftable'}):
                factory.clone_source(source, clone)
            self.assertEqual(factory.run('git', '-C', clone, 'rev-parse', '--show-ref-format').stdout.strip(), 'files')
            self.assertEqual(factory.run('git', '-C', clone, 'rev-parse', 'HEAD').stdout, revision)
            with patch.object(factory, 'container', return_value={'State': {'Running': False}}), patch('builtins.print'):
                factory.repair_git({'name': 'example'})
            self.assertEqual(factory.run('git', '-C', source, 'rev-parse', '--show-ref-format').stdout.strip(), 'files')
            self.assertEqual(factory.run('git', '-C', source, 'show-ref').stdout, refs)
            self.assertEqual(factory.run('git', '-C', source, 'status', '--porcelain').stdout, status)
            self.assertEqual((source / 'staged.txt').read_text(), 'unstaged version\n')
            self.assertEqual(factory.run('git', '-C', source, 'show', ':staged.txt').stdout, 'staged version\n')

    def test_git_repair_refuses_running_session(self):
        with patch.object(factory, 'container', return_value={'State': {'Running': True}}), \
             patch.object(factory, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Stop the session first'):
                factory.repair_git({'name': 'example'})
            run.assert_not_called()

    def test_last_agent_ends_rex_session_and_clears_target(self):
        session = {'name': 'example', 'rex_session': 'session-1', 'window': 'window-1',
                   'pi_block': 'pi-1', 'shell_block': 'shell-1'}
        settings = {'rex_session': 'session-1'}
        with patch.object(factory, 'data', return_value=[{'window_id': 'window-1'}]), \
             patch.object(factory, 'records', return_value=[session]), \
             patch.object(factory, 'run') as run, patch.object(factory, 'save'), \
             patch.object(factory, 'persist'):
            factory.release_rex(session, settings)
        run.assert_called_once_with('rex', 'kill', 'session-1')
        self.assertIsNone(settings['rex_session'])
        self.assertNotIn('rex_session', session)
        self.assertNotIn('window', session)

    def test_removal_preserves_other_agents_and_unrelated_windows(self):
        for others, windows in (([{'name': 'other', 'rex_session': 'session-1'}], [{'window_id': 'window-1'}]),
                                ([], [{'window_id': 'window-1'}, {'window_id': 'unrelated'}])):
            session = {'name': 'example', 'rex_session': 'session-1', 'window': 'window-1'}
            with patch.object(factory, 'data', return_value=windows), \
                 patch.object(factory, 'records', return_value=[session, *others]), \
                 patch.object(factory, 'run') as run, patch.object(factory, 'close_window') as close, \
                 patch.object(factory, 'persist'):
                factory.release_rex(session, {'rex_session': 'session-1'})
            run.assert_not_called()
            close.assert_called_once_with(session)

    def test_remove_closes_rex_before_removing_container(self):
        session = {'name': 'example', 'container': 'container-1', 'rex_session': 'session-1', 'window': 'window-1'}
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(factory, 'STATE', Path(directory)), \
             patch.object(factory.sys, 'argv', ['factory', 'remove', 'example', '--purge']), \
             patch.object(factory, 'record', return_value=session), \
             patch.object(factory, 'container'), patch.object(factory, 'run') as run, \
             patch.object(factory, 'release_rex') as release:
            (Path(directory) / 'sessions' / 'example').mkdir(parents=True)
            run.return_value.returncode = 0
            events = []
            release.side_effect = lambda *args: events.append('rex')
            run.side_effect = lambda *args, **kwargs: (events.append('remove') if args[:2] == ('docker', 'rm') else None) or type('Result', (), {'returncode': 0})()
            self.assertEqual(factory.main(), 0)
            self.assertEqual(events, ['rex', 'remove'])

    def test_shared_store_is_private_and_existing_credentials_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(factory, 'STATE', Path(directory)):
            auth = factory.prepare_auth()
            path = auth / 'auth.json'
            self.assertEqual(auth.stat().st_mode & 0o777, 0o700)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.write_text('{"test": "credential-placeholder"}')
            factory.prepare_auth()
            self.assertEqual(path.read_text(), '{"test": "credential-placeholder"}')

    def test_session_profiles_share_auth_but_preserve_legacy_file(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(factory, 'STATE', Path(directory)):
            profile = Path(directory) / 'sessions' / 'example' / 'pi'
            profile.mkdir(parents=True)
            (profile / 'auth.json').write_text('old-credential-placeholder')
            (profile / 'settings.json').write_text('{}')
            factory.prepare_profile('example')
            factory.prepare_profile('example')
            self.assertEqual(os.readlink(profile / 'auth.json'), '/factory-auth/auth.json')
            self.assertEqual((profile / 'auth.before-shared.json').read_text(), 'old-credential-placeholder')
            self.assertEqual((profile / 'settings.json').read_text(), '{}')

    def test_login_runs_host_pi_with_shared_directory_and_propagates_failure(self):
        for status in (0, 1):
            with tempfile.TemporaryDirectory() as directory, \
                 patch.object(factory, 'STATE', Path(directory)), \
                 patch.object(factory.sys, 'argv', ['factory', 'login']), \
                 patch.object(factory.shutil, 'which', return_value='/bin/pi'), \
                 patch.object(factory, 'run') as run, patch('builtins.print'):
                run.return_value.returncode = status
                self.assertEqual(factory.main(), status)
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
             patch.object(factory, 'STATE', Path(directory)), \
             patch.object(factory.shutil, 'which', return_value='/bin/tool'), \
             patch.dict(os.environ, {'GH_TOKEN': 'placeholder', 'GITHUB_TOKEN': 'placeholder'}), \
             patch.object(factory, 'run') as run, patch('builtins.print'):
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
            self.assertEqual(factory.login(), 1)
            github = Path(directory) / 'auth' / 'gh'
            self.assertEqual(github.stat().st_mode & 0o777, 0o700)
            self.assertEqual((github / 'hosts.yml').stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads((Path(directory) / 'auth' / 'auth.json').read_text()), {'test': 'placeholder'})

    def test_login_checks_both_host_tools_before_authenticating(self):
        with patch.object(factory.shutil, 'which', side_effect=lambda name: '/bin/pi' if name == 'pi' else None), \
             patch.object(factory, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Install gh'):
                factory.login()
            run.assert_not_called()

    def test_container_mounts_shared_directory_read_write(self):
        options = factory.container_options({'name': 'example', 'container': 'example', 'port': 6090})
        self.assertIn(f'type=bind,source={factory.STATE / "auth"},target=/factory-auth', options)
        info = {'Mounts': [{'Source': str((factory.STATE / 'auth').resolve()),
                            'Destination': '/factory-auth', 'RW': True}]}
        self.assertTrue(factory.has_shared_auth(info))
        info['Mounts'][0]['RW'] = False
        self.assertFalse(factory.has_shared_auth(info))

    def test_migration_requires_stopped_container(self):
        with patch.object(factory, 'container', return_value={'State': {'Running': True}}), \
             patch.object(factory, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Stop the session first'):
                factory.migrate_auth({'name': 'example', 'container': 'example'})
            run.assert_not_called()

    def test_migration_keeps_original_container_and_image(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(factory, 'STATE', Path(directory)), \
             patch.object(factory, 'container', return_value={'State': {'Running': False}, 'Image': 'sha256:original'}), \
             patch.object(factory, 'run') as run, patch('builtins.print'):
            session = {'name': 'example', 'container': 'example', 'port': 6090}
            factory.migrate_auth(session)
            self.assertEqual(run.call_args_list[0].args, ('docker', 'rename', 'example', 'example-pre-shared-auth'))
            self.assertEqual(run.call_args_list[1].args[:2], ('docker', 'create'))
            self.assertEqual(run.call_args_list[1].args[-1], 'sha256:original')
            self.assertEqual(session['auth_backup_container'], 'example-pre-shared-auth')
            self.assertEqual(session['status'], 'stopped')

    def test_failed_migration_restores_old_container_name_and_credentials(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(factory, 'STATE', Path(directory)), \
             patch.object(factory, 'container', return_value={'State': {'Running': False}, 'Image': 'sha256:original'}), \
             patch.object(factory, 'run') as run:
            profile = Path(directory) / 'sessions' / 'example' / 'pi'
            profile.mkdir(parents=True)
            (profile / 'auth.json').write_text('old-credential-placeholder')
            missing = type('Result', (), {'returncode': 1})()
            run.side_effect = [None, RuntimeError('create failed'), missing, None]
            with self.assertRaisesRegex(RuntimeError, 'create failed'):
                factory.migrate_auth({'name': 'example', 'container': 'example', 'port': 6090})
            self.assertEqual(run.call_args.args, ('docker', 'rename', 'example-pre-shared-auth', 'example'))
            self.assertFalse((profile / 'auth.json').is_symlink())
            self.assertEqual((profile / 'auth.json').read_text(), 'old-credential-placeholder')

    def test_generated_names_exclude_active_and_archived_names(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(factory, 'STATE', Path(directory)), \
             patch.object(factory, 'ADJECTIVES', ('clever',)), \
             patch.object(factory, 'NOUNS', ('fox', 'owl', 'otter')):
            (Path(directory) / 'sessions' / 'clever-fox').mkdir(parents=True)
            (Path(directory) / 'archive' / 'clever-owl').mkdir(parents=True)
            self.assertEqual(factory.generate_name(), 'clever-otter')
            factory.validate_name(factory.generate_name())
            (Path(directory) / 'sessions' / 'clever-otter').mkdir()
            with self.assertRaisesRegex(RuntimeError, 'explicit name'):
                factory.generate_name()

    def test_new_accepts_generated_and_explicit_names(self):
        for supplied, expected in (([], 'clever-otter'), (['my-session'], 'my-session')):
            with tempfile.TemporaryDirectory() as directory, \
                 patch.object(factory, 'STATE', Path(directory)), \
                 patch.object(factory.sys, 'argv', ['factory', 'new', *supplied]), \
                 patch.object(factory, 'generate_name', return_value='clever-otter') as generate, \
                 patch.object(factory, 'create') as create, \
                 patch('builtins.print'):
                self.assertEqual(factory.main(), 0)
                self.assertEqual(create.call_args.args[0].name, expected)
                self.assertEqual(generate.call_count, 0 if supplied else 1)

    def test_names_cannot_escape_session_directory(self):
        for name in ('../outside', 'UPPER', 'a/b', '', '-option'):
            with self.assertRaises(RuntimeError):
                factory.validate_name(name)
        factory.validate_name('fix-search-2')

    def test_port_allocation_skips_bound_and_reserved_ports(self):
        with patch.object(factory.socket, 'socket') as socket_mock:
            bind = socket_mock.return_value.__enter__.return_value.bind
            bind.side_effect = [OSError(errno.EADDRINUSE, 'in use'), None]
            self.assertEqual(factory.available_port(6090, {6091}), 6092)
            self.assertEqual(bind.call_args_list[1].args[0], ('127.0.0.1', 6092))

    def test_port_allocation_reports_permission_errors(self):
        with patch.object(factory.socket, 'socket') as socket_mock:
            socket_mock.return_value.__enter__.return_value.bind.side_effect = PermissionError(errno.EPERM, 'denied')
            with self.assertRaises(PermissionError):
                factory.available_port(6090, set())

    def test_state_is_private_and_round_trips(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'session.json'
            factory.save(path, {'name': 'example'})
            self.assertEqual(json.loads(path.read_text()), {'name': 'example'})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_container_ownership_is_checked(self):
        result = type('Result', (), {'returncode': 0, 'stdout': json.dumps([
            {'Config': {'Labels': {factory.LABEL: '/another/factory'}}}])})()
        with patch.object(factory, 'run', return_value=result):
            with self.assertRaisesRegex(RuntimeError, 'ownership'):
                factory.container({'container': 'example'})

    def test_rex_commands_target_returned_ids(self):
        session = {'name': 'example', 'port': 6090, 'container': 'example',
                   'rex_session': 'session-1', 'rex_label': 'hound-example'}
        created = {'window_id': 'window-1', 'block_ids': ['pi-1']}
        with patch.object(factory, 'data', side_effect=[[], created, {'block_ids': ['shell-1']}]) as call, \
             patch.object(factory, 'persist'):
            factory.attach(session, {'rex_session': 'session-1'})
        split = call.call_args_list[2].args
        self.assertEqual(split[split.index('-s') + 1], 'session-1')
        self.assertEqual(split[split.index('-b') + 1], 'pi-1')
        self.assertEqual(session['shell_block'], 'shell-1')

    def test_stale_saved_target_creates_replacement_session(self):
        session = {'name': 'example', 'port': 6090, 'container': 'container-1', 'rex_session': 'old-session'}
        settings = {'rex_session': 'old-session'}
        created = {'session_id': 'new-session', 'initial_windows': [
            {'window_id': 'window-1', 'block_ids': ['pi-1']} ]}
        with patch.object(factory, 'data', side_effect=[
                RuntimeError('rex failed: Error: session target "old-session" not found'),
                created, {'block_ids': ['shell-1']}]) as call, \
             patch.object(factory, 'persist'), patch.object(factory, 'save'), patch('builtins.print'):
            factory.attach(session, settings)
        self.assertEqual(call.call_args_list[1].args[:2], ('rex', 'new'))
        self.assertIsNone(settings['rex_session'])
        self.assertEqual(session['rex_session'], 'new-session')
        self.assertEqual(call.call_args_list[1].args[2], 'hound-example')

    def test_stale_agent_window_gets_own_session(self):
        session = {'name': 'example', 'port': 6090, 'container': 'container-1',
                   'rex_session': 'old-session', 'window': 'old-window', 'shell_block': 'old-shell'}
        settings = {'rex_session': 'current-session'}
        with patch.object(factory, 'data', side_effect=[
                RuntimeError('session target "old-session" not found'),
                {'session_id': 'new-session', 'initial_windows': [
                    {'window_id': 'new-window', 'block_ids': ['pi-1']}]},
                {'block_ids': ['shell-1']}]) as call, \
             patch.object(factory, 'persist'), patch('builtins.print'):
            factory.attach(session, settings)
        self.assertEqual(call.call_args_list[1].args[:3], ('rex', 'new', 'hound-example'))
        self.assertEqual(session['rex_session'], 'new-session')
        self.assertEqual(session['window'], 'new-window')

    def test_rex_connection_errors_do_not_create_duplicate_sessions(self):
        settings = {'rex_session': 'session-1'}
        with patch.object(factory, 'data', side_effect=RuntimeError('permission denied')) as call, \
             patch.object(factory, 'save') as save:
            with self.assertRaisesRegex(RuntimeError, 'permission denied'):
                factory.attach({'name': 'example', 'rex_session': 'session-1'}, settings)
        self.assertEqual(call.call_count, 1)
        save.assert_not_called()
        self.assertEqual(settings['rex_session'], 'session-1')

    def test_new_agent_ignores_global_rex_target(self):
        session = {'name': 'example', 'port': 6090, 'container': 'container-1'}
        created = {'session_id': 'own-session', 'initial_windows': [
            {'window_id': 'window-1', 'block_ids': ['pi-1']}]}
        with patch.object(factory, 'data', side_effect=[created, {'block_ids': ['shell-1']}]) as call, \
             patch.object(factory, 'persist'):
            factory.attach(session, {'rex_session': 'another-agents-session'})
        self.assertEqual(call.call_args_list[0].args[:3], ('rex', 'new', 'hound-example'))
        self.assertEqual(session['rex_session'], 'own-session')

    def test_open_renames_existing_unshared_session(self):
        session = {'name': 'example', 'port': 6090, 'container': 'container-1',
                   'rex_session': 'session-1', 'window': 'window-1', 'shell_block': 'shell-1'}
        with patch.object(factory, 'data', return_value=[{'window_id': 'window-1'}]), \
             patch.object(factory, 'records', return_value=[session]), \
             patch.object(factory, 'run') as run, patch.object(factory, 'persist'), patch('builtins.print'):
            factory.attach(session, {})
        run.assert_called_once_with('rex', 'session', 'rename', 'session-1', 'hound-example')
        self.assertEqual(session['rex_label'], 'hound-example')

    def test_removal_tolerates_previously_deleted_rex_session(self):
        session = {'name': 'example', 'rex_session': 'old-session', 'window': 'old-window'}
        settings = {'rex_session': 'old-session'}
        with patch.object(factory, 'data', side_effect=RuntimeError('session target "old-session" not found')), \
             patch.object(factory, 'save'), patch.object(factory, 'persist'), patch.object(factory, 'run') as run:
            factory.release_rex(session, settings)
        run.assert_not_called()
        self.assertIsNone(settings['rex_session'])
        self.assertNotIn('rex_session', session)


if __name__ == '__main__':
    unittest.main()
