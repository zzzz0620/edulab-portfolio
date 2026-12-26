from django.test import SimpleTestCase


class PublicEntryTests(SimpleTestCase):
    def test_health_and_landing_do_not_need_external_services(self):
        self.assertEqual(self.client.get('/healthz').json(), {'status': 'ok', 'service': 'university'})
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/login/').status_code, 200)
