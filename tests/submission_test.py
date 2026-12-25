# -*- coding: utf-8 -*-
#
# This file is part of HEPData.
# Copyright (C) 2016 CERN.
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

import io
import json
import logging
import os
import random
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from time import sleep
from unittest.mock import call, patch, MagicMock
from sqlalchemy.exc import NoResultFound

from invenio_accounts.models import User
from invenio_db import db
import pytest

from hepdata.ext.opensearch.api import get_records_matching_field
from hepdata.modules.permissions.models import SubmissionParticipant
from hepdata.modules.records.api import (
    create_new_version,
    format_submission,
    get_record_data_list,
    get_related_datasubmissions,
    get_related_hepsubmissions,
    get_related_to_this_datasubmissions,
    get_related_to_this_hepsubmissions,
    get_table_data_list,
    process_saved_file
)
from hepdata.modules.records.utils.common import infer_file_type, contains_accepted_url, allowed_file, record_exists, \
    get_record_contents, is_analysis, get_record_by_id
from hepdata.modules.records.utils.data_files import get_data_path_for_record
from hepdata.modules.records.utils.submission import process_submission_directory, do_finalise, unload_submission, \
    cleanup_data_related_recid, cleanup_submission, archive_existing_review_messages, remove_submission, \
    check_file_locations
from hepdata.modules.submission.api import get_latest_hepsubmission, get_submission_participants_for_record, \
    get_or_create_submission_observer, delete_submission_observer
from hepdata.modules.submission.models import DataSubmission, HEPSubmission, RelatedRecid, RecordVersionCommitMessage, \
    SubmissionObserver, DataReview, Message, ReviewConversationArchive
from hepdata.modules.submission.views import process_submission_payload
from hepdata.config import CFG_SUPPORTED_FORMATS, HEPDATA_DOI_PREFIX
from tests.conftest import create_test_record, create_blank_test_record


def test_submission_endpoint(app, client):
    submission = process_submission_payload(title="Test Submission", submitter_id=1,
                                            reviewer={'name': 'Reviewer', 'email': 'reviewer@hepdata.net'},
                                            uploader={'name': 'Uploader', 'email': 'uploader@hepdata.net'},
                                            send_upload_email=False)

    assert (submission is not None)


def test_allowed_file():
    assert (allowed_file('test.zip'))
    assert (allowed_file('test.tar'))
    assert (allowed_file('test.tar.gz'))
    assert (not allowed_file('test.pdf'))


def test_url_pattern():
    test_urls = [
        {"url": "http://rivet.hepforge.org/analyses/ATLAS_2012_I1203852",
         "exp_result": "rivet"},
        {"url": "https://bitbucket.org/eamonnmag/automacron-evaluation",
         "exp_result": "bitbucket"},
        {"url": "http://sourceforge.net/projects/isacommons/",
         "exp_result": "sourceforge"},
        {"url": "http://zenodo.net/record/11085", "exp_result": "zenodo"},
        {"url": "https://github.com/HEPData/hepdata",
         "exp_result": "github"}
    ]

    for url_group in test_urls:
        contained, url_type = contains_accepted_url(url_group["url"])
        assert (url_group["exp_result"] == url_type)


@pytest.mark.parametrize("analyses_type,description,type,expected",
    [
        ("SimpleAnalysis", "SimpleAnalysis code snippet", None, True),
        ("SimpleAnalysis", "ComplicatedAnalysis code snippet", None, False),
        ("SimpleAnalysis", "Code snippet", "SimpleAnalysis", True),
        ("SimpleAnalysis", "Code snippet", "ComplicatedAnalysis", False),
    ]
)
def test_is_analysis(analyses_type, description, type, expected):
    assert is_analysis(analyses_type, description, type) == expected


@pytest.mark.parametrize("filename,description,type,expected",
    [
        ("somesortofresource", "", None, "resource"),
        ("https://github.com/HEPData/hepdata", "", None, "github"),
        ("test.py", "", None, "Python"),
        ("test.cpp", "", None, "C++"),
        ("test.c", "", None, "C"),
        ("test.sh", "", None, "Bash Shell"),
        ("test.root", "", None, "ROOT"),
        ("test.docx", "", None, "docx"),
        ("test", "", None, "resource"),
        ("pyhf.tgz", "File containing likelihoods", None, "tgz"),
        ("test.zip", "Some sort of file", "HistFactory", "HistFactory"),
        ("test.zip", "Some sort of file", "HS3", "HS3"),
        ("snippet.cxx", "SimpleAnalysis code snippet", None, "SimpleAnalysis"),
        ("snippet.cxx", "Code snippet", "SimpleAnalysis", "SimpleAnalysis"),
        ("snippet.cxx", "ProSelecta analysis", "ProSelecta", "ProSelecta")
    ]
)
def test_infer_file_type(filename, description, type, expected):
    assert infer_file_type(filename, description, type) == expected


def test_get_submission_participants(app, load_default_data, identifiers):
    hepsubmission = get_latest_hepsubmission(inspire_id=identifiers[0]["inspire_id"])

    # Should initially be 1 participant, imported from the submission yaml doc
    participants = get_submission_participants_for_record(hepsubmission.publication_recid)
    assert len(participants) == 1
    assert participants[0].publication_recid == hepsubmission.publication_recid
    assert participants[0].email is None
    assert participants[0].user_account is None
    assert participants[0].full_name == "Stephen Webster"
    assert participants[0].status == "reserve"
    assert participants[0].role == "Encoded"

    # Add a participant
    new_participant = SubmissionParticipant(
        publication_recid=hepsubmission.publication_recid,
        email="test@hepdata.net",
        full_name="Test User",
        status="primary",
        role="uploader"
    )
    db.session.add(new_participant)
    db.session.commit()

    # Get participants again
    participants = get_submission_participants_for_record(hepsubmission.publication_recid)
    assert len(participants) == 2
    assert participants[0].publication_recid == hepsubmission.publication_recid
    assert participants[0].email is None
    assert participants[0].user_account is None
    assert participants[0].full_name == "Stephen Webster"
    assert participants[0].status == "reserve"
    assert participants[0].role == "Encoded"
    assert participants[1].publication_recid == hepsubmission.publication_recid
    assert participants[1].email == "test@hepdata.net"
    assert participants[1].user_account is None
    assert participants[1].full_name == "Test User"
    assert participants[1].status == "primary"
    assert participants[1].role == "uploader"

    # Get participants with additional filter
    participants = get_submission_participants_for_record(
        hepsubmission.publication_recid, status="primary")
    assert len(participants) == 1
    assert participants[0].publication_recid == hepsubmission.publication_recid
    assert participants[0].email == "test@hepdata.net"
    assert participants[0].user_account is None
    assert participants[0].full_name == "Test User"
    assert participants[0].status == "primary"
    assert participants[0].role == "uploader"

    # Get participants with multiple roles
    participants = get_submission_participants_for_record(
        hepsubmission.publication_recid, roles=['uploader', 'Encoded'])
    assert len(participants) == 2
    participants = get_submission_participants_for_record(
        hepsubmission.publication_recid, roles=['uploader'])
    assert len(participants) == 1
    assert participants[0].full_name == "Test User"
    participants = get_submission_participants_for_record(
        hepsubmission.publication_recid, roles=['reviewer'])
    assert len(participants) == 0


