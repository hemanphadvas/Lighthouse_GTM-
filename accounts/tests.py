from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from .models import User


@override_settings(SECURE_SSL_REDIRECT=False)
class AuthenticationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client(enforce_csrf_checks=True)
        self.data = {"email": "A@example.org", "password": "long secret phrase 849!"}
        self.assertEqual(self.client.get("/api/session/").status_code, 401)

    def post(self, action, **values):
        return self.client.post(
            f"/api/{action}/", data={**self.data, **values},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value,
        )

    def test_lifecycle(self):
        with self.assertLogs("accounts", level="INFO") as logs:
            self.assertEqual(self.post("signup").status_code, 201)
            user = User.objects.get(email="a@example.org")
            self.assertTrue(user.check_password(self.data["password"]))
            self.assertEqual(self.client.get("/api/session/").json(), {"email": user.email})
            self.assertEqual(self.post("logout").status_code, 200)
            self.assertEqual(self.post("login", password="wrong").status_code, 401)
            self.assertEqual(self.post("login").status_code, 200)
            cookie = self.client.cookies["sessionid"]
            self.assertTrue(cookie["httponly"])
            other = Client()
            other.cookies["sessionid"] = cookie.value
            self.assertEqual(other.get("/api/session/").status_code, 200)
            self.assertEqual(self.post("logout").status_code, 200)
            self.assertEqual(other.get("/api/session/").status_code, 401)
            self.assertEqual(other.get("/app/").status_code, 302)
        for value in [user.email, self.data["password"], cookie.value]:
            self.assertNotIn(value, str(logs.output))

    def test_input_and_csrf(self):
        for action in ["login", "signup", "logout"]:
            self.assertEqual(self.client.post(f"/api/{action}/").status_code, 403)
        self.assertEqual(self.post("signup", email="invalid").status_code, 400)
        self.assertEqual(self.post("signup", password="123").status_code, 400)
        self.assertEqual(self.post("signup").status_code, 201)
        self.post("logout")
        self.assertEqual(self.post("signup", email="a@example.org").status_code, 409)
        self.assertEqual(User.objects.count(), 1)

    def test_throttle(self):
        for _ in range(15):
            self.post("login", email="invalid")
        self.assertEqual(self.post("login").status_code, 429)
