from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

User = get_user_model()


class AccountsAdminAndProfileTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="StrongPassword123!",
            username="admin_user",
            last_name="Curie",
            first_name="Marie",
        )
        self.regular = User.objects.create_user(
            email="alice@example.com",
            password="StrongPassword123!",
            username="alice_dev",
            last_name="Lovelace",
            first_name="Ada",
        )

    def test_registration_saves_username_nom_and_sets_last_login(self):
        resp = self.client.post(
            reverse("Inscription"),
            data={
                "username": "rosalind_f",
                "last_name": "Franklin",
                "first_name": "Rosalind",
                "email": "rosalind@example.com",
                "password1": "ComplexPass123!",
                "password2": "ComplexPass123!",
            },
        )
        self.assertRedirects(resp, reverse("accueil"))
        u = User.objects.get(email="rosalind@example.com")
        self.assertEqual(u.username, "rosalind_f")
        self.assertEqual(u.last_name, "Franklin")
        self.assertEqual(u.first_name, "Rosalind")
        self.assertIsNotNone(u.last_login)

    def test_login_updates_last_login(self):
        self.assertIsNone(self.regular.last_login)
        resp = self.client.post(
            reverse("login_user"),
            data={"email": "alice@example.com", "password": "StrongPassword123!"},
        )
        self.assertRedirects(resp, reverse("accueil"))
        self.regular.refresh_from_db()
        self.assertIsNotNone(self.regular.last_login)

    def test_admin_user_list_permissions(self):
        url = reverse("admin_user_list")

        # Anonymous redirected to login
        r_anon = self.client.get(url)
        self.assertEqual(r_anon.status_code, 302)
        self.assertIn(reverse("login_user"), r_anon["Location"])

        # Non-staff forbidden
        self.client.force_login(self.regular)
        r_reg = self.client.get(url)
        self.assertEqual(r_reg.status_code, 403)

        # Staff allowed
        self.client.force_login(self.admin)
        r_admin = self.client.get(url)
        self.assertEqual(r_admin.status_code, 200)
        self.assertContains(r_admin, "alice_dev")
        self.assertContains(r_admin, "Lovelace")
        self.assertContains(r_admin, "alice@example.com")

    def test_admin_user_list_shows_last_login_and_search(self):
        never = User.objects.create_user(
            email="never@example.com",
            password="StrongPassword123!",
            username="never_in",
            last_name="Noether",
        )
        self.regular.last_login = timezone.now()
        self.regular.save(update_fields=["last_login"])

        self.client.force_login(self.admin)
        resp = self.client.get(reverse("admin_user_list"))
        self.assertContains(resp, "Jamais connectée")
        expected_date = timezone.localtime(self.regular.last_login).strftime("%d/%m/%Y %H:%M:%S")
        self.assertContains(resp, expected_date)

        resp_q = self.client.get(reverse("admin_user_list"), {"q": "Noether"})
        self.assertContains(resp_q, never.email)
        self.assertNotContains(resp_q, self.regular.email)

    def test_promote_and_demote_user(self):
        self.client.force_login(self.admin)
        url = reverse("toggle_admin_user", args=[self.regular.pk])

        # Promote
        resp = self.client.post(url)
        self.assertRedirects(resp, reverse("admin_user_list"))
        self.regular.refresh_from_db()
        self.assertTrue(self.regular.is_staff)
        self.assertTrue(self.regular.is_superuser)

        # Demote
        resp = self.client.post(url)
        self.assertRedirects(resp, reverse("admin_user_list"))
        self.regular.refresh_from_db()
        self.assertFalse(self.regular.is_staff)
        self.assertFalse(self.regular.is_superuser)

    def test_cannot_demote_self(self):
        self.client.force_login(self.admin)
        url = reverse("toggle_admin_user", args=[self.admin.pk])
        resp = self.client.post(url)
        self.assertRedirects(resp, reverse("admin_user_list"))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_staff)