def test_create_submission(app, admin_idx):
    """
    Test the whole submission pipeline in loading a file, ensuring the HEPSubmission object is created,
    all the files have been added, and the record has been indexed.
    :return:
    """
    with app.app_context():

        admin_idx.recreate_index()

        # test submission part works

        record = {'inspire_id': '19999999',
                  'title': 'HEPData Testing 1',
                  'reviewer': {'name': 'Testy McTester', 'email': 'test@test.com'},
                  'uploader': {'name': 'Testy McTester', 'email': 'test@test.com'},
                  'message': 'This is ready',
                  'user_id': 1}

        hepdata_submission = process_submission_payload(**record)

        assert (hepdata_submission.version == 1)
        assert (hepdata_submission.overall_status == 'todo')

        # test upload works
        base_dir = os.path.dirname(os.path.realpath(__file__))

        test_directory = os.path.join(base_dir, 'test_data/test_submission')
        time_stamp = str(int(round(time.time())))
        directory = get_data_path_for_record(hepdata_submission.publication_recid, time_stamp)
        shutil.copytree(test_directory, directory)
        assert(os.path.exists(directory))

        process_submission_directory(directory, os.path.join(directory, 'submission.yaml'),
                                     hepdata_submission.publication_recid)

        admin_idx_results = admin_idx.search(term=hepdata_submission.publication_recid, fields=['recid'])
        assert(admin_idx_results is not None)

        data_submissions = DataSubmission.query.filter_by(
            publication_recid=hepdata_submission.publication_recid).count()
        assert (data_submissions == 8)
        assert (len(hepdata_submission.resources) == 4)
        participants = get_submission_participants_for_record(hepdata_submission.publication_recid)
        assert (len(participants) == 4)

        do_finalise(hepdata_submission.publication_recid, force_finalise=True, convert=False)

        assert (record_exists(inspire_id=record['inspire_id']))

        # Test record and data submissions are in index...
        index_records = get_records_matching_field('inspire_id', record['inspire_id'], doc_type='publication')
        assert (len(index_records['hits']['hits']) == 1)
        data_index_records = get_records_matching_field('inspire_id', record['inspire_id'], doc_type='datatable')
        assert (len(data_index_records['hits']['hits']) == 8)

        publication_record = get_record_contents(hepdata_submission.publication_recid)

        assert (publication_record is not None)

        ctx = format_submission(hepdata_submission.publication_recid, publication_record, hepdata_submission.version, 1,
                                hepdata_submission)

        assert(ctx is not None)

        assert(ctx['version'] == 1)
        assert (ctx['recid'] == hepdata_submission.publication_recid)

        # Create a new version of the submission
        create_new_version(hepdata_submission.publication_recid, None)
        hepdata_submission_v2 = get_latest_hepsubmission(inspire_id='19999999')
        assert(hepdata_submission_v2.version == 2)
        assert(hepdata_submission_v2.overall_status == 'todo')

        # Upload the same data (so table names are the same)
        time_stamp2 = str(int(round(time.time())+1)) # add 1 to make sure it's a different timestamp
        directory2 = get_data_path_for_record(hepdata_submission_v2.publication_recid, time_stamp2)
        shutil.copytree(test_directory, directory2)
        assert(os.path.exists(directory2))

        errors = process_submission_directory(directory2, os.path.join(directory2, 'submission.yaml'),
                                     hepdata_submission_v2.publication_recid)
        data_submissions = DataSubmission.query.filter_by(
            publication_recid=hepdata_submission.publication_recid).all()
        assert (len(data_submissions) == 16)
        assert (len(hepdata_submission_v2.resources) == 4)

        do_finalise(hepdata_submission_v2.publication_recid, force_finalise=True, convert=False)

        # Associated recids should be unique across both versions
        associated_recids = [d.associated_recid for d in data_submissions]
        # Set size should be the same as list length if values are unique
        assert (len(set(associated_recids)) == len(associated_recids))

        # Index should contain the latest data
        index_records = get_records_matching_field('inspire_id', record['inspire_id'], doc_type='publication')
        assert (len(index_records['hits']['hits']) == 1)
        data_index_records = get_records_matching_field('inspire_id', record['inspire_id'], doc_type='datatable')
        assert (len(data_index_records['hits']['hits']) == 8)
        data_index_recids = [x['_source']['recid'] for x in data_index_records['hits']['hits']]

        data_submission_v2_recids = [d.associated_recid for d in data_submissions if d.version == 2]
        assert set(data_index_recids) == set(data_submission_v2_recids)

        # remove the submission and test that all is remove
        # First unload latest (v2) submission
        unload_submission(hepdata_submission_v2.publication_recid, version=2)
        hepdata_submission = get_latest_hepsubmission(inspire_id='19999999')
        assert (hepdata_submission.version == 1)

        # Now unload v1
        archive_entry = ReviewConversationArchive(
            publication_recid=hepdata_submission.publication_recid,
            conversation={"Archived Table": [{"message": "Archived review", "user": "test@test.com",
                                              "post_time": "2026-01-01 00:00:00"}]}
        )
        db.session.add(archive_entry)
        db.session.commit()
        unload_submission(hepdata_submission.publication_recid)

        assert (not record_exists(inspire_id=record['inspire_id']))

        data_submissions = DataSubmission.query.filter_by(
            publication_recid=hepdata_submission.publication_recid).count()

        assert (data_submissions == 0)

        participant_count = SubmissionParticipant.query.filter_by(
            publication_recid=hepdata_submission.publication_recid).count()
        assert(participant_count == 0)

        sleep(2)

        admin_idx_results = admin_idx.search(term=hepdata_submission.publication_recid, fields=['recid'])
        assert (len(admin_idx_results) == 0)

        # Check file dir has been deleted
        assert(not os.path.exists(directory))

        archived_conversations = ReviewConversationArchive.query.filter_by(
            publication_recid=hepdata_submission.publication_recid
        ).count()
        assert archived_conversations == 0


