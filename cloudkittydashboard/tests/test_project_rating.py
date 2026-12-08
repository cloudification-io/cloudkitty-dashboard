# Copyright 2026 Cloudification GmbH
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

import importlib
import os
from types import SimpleNamespace
import unittest
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'openstack_dashboard.settings')
django.setup()

rating = importlib.import_module(
    'cloudkittydashboard.dashboards.project.rating.views')


def _summary_client(groups_by_key):
    """Client whose summary only knows the given resource group keys."""

    def get_summary(**kwargs):
        groupby = kwargs.get('groupby') or []
        if groupby == ['type']:
            return {'total': 0, 'results': []}
        groups = groups_by_key.get(groupby[-1], []) if groupby else []
        offset = kwargs.get('offset', 0)
        limit = kwargs.get('limit', 100)
        return {
            'total': len(groups),
            'results': groups[offset:offset + limit],
        }

    client = mock.Mock()
    client.summary.get_summary.side_effect = get_summary
    return client


def _top_resources(client):
    view = rating.IndexView()
    view.request = SimpleNamespace(
        user=SimpleNamespace(tenant_id='project-1'))
    with mock.patch.object(
            rating.api, 'cloudkittyclient', return_value=client):
        context = view.get_context_data()
    return [
        (row['resource_id'], row['type'], row['rate'])
        for row in context['top_resources']
    ]


class TopCostGeneratorsTests(unittest.TestCase):

    def test_lists_resources_grouped_by_id_and_by_instance_id(self):
        client = _summary_client({
            'id': [
                {'type': 'volume.size', 'id': 'volume-1', 'rate': 3.0},
            ],
            'instance_id': [
                {'type': 'instance', 'instance_id': 'server-1', 'rate': 5.0},
            ],
        })

        self.assertEqual([
            ('server-1', 'instance', 5.0),
            ('volume-1', 'volume.size', 3.0),
        ], _top_resources(client))

    def test_adds_up_a_resource_found_under_two_keys(self):
        client = _summary_client({
            'id': [
                {'type': 'instance', 'id': 'server-1', 'rate': 2.0},
                {'type': 'instance', 'id': 'server-2', 'rate': 4.0},
            ],
            'instance_id': [
                {'type': 'instance', 'instance_id': 'server-1', 'rate': 3.0},
            ],
        })

        self.assertEqual([
            ('server-1', 'instance', 5.0),
            ('server-2', 'instance', 4.0),
        ], _top_resources(client))

    def test_keeps_types_of_one_resource_apart(self):
        client = _summary_client({
            'instance_id': [
                {'type': 'instance', 'instance_id': 'server-1', 'rate': 2.0},
                {'type': 'instance.vcpus', 'instance_id': 'server-1',
                 'rate': 1.0},
            ],
        })

        self.assertEqual([
            ('server-1', 'instance', 2.0),
            ('server-1', 'instance.vcpus', 1.0),
        ], _top_resources(client))

    def test_ranks_groups_past_the_first_page(self):
        groups = [
            {'type': 'volume.size', 'id': 'volume-%d' % index, 'rate': 1.0}
            for index in range(250)
        ]
        groups.append({'type': 'volume.size', 'id': 'costly', 'rate': 9.0})
        client = _summary_client({'id': groups})

        with mock.patch.object(rating, 'SUMMARY_PAGE_SIZE', 100):
            top = _top_resources(client)

        self.assertEqual(('costly', 'volume.size', 9.0), top[0])
        self.assertEqual(10, len(top))
