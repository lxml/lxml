import sys
import unittest

import lxml.html


class SelectTest(unittest.TestCase):
    @staticmethod
    def _evaluate_select(options, multiple=False):
        options = ''.join('<option' + (' selected="selected"' if selected else '') + '>' + option + '</option>'
                          for option, selected in options)
        string = '<title>test</title><form><select%s>%s</select></form>' % \
                 (' multiple="multiple"' if multiple else '', options)
        return lxml.html.fromstring(string).find('.//select').value

    def test_single_select_value_no_options(self):
        self.assertEqual(
            self._evaluate_select([]),
            None)

    def test_single_select_value_no_selected_option(self):
        # If no option is selected, the HTML5 specification requires the first option to get selected.
        self.assertEqual(
            self._evaluate_select([('a', False), ('b', False)]),
            'a')

    def test_single_select_value_multiple_selected_options(self):
        # If multiple options are selected, the proposed HTML 5.1 specification
        # requires all but the last selected options to get deselected.
        self.assertEqual(
            self._evaluate_select([('a', True), ('b', True)]),
            'b')

    def test_multiple_select_value_no_selected_option(self):
        self.assertEqual(
            self._evaluate_select([('a', False), ('b', False)], multiple=True),
            set())

    def test_multiple_select_value_multiple_selected_options(self):
        self.assertEqual(
            self._evaluate_select([('a', True), ('b', True)], multiple=True),
            {'a', 'b'})

    def test_multiple_select_invalid_value_keeps_selection(self):
        form = lxml.html.fromstring(
            '<form><select name="s" multiple>'
            '<option value="a" selected>a</option>'
            '<option value="b">b</option></select></form>').forms[0]
        select = form.inputs['s']
        with self.assertRaises(ValueError):
            select.value = ['b', 'bogus']
        self.assertEqual(set(select.value), {'a'})

    def test_checkbox_group_invalid_value_keeps_selection(self):
        form = lxml.html.fromstring(
            '<form>'
            '<input type="checkbox" name="c" value="a" checked>'
            '<input type="checkbox" name="c" value="b">'
            '</form>').forms[0]
        group = form.inputs['c']
        with self.assertRaises(ValueError):
            group.value = None
        self.assertEqual(set(group.value), {'a'})
        with self.assertRaises(KeyError):
            group.value = ['b', 'bogus']
        self.assertEqual(set(group.value), {'a'})


def test_suite():
    loader = unittest.TestLoader()
    return loader.loadTestsFromModule(sys.modules[__name__])
