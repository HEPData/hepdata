# -*- coding: utf-8 -*-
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

import logging
import os

from celery import shared_task
from flask import current_app
from invenio_db import db
from hepdata.resilient_requests import resilient_requests
from sqlalchemy import select
import json
import jsonschema

from hepdata.ext.opensearch.api import index_record_ids, push_data_keywords
from hepdata.modules.submission.api import get_latest_hepsubmission, is_resource_added_to_submission
from hepdata.modules.submission.models import (
    DataResource, DataSubmission, HEPSubmission, data_reference_link, datafile_identifier,
)
from hepdata.utils.users import get_user_from_id
from hepdata.modules.records.subscribers.rest import subscribe
from hepdata.modules.records.subscribers.api import is_current_user_subscribed_to_record
from hepdata.modules.records.utils.common import get_license

logging.basicConfig()
log = logging.getLogger(__name__)

def test_analyses_schema(json_file, schema_version="1.0.0"):
    schema_path = os.path.join("hepdata", "templates", "analyses_schema", schema_version, "analyses_schema.json")
    with open(schema_path) as f:
        schema = json.load(f)
    jsonschema.validate(instance=json_file, schema=schema)

@shared_task
def update_analyses_single_tool(analysis_endpoint):
    """
    Update tool (Rivet, MadAnalysis 5, etc.) analyses and remove outdated resources.
    Allow bulk subscription to record update notifications if "subscribe_user_id" in endpoint.
    Add optional "description" and "license" fields if present in endpoint.

    Raise exceptions if errors encountered

    :param analysis_endpoint: any one from config.ANALYSES_ENDPOINTS ("rivet", "MadAnalysis", etc.)
    """

    endpoints = current_app.config["ANALYSES_ENDPOINTS"]
    if "endpoint_url" in endpoints[analysis_endpoint]:

        log.info("Updating analyses from {0}...".format(analysis_endpoint))

        response = resilient_requests('get', endpoints[analysis_endpoint]["endpoint_url"])

        if response.ok:

            analysis_resources = db.session.execute(
                select(HEPSubmission, DataResource)
                .join(data_reference_link, data_reference_link.c.submission_id == HEPSubmission.id)
                .join(DataResource, DataResource.id == data_reference_link.c.dataresource_id)
                .where(DataResource.file_type == analysis_endpoint)
            ).all()
            expected_resources = set()

            r_json = response.json()

            schema_version = "0.1.0"  # default to 0.1.0 for backward compatibility when schema_version field is missing
            if "schema_version" in r_json:
                schema_version = r_json["schema_version"]

            # Validate analyses JSON file against the schema.
            test_analyses_schema(r_json, schema_version=schema_version)

            if schema_version == "0.1.0":
                analyses = r_json

                # Check for missing analyses.
                for record in analyses:
                    submission = get_latest_hepsubmission(inspire_id=record, overall_status='finished')

                    if submission:
                        num_new_resources = 0

                        for analysis in analyses[record]:
                            _resource_url = endpoints[analysis_endpoint]["url_template"].format(analysis)
                            expected_resources.add((submission.id, _resource_url))

                            if not is_resource_added_to_submission(submission.publication_recid, submission.version,
                                                                _resource_url):

                                log.info('Adding {} analysis to ins{} with URL {}'.format(
                                    analysis_endpoint, record, _resource_url)
                                )
                                new_resource = DataResource(
                                    file_location=_resource_url,
                                    file_type=analysis_endpoint)

                                if "description" in endpoints[analysis_endpoint]:
                                    new_resource.file_description = str(endpoints[analysis_endpoint]["description"])

                                if "license" in endpoints[analysis_endpoint]:
                                    resource_license = get_license(endpoints[analysis_endpoint]["license"])
                                    new_resource.file_license = resource_license.id

                                submission.resources.append(new_resource)
                                num_new_resources += 1

                        if num_new_resources:

                            try:
                                db.session.add(submission)
                                db.session.commit()
                                latest_submission = get_latest_hepsubmission(inspire_id=record)
                                if submission.version == latest_submission.version:
                                    index_record_ids([submission.publication_recid])
                                    push_data_keywords(pub_ids=[submission.publication_recid])
                            except Exception as e:
                                db.session.rollback()
                                log.error(e)

                    else:
                        log.debug("An analysis is available in {0} but with no equivalent in HEPData (ins{1}).".format(
                            analysis_endpoint, record))

            else:  # schema_version >= "1.0.0"
                # Check for missing analyses.
                for ana in r_json["analyses"]:
                    inspire_id = str(ana["inspire_id"])  # inspire_id is stored as a string in the database
                    submission = get_latest_hepsubmission(inspire_id=inspire_id, overall_status='finished')

                    if submission:
                        num_new_resources = 0

                        for implementation in ana["implementations"]:
                            _resource_url = r_json["url_templates"]["main_url"].format(**implementation)
                            expected_resources.add((submission.id, _resource_url))

                            if not is_resource_added_to_submission(submission.publication_recid, submission.version,
                                                                _resource_url):

                                log.info('Adding {} analysis to ins{} with URL {}'.format(
                                    analysis_endpoint, inspire_id, _resource_url)
                                )
                                new_resource = DataResource(
                                    file_location=_resource_url,
                                    file_type=analysis_endpoint,
                                    file_description=r_json["implementations_description"]
                                )

                                if "implementations_license" in r_json:
                                    resource_license = get_license(r_json["implementations_license"])
                                    new_resource.file_license = resource_license.id

                                submission.resources.append(new_resource)
                                num_new_resources += 1

                        if num_new_resources:

                            try:
                                db.session.add(submission)
                                db.session.commit()
                                latest_submission = get_latest_hepsubmission(inspire_id=inspire_id)
                                if submission.version == latest_submission.version:
                                    index_record_ids([submission.publication_recid])
                                    push_data_keywords(pub_ids=[submission.publication_recid])
                            except Exception as e:
                                db.session.rollback()
                                log.error(e)

                    else:
                        log.debug("An analysis is available in {0} but with no equivalent in HEPData (ins{1}).".format(
                            analysis_endpoint, inspire_id))

            if analysis_resources:
                # Remove stale links only from the latest finished submission version.
                try:
                    recids_to_reindex = []
                    removed_resources = set()
                    for submission, resource in analysis_resources:
                        if (submission.id, resource.file_location) in expected_resources:
                            continue
                        if not resource.file_location.lower().startswith('http'):
                            continue  # don't delete local files from database

                        latest_submission = get_latest_hepsubmission(
                            publication_recid=submission.publication_recid, overall_status='finished'
                        )
                        if latest_submission and submission.id == latest_submission.id:
                            log.info('Removing {} analysis with URL {} from submission {} version {}'
                                        .format(analysis_endpoint, resource.file_location,
                                                submission.publication_recid, submission.version))
                            submission.resources.remove(resource)
                            removed_resources.add(resource)
                            recids_to_reindex.append(submission.publication_recid)
                    db.session.flush()
                    for resource in removed_resources:
                        # A resource may still be linked to other submissions or tables.
                        submission_link = db.session.execute(
                            select(data_reference_link.c.dataresource_id)
                            .where(data_reference_link.c.dataresource_id == resource.id).limit(1)
                        ).first()
                        table_link = db.session.execute(
                            select(datafile_identifier.c.dataresource_id)
                            .where(datafile_identifier.c.dataresource_id == resource.id).limit(1)
                        ).first()
                        table_data = db.session.execute(
                            select(DataSubmission.id).where(DataSubmission.data_file == resource.id).limit(1)
                        ).first()
                        if not submission_link and not table_link and not table_data:
                            db.session.delete(resource)
                    db.session.commit()
                    if recids_to_reindex:
                        unique_recids = list(set(recids_to_reindex))  # remove duplicates before indexing
                        # For large numbers of records, batch the indexing to reduce memory usage
                        batch_size = 100
                        for i in range(0, len(unique_recids), batch_size):
                            batch_recids = unique_recids[i:i+batch_size]
                            index_record_ids(batch_recids)
                        push_data_keywords(pub_ids=unique_recids)
                except Exception as e:
                    db.session.rollback()
                    log.error(e)

            # Allow bulk subscription to record update notifications.
            if "subscribe_user_id" in endpoints[analysis_endpoint]:
                user = get_user_from_id(endpoints[analysis_endpoint]["subscribe_user_id"])
                if user:
                    # Check for missing analyses.
                    if schema_version == "0.1.0":
                        for record in analyses:
                            submission = get_latest_hepsubmission(inspire_id=record, overall_status='finished')
                            if submission and not is_current_user_subscribed_to_record(submission.publication_recid, user):
                                subscribe(submission.publication_recid, user)

                    else:  # schema_version >= "1.0.0"
                        for ana in r_json["analyses"]:
                            submission = get_latest_hepsubmission(inspire_id=str(ana["inspire_id"]), overall_status='finished')
                            if submission and not is_current_user_subscribed_to_record(submission.publication_recid, user):
                                subscribe(submission.publication_recid, user)

        else:  # if not response.ok
            raise LookupError(f"Error accessing {endpoints[analysis_endpoint]['endpoint_url']}, status {response.status_code}")

    else:  # if "endpoint_url" not in endpoints[analysis_endpoint]
        raise KeyError(f"No endpoint_url configured for {analysis_endpoint}")

