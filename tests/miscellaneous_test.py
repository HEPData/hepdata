#
# This file is part of HEPData.
# Copyright (C) 2015 CERN.
#
# HEPData is free software; you can redistribute it
# and/or modify it under the terms of the GNU General Public License as
# published by the Free Software Foundation; either version 2 of the
# License, or (at your option) any later version.
#
# HEPData is distributed in the hope that it will be
# useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with HEPData; if not, write to the
# Free Software Foundation, Inc., 59 Temple Place, Suite 330, Boston,
# MA 02111-1307, USA.
#
# In applying this license, CERN does not
# waive the privileges and immunities granted to it by virtue of its status
# as an Intergovernmental Organization or submit itself to any jurisdiction.

"""HEPData utils test cases."""
import os

from hepdata.modules.submission.models import DataResource
from hepdata.utils.file_extractor import extract, get_file_in_directory
from hepdata.utils.miscellaneous import sanitize_html, splitter, generate_resource_url


def test_utils():
    docs = [{'id': 1, 'type': 'publication'},
            {'related_publication': 1, 'id': 2, 'type': 'data_table'},
            {'related_publication': 1, 'id': 3, 'type': 'data_table'},
            {'related_publication': 1, 'id': 4, 'type': 'data_table'},
            {'related_publication': 1, 'id': 5, 'type': 'data_table'},
            {'related_publication': 1, 'id': 6, 'type': 'data_table'},
            {'related_publication': 1, 'id': 7, 'type': 'data_table'},
            {'related_publication': 1, 'id': 8, 'type': 'data_table'}]
    datatables, publications = splitter(docs, lambda d: 'related_publication' in d)

    assert (publications[0]['id'] == 1)
    assert (publications[0]['type'] == 'publication')
    assert (datatables[0]['type'] == 'data_table')


def test_file_extractor(app):
    with app.app_context():
        base_dir = os.path.dirname(os.path.realpath(__file__))
        test_data_directory = os.path.join(base_dir, 'test_data')

        files = [{'file': '1396331.zip', 'extract_as': '1396331'},
                 {'file': '1396331.tar', 'extract_as': '1396331-tar'},
                 {'file': '1396331.tar.gz', 'extract_as': '1396331-targz'}]

        for file in files:
            extract_dir = os.path.join(app.config['CFG_TMPDIR'], file['extract_as'])
            extract(os.path.join(test_data_directory, file['file']), extract_dir)

            assert(os.path.exists(extract_dir))

            file = get_file_in_directory(extract_dir, 'yaml')
            assert (file is not None)


