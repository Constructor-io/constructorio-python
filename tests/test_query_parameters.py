'''Round-trip discovery and catalog requests through Requests without network access.'''

import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from constructor_io.constructor_io import ConstructorIO


@pytest.fixture(name='discovery')
def fixture_discovery():
    '''Capture the URL after Requests has prepared it, before any network I/O.'''
    with requests.Session() as session:
        response = Mock(ok=True)
        response.json.return_value = {'response': {'results': []}, 'sections': {'Products': []}}
        session.send = Mock(return_value=response)
        client = ConstructorIO({'api_key': 'test', 'requests': session})

        def query(endpoint, parameters=None, user_parameters=None):
            methods = {
                'search': (client.search.get_search_results, ('boots',)),
                'autocomplete': (client.autocomplete.get_autocomplete_results, ('boo',)),
                'browse': (client.browse.get_browse_results, ('brand', 'example')),
                'recommendations': (client.recommendations.get_recommendation_results, ('related',)),
            }
            method, args = methods[endpoint]
            method(*args, parameters=parameters, user_parameters=user_parameters)
            request = session.send.call_args.args[0]
            return parse_qs(urlsplit(request.url).query, keep_blank_values=True)

        yield query


@pytest.mark.parametrize('endpoint', ['search', 'autocomplete', 'browse', 'recommendations'])
def test_distinct_identifiers_and_experiment_cells_stay_distinct(discovery, endpoint):
    '''A plus alias, a space and a literal escape must not map to the same identity.'''
    values = ['a+b', 'a b', 'a%20b', 'a%2Bb', 'a%FFb', '東京+%26&=']
    for value in values:
        params = discovery(endpoint, user_parameters={
            'user_id': value, 'client_id': value, 'test_cells': {'ranking': value},
        })
        assert params['ui'] == [value]
        assert params['i'] == [value]
        assert params['ef-ranking'] == [value]


@pytest.mark.parametrize('value', ['C++', '50%25', 'A&B=1', '%E0%A4', ''])
def test_scalar_and_repeated_filter_values_agree(discovery, value):
    '''Changing a one-element list to a scalar must not change the filter.'''
    scalar = discovery('search', {'filters': {'language': value}})
    repeated = discovery('search', {'filters': {'language': [value, 'C#']}})
    assert scalar['filters[language]'] == [value]
    assert repeated['filters[language]'] == [value, 'C#']


def test_variations_map_survives_query_serialization(discovery):
    '''Percent sequences inside JSON are data, including encoded quotes.'''
    variations = {'group_by': [{'name': 'size%22+color', 'field': 'data.facets.size'}]}
    params = discovery('browse', {'variations_map': variations})
    assert json.loads(params['variations_map'][0]) == variations


def test_normalize_whitespace_and_omit_none(discovery):
    '''Keep scalar whitespace normalization, missing IDs and false options intact.'''
    params = discovery('recommendations', {'term': 'red\u00a0shoes', 'filters': {'size': None}})
    assert params['term'] == ['red shoes']
    assert 'filters[size]' not in params
    assert 'i' not in params and 's' not in params
    params = discovery('search', {'fmt_options': {'groups_max_depth': 0, 'show_hidden_facets': False}})
    assert params['fmt_options[groups_max_depth]'] == ['0']
    assert params['fmt_options[show_hidden_facets]'] == ['False']


def test_catalog_notification_email_preserves_plus_alias():
    '''Catalog writes must preserve a plus alias when the server decodes the query.'''
    email = 'alerts+catalog@example.com'
    with requests.Session() as session:
        session.send = Mock(return_value=Mock(ok=True))
        client = ConstructorIO({'api_key': 'test', 'api_token': 'test', 'requests': session})
        client.catalog.create_or_replace_items({
            'items': [{'id': '1', 'name': 'Boots'}],
            'notification_email': email,
        })
        request = session.send.call_args.args[0]
        assert parse_qs(urlsplit(request.url).query)['notification_email'] == [email]