@shared_task
def update_analyses(endpoint=None):
    """
    Update tools (Rivet, MadAnalysis 5, etc.) analyses and remove outdated resources.
    Allow bulk subscription to record update notifications if "subscribe_user_id" in endpoint.
    Add optional "description" and "license" fields if present in endpoint.

    Logs exceptions when errors encountered but continues with next tool.

    :param endpoint: any one from config.ANALYSES_ENDPOINTS ("rivet", "MadAnalysis", etc.) or None (default) for all

    :return: True if all analyses endpoints were updated successfully, False if any error was encountered
    """

    all_ok = True
    for analysis_endpoint in current_app.config["ANALYSES_ENDPOINTS"]:

        if endpoint and endpoint != analysis_endpoint:
            continue

        try:
            update_analyses_single_tool(analysis_endpoint)
        except KeyError as e:
            # Only treat missing endpoint_url as a hard (HEPData-side) error.
            if str(e).strip("'") == f"No endpoint_url configured for {analysis_endpoint}":
                raise
            log.warning("KeyError while updating analyses from %s: %s", analysis_endpoint, e)
            all_ok = False
        except (jsonschema.exceptions.ValidationError, json.JSONDecodeError, LookupError) as e:
            log.warning("Endpoint-side error while updating analyses from %s: %s", analysis_endpoint, e)
            all_ok = False
        except Exception:
            log.exception("Unexpected error while updating analyses from %s", analysis_endpoint)
            all_ok = False

    return all_ok
