from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Collection, Plasmid

User = get_user_model()


class PublicPlasmidsAccessTests(TestCase):
    def setUp(self):
        self.u1 = User.objects.create_user(
            email="u1@example.com", password="Password123!", username="user1"
        )
        self.u2 = User.objects.create_user(
            email="u2@example.com", password="Password123!", username="user2"
        )

        self.pub_col = Collection.objects.create(
            name="Public Kit", owner=None, is_public=True
        )
        self.priv_col = Collection.objects.create(
            name="Private U1", owner=self.u1, is_public=False
        )

        self.pub_p = Plasmid.objects.create(
            pid="pPUB001", name="PublicPart", sequence="ACGT", length=4
        )
        self.priv_p = Plasmid.objects.create(
            pid="pPRIV001", name="PrivatePart", sequence="TGCA", length=4
        )
        self.pub_col.plasmids.add(self.pub_p)
        self.priv_col.plasmids.add(self.priv_p)

    def test_anonymous_sees_only_public_collections_and_plasmids(self):
        r_cols = self.client.get(reverse("plasmids:collection_list"))
        self.assertEqual(r_cols.status_code, 200)
        self.assertContains(r_cols, "Public Kit")
        self.assertNotContains(r_cols, "Private U1")

        self.assertEqual(
            self.client.get(reverse("plasmids:collection_detail", args=[self.pub_col.pk])).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("plasmids:collection_detail", args=[self.priv_col.pk])).status_code,
            404,
        )

        r_pl = self.client.get(reverse("plasmids:plasmid_list"))
        self.assertEqual(r_pl.status_code, 200)
        self.assertContains(r_pl, "pPUB001")
        self.assertNotContains(r_pl, "pPRIV001")

        self.assertEqual(
            self.client.get(reverse("plasmids:plasmid_detail", args=[self.pub_p.pk])).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("plasmids:plasmid_detail", args=[self.priv_p.pk])).status_code,
            404,
        )

    def test_authenticated_sees_public_and_own_only(self):
        self.client.force_login(self.u1)
        r_pl = self.client.get(reverse("plasmids:plasmid_list"))
        self.assertContains(r_pl, "pPUB001")
        self.assertContains(r_pl, "pPRIV001")

        self.client.force_login(self.u2)
        r_pl2 = self.client.get(reverse("plasmids:plasmid_list"))
        self.assertContains(r_pl2, "pPUB001")
        self.assertNotContains(r_pl2, "pPRIV001")
        self.assertEqual(
            self.client.get(reverse("plasmids:plasmid_detail", args=[self.priv_p.pk])).status_code,
            404,
        )