def test_archive_existing_review_messages(app):
    test_recid = 9999
    test_message = 'version 1 archived message'
    submission = HEPSubmission(publication_recid=test_recid,
                                    overall_status='todo',
                                    inspire_id=12345,
                                    version=1)
    test_data_submission = DataSubmission(
        publication_recid=submission.publication_recid,
        name='Table 1',
        description='Version 1 table',
        version=1,
    )
    db.session.add_all([submission, test_data_submission])
    db.session.commit()

    test_review = DataReview(
        publication_recid=submission.publication_recid,
        data_recid=test_data_submission.id,
        version=1
    )
    # Add a message into the data review object
    user = User.query.first()
    test_review.messages.append(Message(user=user.id, message=test_message))
    db.session.add(test_review)
    db.session.commit()

    bad_id_result = archive_existing_review_messages(12345, 1)
    assert bad_id_result is None

    bad_version = archive_existing_review_messages(test_recid, 2)
    assert bad_version is None

    get_all_reviews = (
        lambda: DataReview.query.filter_by(
            publication_recid=test_recid, version=1
        ).order_by(DataReview.id.asc()).all()
    )

    all_reviews = get_all_reviews()
    assert len(all_reviews) == 1
    assert all_reviews[0].messages[0].message == test_message

    archive_existing_review_messages(test_recid, 1)

    all_reviews = get_all_reviews()
    assert len(all_reviews) == 1
    assert all_reviews[0].messages[0].message == test_message

    cleanup_submission(test_recid, 1, [])

    all_reviews = get_all_reviews()
    assert len(all_reviews) == 0

    archived_reviews = ReviewConversationArchive.query.filter_by(
        publication_recid=test_recid,
        version=1
    ).all()

    assert len(archived_reviews) == 1
    assert archived_reviews[0].conversation['Table 1'][0]['message'] == test_message


def test_archive_existing_review_messages_versioning(app, client):
    """
        Tests archiving of existing review messages, and versioning/removal functionality.
        archival of the error message objects.
    """
    # Create the user/submission, and submit.
    user = User.query.first()
    submission = process_submission_payload(
        title="Versioned review test",
        submitter_id=1,
        reviewer={'name': 'Reviewer', 'email': 'reviewer@hepdata.net'},
        uploader={'name': 'Uploader', 'email': 'uploader@hepdata.net'},
        send_upload_email=False
    )
    db.session.add(submission)
    db.session.commit()

    zip_path = Path("tests/test_data/TestHEPSubmission.zip")
    zip_bytes = zip_path.read_bytes()

    def reupload_file(client, recid):
        # Disable auth redirect for this request and exercise the real payload path.
        prev_login_disabled = app.config.get("LOGIN_DISABLED", False)
        app.config["LOGIN_DISABLED"] = True

        try:
            with patch("hepdata.modules.records.views.has_upload_permissions", return_value=True), \
                patch("hepdata.modules.records.api.process_saved_file.delay"):
                response = client.post(
                    f"/record/{recid}/consume",
                    data={"hep_archive": (io.BytesIO(zip_bytes), "TestHEPSubmission.zip")},
                    content_type="multipart/form-data",
                )
                return response
        finally:
            app.config["LOGIN_DISABLED"] = prev_login_disabled

    # Create and submit the datasubmission object
    v1_data_submission = DataSubmission(
        publication_recid=submission.publication_recid,
        name='Table 1',
        description='Version 1 table',
        version=1,
    )
    db.session.add(v1_data_submission)
    db.session.commit()

    # Also create a data review now
    v1_review = DataReview(
        publication_recid=submission.publication_recid,
        data_recid=v1_data_submission.id,
        version=1,
    )
    # Add a message into the data review object
    v1_review.messages.append(Message(user=user.id, message='version 1 archived message 1'))
    db.session.add(v1_review)
    db.session.commit()

    # Reusable query to get all conversations for a publication
    archived_conversations = (
        lambda: ReviewConversationArchive.query.filter_by(
            publication_recid=submission.publication_recid
        ).order_by(ReviewConversationArchive.id.asc()).all()
    )

    archive = archived_conversations()
    assert len(archive) == 0

    # Trigger reupload to archive files
    response = reupload_file(client, submission.publication_recid)
    assert response.status_code == 200

    archive = archived_conversations()
    assert len(archive) == 1
    assert archive[0].version == 1
    assert v1_data_submission.name in archive[0].conversation
    assert archive[0].conversation[v1_data_submission.name][0]["message"] == 'version 1 archived message 1'

    # Create new data and review object
    v1_data_submission_2 = DataSubmission(
        publication_recid=submission.publication_recid,
        name='Table 1',
        description='Version 1 table',
        version=1,
    )
    db.session.add(v1_data_submission_2)
    db.session.commit()

    v1_review_2 = DataReview(
        publication_recid=submission.publication_recid,
        data_recid=v1_data_submission_2.id,
        version=1,
    )
    v1_review_2.messages.append(Message(user=user.id, message='version 1 archived message 2'))
    db.session.add(v1_review_2)

    # Update the submission status to finished so a new version with archive can be created
    v1_submission = HEPSubmission.query.filter_by(publication_recid=submission.publication_recid, version=1).one()
    v1_submission.overall_status = 'finished'

    db.session.add(v1_submission)
    db.session.commit()

    # Create new version to archive the conversation
    create_new_version(submission.publication_recid, user, notify_uploader=False)

    """ Ensure that there are now two objects, with the correct text for both
            archived conversation versions
    """
    archive = archived_conversations()
    assert len(archive) == 2
    assert archive[0].version == 1
    assert archive[1].version == 1
    assert v1_data_submission.name in archive[0].conversation
    assert v1_data_submission_2.name in archive[1].conversation

    archive_messages = {
        message['message']
        for archived in archive
        for message in archived.conversation[v1_data_submission.name]
    }
    assert 'version 1 archived message 1' in archive_messages
    assert 'version 1 archived message 2' in archive_messages

    # Add a new message on the latest version, then trigger another archive.
    v2_data_submission = DataSubmission(
        publication_recid=submission.publication_recid,
        name='Table 1',
        description='Version 2 table',
        version=2,
    )
    db.session.add(v2_data_submission)
    db.session.commit()

    v2_review_1 = DataReview(
        publication_recid=submission.publication_recid,
        data_recid=v2_data_submission.id,
        version=2,
    )
    v2_review_1.messages.append(Message(user=user.id, message='version 2 archived message 1'))
    db.session.add(v2_review_1)

    v2_submission = HEPSubmission.query.filter_by(publication_recid=submission.publication_recid, version=2).one()
    v2_submission.overall_status = 'finished'
    db.session.add(v2_submission)
    db.session.commit()

    create_new_version(submission.publication_recid, user, notify_uploader=False)

    archive = archived_conversations()
    assert len(archive) == 3
    assert archive[2].version == 2
    assert v2_data_submission.name in archive[2].conversation
    assert archive[2].conversation[v2_data_submission.name][0]["message"] == 'version 2 archived message 1'

    # Now remove version 3
    remove_submission(submission.publication_recid, 3)

    archive = archived_conversations()
    assert len(archive) == 3

    # Now remove version 2
    remove_submission(submission.publication_recid, 2)

    # Ensure that only version 1 exists within the archive
    archive = archived_conversations()
    assert len(archive) == 2
    assert archive[0].version == 1
    assert archive[1].version == 1

    archive_messages = {
        message['message']
        for archived in archive
        for message in archived.conversation[v1_data_submission.name]
    }
    assert 'version 1 archived message 1' in archive_messages
    assert 'version 1 archived message 2' in archive_messages

    # Remove the entire submission and ensure that no archives exist at all
    remove_submission(submission.publication_recid)

    assert len(archived_conversations()) == 0


