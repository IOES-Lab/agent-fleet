import importlib.machinery
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader('fleet_cli', str(Path(__file__).with_name('fleet')))
spec = importlib.util.spec_from_loader(loader.name, loader)
assert spec is not None
fleet = importlib.util.module_from_spec(spec)
loader.exec_module(fleet)


class GatewayServiceTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(json.dumps(fleet.DEFAULTS))
        self.config['dashboard']['served_by'] = 'gateway'

    def test_gateway_keeps_verified_listener(self):
        with patch.multiple(fleet, read_token=lambda _: 'test-token', listener_pid=lambda _: 42,
                            gateway_serves=lambda _, pid: pid == 42,
                            env_file_state=lambda _: ('unused', 'ours'),
                            dashboard_get=lambda *_: (200, {})):
            self.assertEqual(fleet.service_plan(self.config, False), 'keep')

    def test_gateway_refuses_wrong_listener_or_unauthorized_token(self):
        for owned, code in ((False, 200), (True, 401)):
            with self.subTest(owned=owned, code=code), patch.multiple(
                    fleet, read_token=lambda _: 'test-token', listener_pid=lambda _: 42,
                    gateway_serves=lambda *_: owned, env_file_state=lambda _: ('unused', 'ours'),
                    dashboard_get=lambda *_: (code, {})):
                with self.assertRaises(SystemExit) as error:
                    fleet.service_plan(self.config, True)
                self.assertEqual(error.exception.code, 4)

    def test_default_config_cannot_replace_gateway_listener(self):
        self.config['dashboard']['served_by'] = 'dashboard'
        with patch.multiple(fleet, read_token=lambda _: None, listener_pid=lambda _: 42,
                            gateway_serves=lambda *_: True), patch.object(fleet.os, 'kill') as kill, \
                patch.object(fleet.os, 'makedirs') as mkdir:
            for action in (lambda: fleet.service_plan(self.config, True),
                           lambda: fleet.restart_service(self.config)):
                with self.assertRaises(SystemExit) as error:
                    action()
                self.assertEqual(error.exception.code, 4)
            kill.assert_not_called()
            mkdir.assert_not_called()

    def test_ownership_includes_launchd_job_descendants(self):
        job = SimpleNamespace(returncode=0, stdout='  pid = 42\n')
        with patch.object(fleet.subprocess, 'run', return_value=job), \
                patch.object(fleet, 'process_field', side_effect=lambda pid, _: {99: '42', 100: '1'}[pid]):
            self.assertTrue(fleet.gateway_serves(self.config, 42))
            self.assertTrue(fleet.gateway_serves(self.config, 99))
            self.assertFalse(fleet.gateway_serves(self.config, 100))


