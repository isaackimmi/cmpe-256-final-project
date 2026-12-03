import time
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException
from backend.schemas.recommendations import RecommendationRequest
from backend.services.accepted_context import read_context, sign_context
from backend.services.recommendations import RecommendationService
from backend_fixtures import mocked_model_client


class AcceptedContextTests(TestCase):
    def setUp(self):
        key = patch.dict('os.environ', {'ITINERARY_SIGNING_KEY': 'unit-test-only-signing-secret-32-bytes'})
        key.start(); self.addCleanup(key.stop)
        self.client = self.enterContext(mocked_model_client())
        self.base = dict(session_id='session-a', tripworld_region_id='Q35765',
                         visited_place_ids=['a1-mamas', 'a1-golf'])
        self.payload = dict(**self.base, current_place_ids=['a1-kyocera', 'demo-market', 'demo-garden', 'a1-weekenders'],
                            feedback=[dict(place_id='a1-kyocera', vote='dislike'), dict(place_id='demo-market', vote='like')])

    def generate(self):
        with patch('backend.services.agent.interpret', return_value={'Art & culture': -1, 'Dining': 1}) as provider:
            response = self.client.post('/agent/feedback', json=self.payload)
            self.assertEqual(response.status_code, 200, response.text)
            provider.assert_awaited_once()
        return response.json()

    def test_browsing_reuses_accepted_ranking_without_provider(self):
        generated = self.generate()
        with patch('backend.services.agent.interpret') as provider:
            for bounds in [None, dict(west=135.76, east=135.79, south=35, north=35.02)]:
                response = self.client.post('/recommendations', json=dict(**self.base, bounds=bounds,
                                                                         accepted_context=generated['accepted_context']))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['results'], generated['results'])
            provider.assert_not_called()
        self.assertEqual(generated['results'][1]['id'], 'demo-market')

    def test_vote_outside_viewport_is_valid_and_excluded_after_returning(self):
        self.payload['bounds'] = dict(west=135.76, east=135.77, south=35, north=35.01)
        self.payload['current_place_ids'] = ['demo-market', 'a1-weekenders']
        generated = self.generate()  # Museum vote is not in bounds/current IDs.
        self.assertEqual([p['id'] for p in generated['results']], ['demo-market', 'a1-weekenders'])
        response = self.client.post('/recommendations', json=dict(**self.base, accepted_context=generated['accepted_context']))
        self.assertNotIn('a1-kyocera', [p['id'] for p in response.json()['results']])

    def test_history_order_is_not_session_identity(self):
        token = self.generate()['accepted_context']
        base = {**self.base, 'visited_place_ids': list(reversed(self.base['visited_place_ids']))}
        self.assertEqual(self.client.post('/recommendations', json=dict(**base, accepted_context=token)).status_code, 200)

    def test_tampering_and_cross_session_trip_history_rejected(self):
        token = self.generate()['accepted_context']
        for changed in [dict(session_id='other'), dict(tripworld_region_id='Q84'),
                        dict(dest_month=7), dict(home_region_id='Q84'),
                        dict(visited_place_ids=['a1-mamas']), dict(accepted_context='bad.' + token.split('.')[1]),
                        dict(accepted_context=token+'x')]:
            with self.subTest(changed=changed):
                payload = {**self.base, 'accepted_context': token, **changed}
                self.assertEqual(self.client.post('/recommendations', json=payload).status_code, 409)

    def test_expired_token_requires_explicit_generation_to_renew(self):
        token = self.generate()['accepted_context']
        request = RecommendationRequest(**self.base, accepted_context=token)
        context = read_context(request)
        context.expires_at = int(time.time())-1
        expired = sign_context(context)
        self.assertEqual(self.client.post('/recommendations', json=dict(**self.base, accepted_context=expired)).status_code, 409)
        self.payload['accepted_context'] = expired
        with patch('backend.services.agent.interpret') as provider:
            renewed = self.client.post('/agent/feedback', json=self.payload)
            self.assertEqual(renewed.status_code, 200, renewed.text)
            provider.assert_not_called()
        renewed = renewed.json()['accepted_context']
        self.assertNotEqual(renewed, expired)
        self.assertEqual(self.client.post('/recommendations', json=dict(**self.base, accepted_context=renewed)).status_code, 200)

    def test_context_bound_to_retrieval_version_and_scores(self):
        token = self.generate()['accepted_context']
        service = self.client.app_state["recommendation_service"]
        pool = service.get_candidates(RecommendationRequest(**self.base))
        changed = replace(pool.candidates[0], raw_model_score=0.08)
        for new_pool in (replace(pool, retrieval_version="next-retrieval"),
                         replace(pool, candidates=(changed, *pool.candidates[1:]))):
            with (patch.object(RecommendationService, 'get_candidates', return_value=new_pool),
                  patch('backend.services.agent.interpret') as provider):
                payload = {**self.base, 'accepted_context': token}
                self.assertEqual(self.client.post('/recommendations', json=payload).status_code, 409)
                self.assertEqual(self.client.post('/agent/feedback', json={**self.payload, **payload}).status_code, 409)
                provider.assert_not_called()

    def test_missing_signing_key_fails_before_provider_but_plain_browsing_works(self):
        with patch.dict('os.environ', {'ITINERARY_SIGNING_KEY': ''}), patch('backend.services.agent.interpret') as provider:
            self.assertEqual(self.client.post('/agent/feedback', json=self.payload).status_code, 503)
            self.assertEqual(self.client.post('/recommendations', json=self.base).status_code, 200)
            provider.assert_not_called()

    def test_dislike_every_result_and_restore_without_provider_when_no_votes(self):
        self.payload['feedback'] = [dict(place_id=i, vote='dislike') for i in self.payload['current_place_ids']]
        with patch('backend.services.agent.interpret', return_value={'Art & culture': -1, 'Dining': -1, 'Outdoors': -1, 'Café': -1}):
            empty = self.client.post('/agent/feedback', json=self.payload).json()
        self.assertEqual(empty['results'], [])
        response = self.client.post('/recommendations', json=dict(**self.base, accepted_context=empty['accepted_context']))
        self.assertEqual(response.json()['results'], [])
        self.payload.update(feedback=[], current_place_ids=[], accepted_context=empty['accepted_context'])
        with patch('backend.services.agent.interpret') as provider:
            response = self.client.post('/agent/feedback', json=self.payload)
            self.assertEqual(len(response.json()['results']), 4)
            provider.assert_not_called()

    def test_failed_generation_does_not_invalidate_prior_context(self):
        token = self.generate()['accepted_context']
        with patch('backend.services.agent.interpret', side_effect=HTTPException(503, 'Simulated provider failure')):
            self.assertEqual(self.client.post('/agent/feedback', json=self.payload).status_code, 503)
        self.assertEqual(self.client.post('/recommendations', json=dict(**self.base, accepted_context=token)).status_code, 200)

    def test_unsigned_weights_and_invalid_ids_rejected_before_provider(self):
        with patch('backend.services.agent.interpret') as provider:
            for changed in [dict(weights={'Dining': 1}), dict(feedback=[dict(place_id='a1-mamas', vote='like')]),
                            dict(current_place_ids=['demo-market', 'demo-market'])]:
                self.assertEqual(self.client.post('/agent/feedback', json={**self.payload, **changed}).status_code, 422)
            provider.assert_not_called()