def test_related_records(app, admin_idx):
    """
    Test uploading of submission directories with values
    for related record IDs and data table entries with related
    doi entries.
    Checks submissions are correctly inserted, and linking
    occurs.
    :return:
    """
    with app.app_context():
        admin_idx.recreate_index()
        # The directories containing the test data
        test_dir = "test_data/related_submission_test/"
        # First two are valid, and relate to each other
        # 3 has invalid record entry (a string), 4 has invalid data DOI string (doesn't match regex)
        test_data = [
            {"dir": "related_submission_1",
                "related": 2,
                "record_title": "Title 1",
                "expected_title": "Title 2",
                "expected_version": 1},
            {"dir": "related_submission_2",
                "related": 1,
                "record_title": "Title 2",
                "expected_title": "Title 1",
                "expected_version": 1},
            {"dir": "related_submission_3", "related": None, "record_title": "Title 3"},
            {"dir": "related_submission_4", "related": None, "record_title": "Title 4"}
        ]
        # Dummy record data
        # The title will be set later based on test_data values
        record = {'title': None,
                  'reviewer': {'name': 'Testy McTester', 'email': 'test@test.com'},
                  'uploader': {'name': 'Testy McTester', 'email': 'test@test.com'},
                  'message': 'This is ready',
                  'user_id': 1}
        base_dir = os.path.dirname(os.path.realpath(__file__))

        # Begin submission of test submissions
        for data in test_data:
            # Set up a new test submission
            record['title'] = data['record_title']
            data['sub'] = process_submission_payload(**record)
            test_sub = data['sub']
            # Ensure the status is set to `finished` so the related data can be accessed.
            test_sub.overall_status = 'finished'
            test_directory = os.path.join(base_dir, test_dir, data['dir'])
            record_dir = get_data_path_for_record(test_sub.publication_recid, str(int(round(time.time()))))
            shutil.copytree(test_directory, record_dir)
            process_submission_directory(record_dir, os.path.join(record_dir, 'submission.yaml'),
                                test_sub.publication_recid)

        # Checking against results in test_data
        for data in test_data:
            submission = data['sub']
            # Set some test criteria based on the current data.
            # If related_id is None, then some tests should yield empty lists.
            submission_count, table_count = (1, 3) if data['related'] is not None else (0, 0)

            related_hepsubmissions = get_related_hepsubmissions(submission)
            related_to_this_hepsubmissions = get_related_to_this_hepsubmissions(submission)

            # Check that the correct amount of objects are returned from the queries.
            assert len(submission.related_recids) == submission_count
            assert len(related_to_this_hepsubmissions) == submission_count
            assert len(related_hepsubmissions) == submission_count

            related_record_data = get_record_data_list(submission, "related")
            related_to_this_record_data = get_record_data_list(submission, "related_to_this")

            assert len(related_record_data) == submission_count
            assert len(related_to_this_record_data) == submission_count

            if data['related']:
                assert int(related_hepsubmissions[0].publication_recid) == data['related']
                assert int(related_to_this_hepsubmissions[0].publication_recid) == data['related']

                expected_record_data = [{
                    "recid": data['related'],
                     "title": data['expected_title'],
                     "version": data['expected_version']
                }]
                assert related_record_data == expected_record_data
                assert related_to_this_record_data == expected_record_data

            for related_table in submission.related_recids:
                # Get all other RelatedTable entries related to this one
                # and check against the expected value in `data`
                assert related_table.related_recid == data['related']
            for related_hepsub in related_to_this_hepsubmissions:
                # Get all other submissions related to this one
                # and check against the expected value in `data`
                assert related_hepsub.publication_recid == data['related']

            # DataSubmission DOI checking
            # Get the data for the current test DataSubmission object
            data_submissions = DataSubmission.query.filter_by(publication_recid=submission.publication_recid).all()
            # Check against the expected amount of related objects as defined above
            assert len(data_submissions) == table_count
            for s in range(0, len(data_submissions)):
                data_submission = data_submissions[s]
                # Set the current table number for checking
                tablenum = s + 1
                # Generate the test DOI
                doi_check = f"{HEPDATA_DOI_PREFIX}/hepdata.{data['related']}.v1/t{tablenum}"
                # Generate the expected table data
                expected_table_data = [{"name": f"Table {tablenum}",
                                        "doi": doi_check,
                                        "description": f"Test Table {tablenum}"}]

                # Execute the related data functions
                # The table data functions generate a dictionary for tooltip data for each contained entry.
                # The submission.get_related functions test that the related objects are found as expected.
                related_datasubmissions = get_related_datasubmissions(data_submission)
                related_to_this_datasubmissions = get_related_to_this_datasubmissions(data_submission)
                related_table_data = get_table_data_list(data_submission, "related")
                related_to_this_table_data = get_table_data_list(data_submission,"related_to_this")

                # Check that the get related functions are returning the correct amount of objects.
                # Based on the current tests, this is either 0, or 3
                assert len(related_datasubmissions) == submission_count
                assert len(related_to_this_datasubmissions) == submission_count
                assert len(related_table_data) == submission_count
                assert len(related_to_this_table_data) == submission_count

                if data['related']:
                    assert related_table_data == expected_table_data
                    assert related_to_this_table_data == expected_table_data

                # Test doi_check against the related DOI list.
                for related in related_datasubmissions:
                    assert doi_check == related.doi