class LayoutTests(unittest.TestCase):
    @staticmethod
    def tab(key, *addresses):
        return dict(id=key, name=key, root=dict(id=key, type='row', children=[
            dict(id='p' + address, type='block', content=dict(terminal=address)) for address in addresses]))

    def test_groups_existing_and_new_panes_without_touching_other_tabs(self):
        first, other, second = self.tab('a', 't1'), self.tab('other', 't9'), self.tab('b', 't2')
        space = dict(id='space', tabs=[first, other, second])
        groups = [('Group', ['t1', 't2', 't3'])]
        result = fleet.regroup_tabs(space, groups)
        tab, untouched = result['tabs']
        self.assertEqual((tab['id'], tab['name']), ('a', 'Group'))
        self.assertIs(untouched, other)
        leaves = fleet.layout_leaves(tab['root'])
        self.assertEqual([p['content']['terminal'] for p in leaves], ['t1', 't2', 't3'])
        self.assertEqual(leaves[1]['id'], 'pt2')
        self.assertEqual(fleet.regroup_tabs(result, groups), result)
        self.assertEqual(len(space['tabs']), 3)

    def test_refuses_mixed_tab(self):
        with self.assertRaisesRegex(ValueError, 'unrelated'):
            fleet.regroup_tabs(dict(id='space', tabs=[self.tab('a', 't1', 't9')]), [('Group', ['t1'])])

    def test_view_identity(self):
        self.assertEqual(fleet.fleet_view(['python', '/bin/fleet', 'view', 'mbp/t2']), 'mbp/t2')
        self.assertEqual(fleet.fleet_view(['/bin/fleet', 'view', '--own', 't3']), 't3')
        self.assertIsNone(fleet.fleet_view(['hc', 'attach', 't4']))

    def test_nested_geometry_preserves_positions_and_relative_sizes(self):
        def pane(key, x, y, width, height):
            return dict(pane_id=key, rect=dict(x=x, y=y, width=width, height=height))

        layout = dict(splits=[dict(id='split_0_root', direction='right', ratio=.6),
                              dict(id='split_1_1', direction='down', ratio=.25)],
                      panes=[pane('a', 0, 0, 60, 40), pane('b', 60, 0, 40, 10), pane('c', 60, 10, 40, 30)])
        tree = fleet.tui_geometry(layout, dict(a='t1', b='t2', c='t3'))
        self.assertEqual(tree, ('row', .6, 't1', ('column', .25, 't2', 't3')))
        space = dict(id='space', tabs=[self.tab('original', 't1', 't2', 't3')])
        groups = [('Group', ['t1', 't2', 't3'])]
        result = fleet.regroup_tabs(space, groups, [tree])
        a, right = result['tabs'][0]['root']['children']
        self.assertEqual(a['size']['weight'], .6)
        self.assertEqual((right['type'], right['size']['weight']), ('column', .4))
        self.assertEqual([n['size']['weight'] for n in right['children']], [.25, .75])
        self.assertEqual(fleet.regroup_tabs(result, groups, [tree]), result)
        with self.assertRaisesRegex(ValueError, 'unzoom'):
            fleet.tui_geometry(dict(layout, zoomed=True), {})

    def test_three_way_sync_decision(self):
        a, b, c = [[['name ' + key, 't1']] for key in 'abc']
        self.assertEqual(fleet.layout_choice(a, a, None), 'aligned')
        self.assertEqual(fleet.layout_choice(a, b, None), 'conflict')
        self.assertEqual(fleet.layout_choice(a, b, a), 'app to TUI')
        self.assertEqual(fleet.layout_choice(a, b, b), 'TUI to app')
        self.assertEqual(fleet.layout_choice(a, b, c), 'conflict')

    def test_numbered_viewers_follow_tui_only_if_existing_app_layout_is_unchanged(self):
        baseline = [['Build', 't1']]
        tui = [['Build', 't1'], ['Mac Platform Work', 't2']]
        self.assertEqual(fleet.layout_choice(tui, [['Build', 't1'], ['', 't2']], baseline), 'TUI to app')
        self.assertEqual(fleet.layout_choice(tui, [['Edited', 't1'], ['', 't2']], baseline), 'conflict')
        self.assertEqual(fleet.layout_choice(tui, [['Build', 't1'], ['', 't2']], None), 'conflict')

    def test_watcher_does_not_replay_app_state_over_an_immediate_tui_undo(self):
        from tempfile import TemporaryDirectory
        old, new = [['old', 't1']], [['new', 't1']]
        first = (new, old, {}, {}, [], {}, [], 'w1')
        undo = (old, new, {}, {}, [], {}, [], 'w1')
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'baseline.json'
            path.write_text(json.dumps(old))
            with patch.object(fleet, 'watch_snapshot', side_effect=[first] * 3 + [undo] * 3 + [KeyboardInterrupt]), \
                    patch.object(fleet, 'regroup_tabs'), patch.object(fleet, 'write_app_layout') as write, \
                    patch.object(fleet, 'apply_tui_layout') as reverse, patch.object(fleet.time, 'sleep'):
                with self.assertRaises(KeyboardInterrupt):
                    fleet.layout_watch_loop('test', False, str(path), False)
            self.assertEqual(write.call_count, 2)
            reverse.assert_not_called()
            self.assertEqual(json.loads(path.read_text()), old)

    def test_transfer_removes_only_the_adopted_tab(self):
        viewer = self.tab('viewer', 't2')
        keeper = self.tab('keeper', 't1')
        source = dict(id='source', tabs=[keeper, viewer])
        unrelated = dict(id='unrelated', tabs=[self.tab('other', 't3')])
        target = dict(id='target', tabs=[viewer])
        initial = dict(version=7, value=dict(spaces=[source, unrelated, dict(id='target', tabs=[])]))
        expected = dict(spaces=[dict(id='source', tabs=[keeper]), unrelated, target])
        with patch.object(fleet, 'layout_rpc', side_effect=[{}, dict(value=expected)]) as rpc:
            fleet.write_app_layout(initial, target, [('source', viewer)])
        rpc.assert_any_call('doc.set', name='herdr-app', version=7, value=expected)
        self.assertEqual(source['tabs'], [keeper, viewer])
