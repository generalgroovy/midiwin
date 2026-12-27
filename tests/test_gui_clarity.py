import unittest
from unittest.mock import Mock, patch
from midiwin.gui import MidiWinGui


class ClarityTests(unittest.TestCase):
    def view(self):
        view = MidiWinGui.__new__(MidiWinGui)
        view.profile_check = "unchecked"
        view.detection = "Devices not checked"
        view.next_button = Mock()
        view.next_hint = Mock()
        view.run_once = Mock()
        return view

    def test_next_step_tracks_checked_profile_and_detection_without_starting_actions(self):
        view = self.view()
        view.take_next_step()
        view.run_once.assert_called_once_with(["--validate-config"])
        view.profile_check = "valid"
        view.take_next_step()
        view.run_once.assert_called_with(["--list-devices"])
        view.detection = "Device check complete"
        view.start_process = Mock()
        view.take_next_step()
        view.start_process.assert_called_once_with(["--monitor"])

    def test_checking_and_failure_have_recoverable_next_action(self):
        view = self.view()
        view.profile_check = "checking"
        view.refresh_next_action()
        self.assertEqual(view.next_button.configure.call_args.kwargs["state"], "disabled")
        view.profile_check = "failed"
        view.refresh_next_action()
        self.assertEqual(view.next_button.configure.call_args.kwargs["state"], "normal")
        self.assertIn("fix the file", view.next_hint.set.call_args.args[0])

    def test_late_profile_check_cannot_replace_latest_result_or_runtime_status(self):
        view = self.view()
        view.command_serial = view.validation_serial = 3
        view.detection_serial = 0
        view.status = Mock()
        view._append = Mock()
        view.session_status = Mock()
        view._handle_output(("command", 3, ["--validate-config"], 1, "Invalid"))
        view._handle_output(("command", 2, ["--validate-config"], 0, "Valid"))
        self.assertEqual(view.profile_check, "failed")
        view.session_status.set.assert_not_called()

    def test_clear_filters_resets_query_and_state_then_focuses_search(self):
        view = self.view()
        view.mapping_query = Mock()
        view.mapping_state = Mock()
        view.mapping_search = Mock()
        view.clear_mapping_filters()
        view.mapping_query.set.assert_called_once_with("")
        view.mapping_state.set.assert_called_once_with("All")
        view.mapping_search.focus_set.assert_called_once()

    def test_find_opens_mappings_and_selects_existing_query(self):
        view = self.view()
        view.show_tab = Mock()
        view.mapping_search = Mock()
        self.assertEqual(view.find_mapping(Mock()), "break")
        view.show_tab.assert_called_once_with("mappings")
        view.mapping_search.selection_range.assert_called_once_with(0, "end")

    def test_browse_focuses_first_visible_profile_id_without_inspection(self):
        view = self.view()
        view.tree = Mock()
        view.tree.selection.return_value = ()
        view.tree.get_children.return_value = ("7", "10")
        view.inspect_mapping = Mock()
        self.assertEqual(view.focus_mapping_result(), "break")
        view.tree.selection_set.assert_called_once_with("7")
        view.tree.focus.assert_called_once_with("7")
        view.tree.see.assert_called_once_with("7")
        view.tree.focus_set.assert_called_once()
        view.inspect_mapping.assert_not_called()

    def test_enter_uses_existing_selection_and_leaves_empty_search_alone(self):
        view = self.view()
        view.tree = Mock()
        view.tree.selection.return_value = ("10",)
        view.tree.get_children.return_value = ("7", "10")
        view.inspect_mapping = Mock()
        view.focus_mapping_result(inspect=True)
        view.tree.selection_set.assert_called_once_with("10")
        view.tree.selection.return_value = ()
        view.tree.get_children.return_value = ()
        view.focus_mapping_result(inspect=True)
        view.inspect_mapping.assert_called_once()
        view.tree.focus_set.assert_called_once()