def test_cleanup_data_related_recid(app, admin_idx):
    """
    Insert a related record ID entry and test that the cleanup function will
    remove all RelatedRecid objects.
    :return:
    """
    # The test record ID to use
    recid = 123123
    # Creating the dummy submission and related record ID entry
    hepsubmission = HEPSubmission(publication_recid=recid,
                                  overall_status='todo',
                                  version=1)
    related = RelatedRecid(this_recid=recid, related_recid=1)
    hepsubmission.related_recids.append(related)
    db.session.add_all([related, hepsubmission])
    db.session.commit()

    # Check that there is one related record ID
    check_submission = HEPSubmission.query.filter_by(publication_recid=recid).first()
    assert len(check_submission.related_recids) == 1

    # Run the cleanup function to test
    cleanup_data_related_recid(recid)

    # Query and check that there are no submissions
    check_submission = HEPSubmission.query.filter_by(publication_recid=recid).first()
    assert len(check_submission.related_recids) == 0


def test_old_submission_yaml(app, admin_idx):
    """
    Test we can validate against the old submission schema (for use when importing)
    :return:
    """

    base_dir = os.path.dirname(os.path.realpath(__file__))

    hepsubmission = HEPSubmission(publication_recid=12345,
                                  overall_status='todo',
                                  version=1)
    db.session.add(hepsubmission)
    db.session.commit()

    directory = os.path.join(base_dir, 'test_data/test_v0_submission')

    # This should fail against current schema
    errors = process_submission_directory(directory,
                                          os.path.join(directory, 'submission.yaml'),
                                          12345)
    assert('submission.yaml' in errors)
    assert(len(errors['submission.yaml']) == 2)
    assert(errors['submission.yaml'][0]['level'] == 'error')
    assert(errors['submission.yaml'][0]['message'].startswith(
        "submission.yaml is invalid HEPData YAML"
    ))
    assert(errors['submission.yaml'][1]['level'] == 'error')
    assert(errors['submission.yaml'][1]['message'].startswith(
        "Invalid value (in GeV) for cmenergies: '1.383-1.481 GeV'"
    ))

    # Use old schema - should now work
    errors = process_submission_directory(directory,
                                          os.path.join(directory, 'submission.yaml'),
                                          12345,
                                          old_schema=True)
    assert(errors == {})


def test_submission_no_additional_info(app):
    """
    Test we can submit a submission with no additional info in submission.yaml
    """

    base_dir = os.path.dirname(os.path.realpath(__file__))

    hepsubmission = HEPSubmission(publication_recid=12345,
                                  overall_status='todo',
                                  version=1)
    db.session.add(hepsubmission)
    db.session.commit()
    previous_last_updated = hepsubmission.last_updated

    directory = os.path.join(base_dir, 'test_data/test_submission_no_additional_info')
    errors = process_submission_directory(
        directory,
        os.path.join(directory, 'submission.yaml'),
        12345
    )

    assert(errors == {})
    # last_updated should have been updated (by a few milliseconds)
    assert hepsubmission.last_updated > previous_last_updated


def test_invalid_submission_yaml(app, admin_idx):
    """
    Test the right thing happens when the submission.yaml is invalid
    :return:
    """

    base_dir = os.path.dirname(os.path.realpath(__file__))

    directory = os.path.join(base_dir, 'test_data/test_invalid_submission_file')
    errors = process_submission_directory(directory,
                                       os.path.join(directory, 'submission.yaml'),
                                       12345)

    assert('submission.yaml' in errors)
    assert(len(errors['submission.yaml']) == 1)
    assert(errors['submission.yaml'][0]['level'] == 'error')
    assert(errors['submission.yaml'][0]['message'].startswith("There was a problem parsing the file"))


def test_invalid_data_yaml(app, admin_idx):
    """
    Test the right thing happens when a data yaml file is invalid
    :return:
    """

    base_dir = os.path.dirname(os.path.realpath(__file__))

    hepsubmission = HEPSubmission(publication_recid=12345,
                                  overall_status='todo',
                                  version=1)
    db.session.add(hepsubmission)
    db.session.commit()

    directory = os.path.join(base_dir, 'test_data/test_invalid_data_file')
    errors = process_submission_directory(directory,
                                       os.path.join(directory, 'submission.yaml'),
                                       12345)

    assert('data1.yaml' in errors)
    assert(len(errors['data1.yaml']) == 1)
    assert(errors['data1.yaml'][0]['level'] == 'error')
    assert(errors['data1.yaml'][0]['message'].startswith("There was a problem parsing the file"))


def test_submission_too_big(app, mocker):
    """
    Test the right thing happens when the submission data is too big
    :return:
    """

    base_dir = os.path.dirname(os.path.realpath(__file__))

    hepsubmission = HEPSubmission(publication_recid=12345,
                                  overall_status='todo',
                                  version=1)
    db.session.add(hepsubmission)
    db.session.commit()

    # Patch the app config to reduce the max upload size
    mocker.patch.dict('flask.current_app.config',
                      {'CONVERT_MAX_SIZE': 1000})

    test_directory = os.path.join(base_dir, 'test_data/test_submission')
    errors = process_submission_directory(
        test_directory,
        os.path.join(test_directory, 'submission.yaml'),
        12345
    )

    assert('Archive' in errors)
    assert(len(errors['Archive']) == 1)
    assert(errors['Archive'][0]['level'] == 'error')
    assert(errors['Archive'][0]['message'].startswith("Archive is too big for conversion to other formats."))


def test_duplicate_table_names(app):
    """
    Test that an error is returned for a submission.yaml file with duplicate table names.
    """

    base_dir = os.path.dirname(os.path.realpath(__file__))

    hepsubmission = HEPSubmission(publication_recid=12345,
                                  overall_status='todo',
                                  version=1)
    db.session.add(hepsubmission)
    db.session.commit()

    directory = os.path.join(base_dir, 'test_data/test_duplicate_table_names')
    errors = process_submission_directory(directory,
                                       os.path.join(directory, 'submission.yaml'),
                                       12345)

    assert('submission.yaml' in errors)
    assert(len(errors['submission.yaml']) == 5)
    assert(errors['submission.yaml'][0]['level'] == 'error')
    assert(errors['submission.yaml'][0]['message'].startswith("submission.yaml is invalid HEPData YAML"))
    assert(errors['submission.yaml'][1]['level'] == 'error')
    assert(errors['submission.yaml'][1]['message'].startswith("Duplicate table name"))
    assert(errors['submission.yaml'][2]['level'] == 'error')
    assert(errors['submission.yaml'][2]['message'].startswith("Duplicate table name"))
    assert(errors['submission.yaml'][3]['level'] == 'error')
    assert(errors['submission.yaml'][3]['message'].startswith("Duplicate table data_file"))
    assert(errors['submission.yaml'][4]['level'] == 'error')
    assert(errors['submission.yaml'][4]['message'].startswith("Duplicate table data_file"))