def test_sanitize_html(app):
    with app.app_context():
        test_cases = [
            ("<b>Here is some bold text</b> and <script>here is a dodgy script</script>",
             "<b>Here is some bold text</b> and &lt;script&gt;here is a dodgy script&lt;/script&gt;"),
            ("<i>Dphi</i> correlation functions for 0.15<pT<4 GEV/c and 4<p_T^trig<6 GEV/c.",
             "<i>Dphi</i> correlation functions for 0.15&lt;pT&lt;4 GEV/c and 4&lt;p_T^trig&lt;6 GEV/c."),
            ("Dphi correlation functions for 2 < pT < 4  GEV/c and 4 < p_T^trig < 6 GEV/c",
             "Dphi correlation functions for 2 &lt; pT &lt; 4  GEV/c and 4 &lt; p_T^trig &lt; 6 GEV/c"),
            ("Dphi correlation functions for pT<0.15 GEV/c",
             "Dphi correlation functions for pT&lt;0.15 GEV/c"),
            ("Dphi correlation functions for pT>4 GEV/c",
             "Dphi correlation functions for pT&gt;4 GEV/c"),
            ("Variation of Tkin with <β> for different energies and centralities.",
             "Variation of Tkin with &lt;β&gt; for different energies and centralities."),
            ("""- - - - - - - - Overview of HEPData Record - - - - - - - - <br/><br/>
<b>Background Fit results:</b> <ul> <li><a href=\"89413?version=1&table=Backgroundfit1\">CRs</a>
<li><a href=\"89413?version=1&table=Backgroundfit2\">VRs</a> <li><a href=\"89413?version=1&table=Backgroundfit5\">inclusive
DF-0J SRs</a> <li><a href=\"89413?version=1&table=Backgroundfit6\">inclusive DF-1J
SRs</a> <li><a href=\"89413?version=1&table=Backgroundfit3\">inclusive SF-0J SRs</a>
<li><a href=\"89413?version=1&table=Backgroundfit4\">inclusive SF-1J SRs</a> </ul>""",
              """- - - - - - - - Overview of HEPData Record - - - - - - - - <br><br>
<b>Background Fit results:</b> <ul> <li><a href=\"89413?version=1&amp;table=Backgroundfit1\">CRs</a>
</li><li><a href=\"89413?version=1&amp;table=Backgroundfit2\">VRs</a> </li><li><a href=\"89413?version=1&amp;table=Backgroundfit5\">inclusive
DF-0J SRs</a> </li><li><a href=\"89413?version=1&amp;table=Backgroundfit6\">inclusive DF-1J
SRs</a> </li><li><a href=\"89413?version=1&amp;table=Backgroundfit3\">inclusive SF-0J SRs</a>
</li><li><a href=\"89413?version=1&amp;table=Backgroundfit4\">inclusive SF-1J SRs</a> </li></ul>"""),
            ("Mean <pT> versus multiplicity", "Mean &lt;pT&gt; versus multiplicity"),
            ("Text <!-- note -->after", "Text after"),
            ("<img src=x onerror=alert(1)>", "&lt;img src=x onerror=alert(1)&gt;"),
            ("<a href=\"javascript:alert(1)\">x</a>", "<a>x</a>"),
            ("<p onclick=\"x()\">para</p>", "<p>para</p>"),
            ("Bins of <p-value> and <b^2>", "Bins of &lt;p-value&gt; and &lt;b^2&gt;"),
            ("<p title=\"x\" lang=\"en\">text</p>", "<p>text</p>"),
            ("Results for 2<b", "Results for 2&lt;b"),
            (None, None)
        ]

        # Test default params
        for original, sanitized in test_cases:
            assert(sanitize_html(original) == sanitized)

        # Test other params
        assert(sanitize_html(test_cases[0][0], strip=True)
               == "<b>Here is some bold text</b> and here is a dodgy script")
        assert(sanitize_html(test_cases[0][0], tags={"script", "b"})
               == test_cases[0][0])
        assert(sanitize_html(test_cases[0][0], tags={"i"})
               == "&lt;b&gt;Here is some bold text&lt;/b&gt; and &lt;script&gt;here is a dodgy script&lt;/script&gt;")
        assert(sanitize_html("<a href=\"89413?version=1&amp;table=Backgroundfit3\">inclusive SF-0J SRs</a>",
                             attributes=["title"])
               == "<a>inclusive SF-0J SRs</a>")
        assert(sanitize_html("<p title=\"x\" lang=\"en\">text</p>", attributes=[])
               == "<p>text</p>")
        assert(sanitize_html("<abbr title=\"t\" lang=\"en\">x</abbr>", attributes={"*": ["lang"]})
               == "<abbr lang=\"en\">x</abbr>")
        assert(sanitize_html("Results for 2<b", strip=True) == "Results for 2&lt;b")
        assert(sanitize_html("x <//> y", strip=True) == "x &lt;//&gt; y")
        assert(sanitize_html(test_cases[1][0], tags={}, strip=True)
               == "Dphi correlation functions for 0.15&lt;pT&lt;4 GEV/c and 4&lt;p_T^trig&lt;6 GEV/c.")


def test_generate_resource_url(app):
    """
        Tests the function that handles the resource URL generation
        for DataResource

        Determines whether an url requires a link to HEPData to be generated,
        or just to pass back the location
    """
    site_url = app.config.get('SITE_URL', 'https://www.hepdata.net')
    test_data = [
        {  # Testing a normal web URL
            "input_string": "https://www.google.co.uk",
            "output_string": "https://www.google.co.uk"
        },
        {  # String contents should not matter as it is not an external source.
            "input_string": "TestString",
            # We set the resource ID to 1 in the test
            "output_string": f"{site_url}/record/resource/1?landing_page=true"
        }
    ]

    for test in test_data:
        # Create test DataResource object and set test variables
        test_resource = DataResource()
        test_resource.file_location = test["input_string"]
        # ID used to generate HEPData url
        test_resource.id = 1
        # Execute and compare output string
        result = generate_resource_url(test_resource)
        assert result == test["output_string"]
