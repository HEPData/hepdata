#
# This file is part of HEPData.
# Copyright (C) 2021 CERN.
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

"""Tests for the converter service health check used by E2E record checks."""

from unittest.mock import Mock, patch

import pytest
import requests
from flask import Flask

from hepdata.config import CFG_CONVERTER_URL
from tests.e2e import test_records


@pytest.fixture
def converter_app():
    return Flask(__name__)


@pytest.mark.parametrize(
    ('configured_url', 'expected_url'),
    [
        ('http://converter.test/', 'http://converter.test/ping'),
        (None, f'{CFG_CONVERTER_URL.rstrip("/")}/ping'),
    ]
)
def test_converter_health_uses_effective_url(converter_app, configured_url, expected_url):
    if configured_url is not None:
        converter_app.config['CFG_CONVERTER_URL'] = configured_url

    response = Mock(status_code=200, text='OK')
    with converter_app.app_context(), patch(
            'tests.e2e.test_records.requests.get', return_value=response) as get:
        test_records._check_converter_health()

    get.assert_called_once_with(expected_url, timeout=5)


@pytest.mark.parametrize(
    ('status_code', 'body', 'message'),
    [
        (503, 'OK', 'expected status 200'),
        (200, 'Not OK', 'expected response body'),
    ]
)
def test_converter_health_rejects_unhealthy_response(
        converter_app, status_code, body, message):
    response = Mock(status_code=status_code, text=body)
    with converter_app.app_context(), patch(
            'tests.e2e.test_records.requests.get', return_value=response):
        with pytest.raises(AssertionError, match=message):
            test_records._check_converter_health()


@pytest.mark.parametrize(
    'error',
    [requests.ConnectionError('connection refused'), requests.Timeout('timed out')]
)
def test_converter_health_reports_request_errors(converter_app, error):
    with converter_app.app_context(), patch(
            'tests.e2e.test_records.requests.get', side_effect=error):
        with pytest.raises(AssertionError, match='Converter service health check failed'):
            test_records._check_converter_health()


def test_common_record_check_fails_before_browser_interaction(converter_app):
    browser = Mock()
    response = Mock(status_code=503, text='Unavailable')
    with converter_app.app_context(), patch(
            'tests.e2e.test_records.requests.get', return_value=response):
        with pytest.raises(AssertionError, match='expected status 200'):
            test_records._check_record_common(browser)

    browser.find_element.assert_not_called()