def test_file_location_too_long(app, tmp_path):
    """
    Test that a data file or resource whose stored path would not fit in
    DataResource.file_location gives an error before anything is written (#495).
    """

    hepsubmission = HEPSubmission(publication_recid=12345,
                                  overall_status='todo',
                                  version=1)
    db.session.add(hepsubmission)
    db.session.commit()

    base_dir = os.path.dirname(os.path.realpath(__file__))
    directory = os.path.join(tmp_path, 'submission')
    shutil.copytree(os.path.join(base_dir, 'test_data/test_submission_no_additional_info'), directory)

    # Both names pass the validator, but are too long once the directory is added
    data_file = 'rhs1_pp_' + 'x' * 230 + '.yaml'
    resource = 'r' * 240 + '.txt'
    os.rename(os.path.join(directory, 'rhs1_pp.yaml'), os.path.join(directory, data_file))
    with open(os.path.join(directory, resource), 'w') as f:
        f.write('notes')
    submission_file = os.path.join(directory, 'submission.yaml')
    with open(submission_file) as f:
        content = f.read()
    content = content.replace('data_file: rhs1_pp.yaml', f'data_file: {data_file}')
    content = content.replace(
        'data_file: rhs1_auau.yaml',
        f'additional_resources:\n  - {{description: Notes, location: {resource}}}\ndata_file: rhs1_auau.yaml'
    )
    with open(submission_file, 'w') as f:
        f.write(content)

    errors = process_submission_directory(directory, submission_file, 12345)

    assert list(errors) == ['submission.yaml']
    messages = [error['message'] for error in errors['submission.yaml']]
    assert len(messages) == 2
    assert messages[0].startswith(f"'{data_file}' is too long")
    assert messages[1].startswith(f"'{resource}' is too long")
    assert "with the upload directory in front" in messages[1]
    # Nothing was written to the database
    assert DataSubmission.query.filter_by(publication_recid=12345).count() == 0


def test_check_file_locations():
    """
    Test the limit in check_file_locations, and the message for a link.
    """
    basepath = '/' + 'd' * 99  # 100 characters
    fits = 'f' * 155  # 100 + '/' + 155 = 256
    docs = [
        # A link gets 'http://' in front: 7 + 255 = 262
        {'additional_resources': [{'location': 'zenodo.org/' + 'a' * 244, 'description': 'link'}]},
        {'name': 'Table 1', 'data_file': fits},
        {'name': 'Table 2', 'data_file': fits + 'x'},
        None,
    ]
    errors = check_file_locations(basepath, docs, 'submission.yaml')

    messages = [error['message'] for error in errors['submission.yaml']]
    assert len(messages) == 2
    assert messages[0] == (
        f"'zenodo.org/{'a' * 244}' is too long: it would be stored as 262 characters, "
        "but at most 256 fit (6 too many). Please use a shorter name."
    )
    assert messages[1] == (
        f"'{fits}x' is too long: it would be stored as 257 characters with the upload "
        "directory in front, but at most 256 fit (1 too many). Please use a shorter name."
    )
    assert check_file_locations(basepath, docs[1:2], 'submission.yaml') == {}


def test_status_reset(app, mocker):
    """
    Test that the status is reset if something unexpected goes wrong
    :return:
    """

    base_dir = os.path.dirname(os.path.realpath(__file__))
    hepsubmission = HEPSubmission(publication_recid=12345,
                                  overall_status='processing',
                                  version=1)
    db.session.add(hepsubmission)
    db.session.commit()

    assert(hepsubmission.overall_status == 'processing')

    mocker.patch('hepdata.modules.records.api.process_zip_archive',
                 side_effect=Exception("Something went wrong"))

    zip_file = os.path.join(base_dir, 'test_data/TestHEPSubmission.zip')
    process_saved_file(zip_file, 12345, 1, '', 'todo')

    # After initial failure, overall_status should be reset to 'todo'
    assert(hepsubmission.overall_status == 'todo')


def test_status_reset_error(app, mocker, caplog):
    """
    Test that an error is logged if something goes wrong in the status reset
    :return:
    """
    caplog.set_level(logging.ERROR)
    base_dir = os.path.dirname(os.path.realpath(__file__))
    hepsubmission = HEPSubmission(publication_recid=12345,
                                  overall_status='processing',
                                  version=1)
    db.session.add(hepsubmission)
    db.session.commit()

    assert(hepsubmission.overall_status == 'processing')

    mocker.patch('hepdata.modules.records.api.process_zip_archive',
                 side_effect=Exception("Something went wrong"))
    mocker.patch('hepdata.modules.records.api.cleanup_submission',
                 side_effect=Exception("Could not clean up the submission"))

    zip_file = os.path.join(base_dir, 'test_data/TestHEPSubmission.zip')
    process_saved_file(zip_file, 12345, 1, '', 'todo')

    # After initial failure, overall_status has not been able to be reset
    assert(hepsubmission.overall_status == 'processing')
    assert(len(caplog.records) == 1)

    assert(caplog.records[0].levelname == "ERROR")
    assert(caplog.records[0].msg
           == "Exception while cleaning up: Could not clean up the submission")


# Patching to force no-op on function: process_last_updates()
@patch("hepdata.ext.opensearch.document_enhancers.process_last_updates")
def test_do_finalise_commit_message(app, admin_idx):
    """
    Tests the do_finalise function's commit message insertion
    """

    # Insert the testing record data
    with app.app_context():
        admin_idx.recreate_index()
        # Create test submission/record
        hepdata_submission = create_test_record(
            os.path.abspath('tests/test_data/test_submission'),
            overall_status='todo'
        )

        record = get_record_by_id(hepdata_submission.publication_recid)
        record["creation_date"] = str(datetime.today().strftime('%Y-%m-%d'))

        # Inserting a bunch of IDs
        id_range = range(1, 6)
        for i in id_range:
            # We don't create a new version on the first one.
            if i > 1:
                create_new_version(hepdata_submission.publication_recid, None)

            # Set the commit_message value to the current number/ID
            do_finalise(
                hepdata_submission.publication_recid,
                publication_record=record,
                commit_message=f"{i}",
                force_finalise=True,
                convert=False
            )

        # Get all commit messages
        commit_messages = RecordVersionCommitMessage.query.filter_by(
            recid=hepdata_submission.publication_recid
        ).all()

        # Convert the range to a usable list obj
        id_range = list(id_range)
        # Remove 1 as it should not have inserted
        id_range.remove(1)

        # Ensure message count matches amount inserted.
        assert len(commit_messages) == len(id_range)

        # Get the versions, and messages (which should be int/str of single value integers (2-4)
        versions = [commit_message.version for commit_message in commit_messages]
        messages =  [int(commit_message.message) for commit_message in commit_messages]

        # Should be a range of ints matching the id_range value 2-5
        assert id_range == versions == messages


# Patching to force no-op on function: process_last_updates()
@patch("hepdata.ext.opensearch.document_enhancers.process_last_updates")
def test_do_finalise_commit_message_failure(app, admin_idx):
    """
    Tests against commit message insertion failure in the do_finalise function.
    Checks rollback functionality to ensure no messages are inserted.
    """

    with app.app_context():
        admin_idx.recreate_index()
        # Create test submission/record
        hepdata_submission = create_test_record(
            os.path.abspath('tests/test_data/test_submission'),
            overall_status='todo'
        )

        # Create record data and prepare
        record = get_record_by_id(hepdata_submission.publication_recid)
        record["creation_date"] = str(datetime.today().strftime('%Y-%m-%d'))

        # Now we mock the get_record_by_id function to cause an error.
        with patch("hepdata.modules.records.utils.submission.get_record_by_id") as mock_get_record:
            class MockRecord(MagicMock, dict):
                # Mocking the invenio-records Record class
                # Used to create a mock also of type dict
                pass

            # Create mock record object, set its value
            # and set it to cause an error.
            mock_record = MockRecord()
            mock_get_record.return_value = mock_record
            # Set the record to raise exception when commit() is called
            mock_record.commit.side_effect = NoResultFound()
            # Injecting specific dictionary keys to avoid error.
            mock_record.__getitem__.side_effect = lambda key: 1 if key == 'item_doi' else None

            # Now we run the do_finalise function (PATCHED)
            result = do_finalise(
                        hepdata_submission.publication_recid,
                        publication_record=record,
                        commit_message="FailedMessage",
                        force_finalise=True,
                        convert=False
            )
            # Convert str(json)->dict
            result = json.loads(result)

        # Confirm that the result response exists and is correct
        assert "errors" in result
        assert len(result["errors"]) == 1
        assert result["errors"][0] == "No record found to update. Which is super strange."

        # Execute again, but unpatched | No failure
        do_finalise(
            hepdata_submission.publication_recid,
            publication_record=record,
            commit_message="NewMessage",
            force_finalise=True,
            convert=False
        )

        commit_messages = RecordVersionCommitMessage.query.filter_by(
            recid=hepdata_submission.publication_recid
        ).all()

        # Ensure that no messages have inserted
        # No messages should be there as we have seen a failure and V1 sub
        assert len(commit_messages) == 0

        # Create new version, then finalise again
        # There should now be a message
        create_new_version(hepdata_submission.publication_recid, None)
        do_finalise(
            hepdata_submission.publication_recid,
            publication_record=record,
            commit_message="NewMessage",
            force_finalise=True,
            convert=False
        )
         # Get all commit messages again
        commit_messages = RecordVersionCommitMessage.query.filter_by(
            recid=hepdata_submission.publication_recid
        ).all()

        # We should now have one message in the database.
        assert len(commit_messages) == 1
        assert commit_messages[0].message == "NewMessage"


@patch("hepdata.ext.opensearch.document_enhancers.process_last_updates")
def test_do_finalise_general_exception(app, admin_idx):
    """
    Tests that do_finalise handles general exceptions properly.
    Checks error logging and proper error response.
    """

    with app.app_context():
        admin_idx.recreate_index()
        # Create test submission/record
        hepdata_submission = create_test_record(
            os.path.abspath('tests/test_data/test_submission'),
            overall_status='todo'
        )

        # Create record data and prepare
        record = get_record_by_id(hepdata_submission.publication_recid)
        record["creation_date"] = str(datetime.today().strftime('%Y-%m-%d'))

        # Mock create_celery_app to cause an error after db commit
        # This simulates issues like Redis connectivity problems that occur
        # after the database changes are committed
        with patch("hepdata.modules.records.utils.submission.create_celery_app") as mock_celery:
            # Set the function to raise a generic exception
            mock_celery.side_effect = RuntimeError("Test error: Redis connection failed")

            # Now we run the do_finalise function (PATCHED)
            result = do_finalise(
                        hepdata_submission.publication_recid,
                        publication_record=record,
                        force_finalise=True,
                        convert=False,
                        send_email=False
            )
            # Convert str(json)->dict
            result = json.loads(result)

        # Confirm that the result response exists and indicates failure
        assert "errors" in result
        assert len(result["errors"]) == 1
        assert "An error occurred during finalisation" in result["errors"][0]
        assert "Test error: Redis connection failed" in result["errors"][0]
        assert result["success"] is False

        # Note: The database changes were already committed before the exception,
        # so rollback cannot undo them. This test verifies that exceptions are
        # caught, logged, and reported properly even when they occur after commit.


def test_do_finalise_async_indexing(app, admin_idx, mocker):
    """
    Tests that do_finalise uses asynchronous indexing via reindex_batch.delay
    """
    # Mock the reindex_batch.delay function
    mock_reindex_batch_delay = mocker.patch('hepdata.modules.records.utils.submission.reindex_batch.delay')

    with app.app_context():
        admin_idx.recreate_index()
        # Create test submission/record
        hepdata_submission = create_test_record(
            os.path.abspath('tests/test_data/test_submission'),
            overall_status='todo'
        )

        record = get_record_by_id(hepdata_submission.publication_recid)
        record["creation_date"] = str(datetime.today().strftime('%Y-%m-%d'))

        # Mock generate_dois_for_submission.delay to avoid side effects
        mocker.patch('hepdata.modules.records.utils.submission.generate_dois_for_submission.delay')

        # Call do_finalise
        do_finalise(
            hepdata_submission.publication_recid,
            publication_record=record,
            force_finalise=True,
            convert=False
        )

        # Verify that reindex_batch.delay was called with correct parameters
        mock_reindex_batch_delay.assert_called_once_with(
            [hepdata_submission.id],
            app.config['OPENSEARCH_INDEX']
        )


def test_get_or_create_submission_observer(app):
    """
        Tests the get_or_create_submission_observer function against both
        its creation and regeneration functionality.
    """

    test_data = [
        {
            "id": 0, "insert": True, "regenerate": True, "generated_key": None
        },
        {
            "id": 0, "insert": True, "regenerate": False, "generated_key": None
        },
        {
            "id": 0, "insert": False, "regenerate": True, "generated_key": None
        },
        # Testing against
        {  # It should not generate here as we have no Submission.
            "id": 0, "insert": False, "regenerate": False, "generated_key": None, "overall_status": "finished"
        },
        {  # It should not generate here as we have no Submission.
            "id": 0, "insert": False, "regenerate": False, "generated_key": None, "overall_status": "todo"
        }
    ]

    uuid_regex = r"^[0-9a-fA-F]{8}"

    for test in test_data:
        test["id"] = random.randint(2500, 50000)
        overall_status = "todo" if (test["insert"] or test["regenerate"]) else test["overall_status"]
        test_sub = HEPSubmission(publication_recid=test["id"],
                                      coordinator=1,
                                      overall_status=overall_status)
        db.session.add(test_sub)
        db.session.commit()

        # Not all cases should insert at first
        if test["insert"]:
            observer = get_or_create_submission_observer(test["id"])

            # Setting the test data if there was a key generated
            if observer:
                test["generated_key"] = observer.observer_key
            else:
                test["generated_key"] = None

        submission_observer = SubmissionObserver.query.filter_by(publication_recid=test["id"]).first()

        # If we insert, the SO key should match the generated key, and regex
        if test["insert"]:
            assert submission_observer.observer_key == test["generated_key"]
            assert re.match(uuid_regex, str(test["generated_key"]))
        else:
            # If no insert, this is likely checking for equality with None
            assert submission_observer == test["generated_key"]

    for test in test_data:
        # Get the submission observer, and then try to generate a new key
        submission_observer = SubmissionObserver.query.filter_by(publication_recid=test["id"]).first()
        new_key = get_or_create_submission_observer(test["id"], regenerate=test["regenerate"])

        if test["insert"] or test["regenerate"]:
            # If we regenerate OR insert, then it should have been generated, and match
            assert re.match(uuid_regex, new_key.observer_key)
            assert (test["generated_key"] == new_key.observer_key) == (not test["regenerate"] and test["insert"])
        else:
            # If we are not inserting, or regenerating (both False)
            # No There should be no submission observer, and no key generated
            assert submission_observer is None
            assert get_latest_hepsubmission(publication_recid=test["id"]).overall_status == test["overall_status"]
            assert test["generated_key"] is None

            # If the status is to-do, it should be a valid key, or the new key should be None
            if test["overall_status"] == "todo":
                assert re.match(uuid_regex, new_key.observer_key)
            else:
                assert new_key is None

        # Testing that a completely fake submission observer does not create
        for regen_bool in [True, False]:
            blank_observer = get_or_create_submission_observer(23232323, regenerate=regen_bool)
            assert blank_observer is None

def test_submission_observer_create_delete(app, admin_idx):
    """
        Tests creation, new version and deletion cycle of a SubmissionObserver.
    """
    # 8 char alphanumeric
    uuid_regex = r"^[0-9a-fA-F]{8}"

    # Insert the testing record data
    empty_submission = create_blank_test_record(status="todo")
    record = get_record_by_id(empty_submission.publication_recid)

    # Get the submission observer key and verify against regex
    sub_obs = SubmissionObserver.query.filter_by(publication_recid=empty_submission.publication_recid).first()
    sub_observer_key = sub_obs.observer_key
    assert re.match(uuid_regex, sub_observer_key)

    # Patching OpenSearch indexing and conversion to avoid setup steps
    with patch('hepdata.ext.opensearch.api.index_record_ids', side_effect=None), \
            patch('hepdata.modules.records.utils.submission.convert_and_store.delay') as convert_task:
        do_finalise(
            empty_submission.publication_recid,
            publication_record=record,
            force_finalise=True
        )

    assert convert_task.call_args_list == [
        call(record['inspire_id'], file_format, force=True)
        for file_format in CFG_SUPPORTED_FORMATS
    ]

    # We finalise the submission, so there should be no SubmissionObserver objects
    all_obs = SubmissionObserver.query.all()
    assert len(all_obs) == 0

    # Setting finished status and creating a new version
    empty_submission.overall_status = 'finished'
    db.session.add(empty_submission)
    db.session.commit()
    create_new_version(empty_submission.publication_recid, None)

    # Get the new SubmissionObserver key and verify
    sub_obs = SubmissionObserver.query.filter_by(publication_recid=empty_submission.publication_recid).first()
    new_observer_key = sub_obs.observer_key

    # Ensure the new key both matches the regex, and is a different key
    assert re.match(uuid_regex, new_observer_key)
    assert new_observer_key != sub_observer_key

    # Unload the new version object
    unload_submission(empty_submission.publication_recid, 2)

    # Verify SubmissionObserver deletion
    all_obs = SubmissionObserver.query.all()
    assert len(all_obs) == 0


def test_delete_submission_observer(app):
    """
    Tests the specific deletion of the delete_submission_observer function.
    Check error return and deletion of an object

    TODO - Doesn't do much with the error
    """

    test_ids = [{
        "id": 1, "error": False # Should just insert and delete
    },
    {
        "id": 2, "error": True # Causing an error (checking error handling)
    }]

    for test in test_ids:
        # Create a test object
        test_observer = SubmissionObserver(test["id"])
        db.session.add(test_observer)
        db.session.commit()

        # Checking retrieval of newly inserted object
        submission_observer = SubmissionObserver.query.filter_by(publication_recid=test["id"]).first()
        assert submission_observer.publication_recid == test["id"]

        if test["error"]:
            # If we should error, we check for the error
            with pytest.raises(ValueError):
                # Pass through a string of some sort
                delete_submission_observer("a")
        else:
            # Run the delete function normally
            delete_submission_observer(test["id"])

        # Try to get the SubmissionObserver object for this ID
        submission_observer = SubmissionObserver.query.filter_by(publication_recid=test["id"]).first()

        # If error, item exists.
        if test["error"]:
            assert isinstance(submission_observer, SubmissionObserver)
        else:
            assert submission_observer is None

    # Ensure count of all objects equal to the data minus the error
    all_observers = SubmissionObserver.query.all()
    assert len(all_observers) == (len(test_ids) - 1)


def test_delete_submission_observer_db_error(app):
    """
    Tests that delete_submission_observer correctly handles a database error
    during the delete operation (covers the except Exception block).
    """
    # Create a test SubmissionObserver to operate on
    test_observer = SubmissionObserver(9999)
    db.session.add(test_observer)
    db.session.commit()

    # Mock db.session.delete to raise a database exception
    with patch.object(db.session, 'delete', side_effect=Exception("DB delete error")):
        with pytest.raises(Exception, match="DB delete error"):
            delete_submission_observer(9999)

    # After the exception, the observer should still exist (rollback occurred)
    submission_observer = SubmissionObserver.query.filter_by(publication_recid=9999).first()
    assert submission_observer is not None
