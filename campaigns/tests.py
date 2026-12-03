import io
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.datastructures import MultiValueDict

from plasmids.models import Collection, MappingEntry, MappingTable, Plasmid

from .forms import SimForm
from .gel import (
    count_result_plasmids,
    list_result_gels,
    read_result_gel_file,
    render_undigested_gel,
)
from .models import CampaignTemplate, Simulation
from .services import (
    SimulationError,
    analyze_result,
    build_cli_cmd,
    build_conc_f,
    import_col_from_arch,
    list_res_files,
    run_sim,
)

User = get_user_model()


def _mk_user(uname: str, email: str, pwd: str = "secret1234"):
    flds = {f.name for f in User._meta.get_fields()}
    kw = {"password": pwd}
    if "username" in flds:
        kw["username"] = uname
    if "email" in flds:
        kw["email"] = email
    return User.objects.create_user(**kw)


def _mk_zip(fs: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for n, c in fs.items():
            zf.writestr(n, c)
    return buf.getvalue()


def _mk_tgz(fs: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for n, c in fs.items():
            info = tarfile.TarInfo(name=n)
            info.size = len(c)
            tf.addfile(info, io.BytesIO(c))
    return buf.getvalue()


class SimTestMixin:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._mdir = tempfile.mkdtemp(prefix="camp_test_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._mdir, ignore_errors=True)
        super().tearDownClass()

    def mk_tpl(self, name="campaign.xlsx"):
        return SimpleUploadedFile(
            name,
            b"PK\x03\x04fake-xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def mk_zip_f(self, name="plasmids.zip"):
        data = _mk_zip(
            {
                "pYTK001.gb": b"LOCUS       pYTK001 8 bp DNA circular\nORIGIN\n1 acgtacgt\n//\n",
                "sub/pYTK002.fasta": b">pYTK002\nACGTACGT\n",
            }
        )
        return SimpleUploadedFile(name, data, content_type="application/zip")

    def mk_map(self, name="mapping.csv"):
        return SimpleUploadedFile(
            name,
            b"name,id\nPartA,pYTK001\nPartB,pYTK002\n",
            content_type="text/csv",
        )

    def mk_col_obj(self, name, owner, is_public=False):
        col = Collection.objects.create(name=name, owner=owner, is_public=is_public)
        p = Plasmid.objects.create(
            pid="pYTK001",
            name="PartA",
            sequence="ACGTACGT",
            length=8,
            genbank="LOCUS       pYTK001 8 bp DNA circular\nORIGIN\n1 acgtacgt\n//\n",
        )
        col.plasmids.add(p)
        return col

    def mk_map_obj(self, name, owner, is_public=False):
        mt = MappingTable.objects.create(name=name, owner=owner, is_public=is_public)
        MappingEntry.objects.create(table=mt, pid="pYTK001", name="PartA", type="1")
        return mt


class SimFormTests(SimTestMixin, TestCase):
    def setUp(self):
        self.u1 = _mk_user("alice", "alice@example.com")
        self.u2 = _mk_user("bob", "bob@example.com")
        self.c1 = self.mk_col_obj("Col Alice", self.u1, is_public=False)
        self.cpub = self.mk_col_obj("Col Pub", self.u2, is_public=True)
        self.c2 = self.mk_col_obj("Col Bob", self.u2, is_public=False)
        self.m1 = self.mk_map_obj("Map Alice", self.u1, is_public=False)
        self.m2 = self.mk_map_obj("Map Bob", self.u2, is_public=False)

    def test_qs_scope(self):
        f = SimForm(user=self.u1)
        cids = set(f.fields["collections"].queryset.values_list("id", flat=True))
        mids = set(f.fields["mapping_tables"].queryset.values_list("id", flat=True))
        self.assertIn(self.c1.id, cids)
        self.assertIn(self.cpub.id, cids)
        self.assertNotIn(self.c2.id, cids)
        self.assertIn(self.m1.id, mids)
        self.assertNotIn(self.m2.id, mids)

    def test_anon_qs_scope_public_only(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            mpub = self.mk_map_obj("Map Pub", None, is_public=True)
            tpub = CampaignTemplate.objects.create(
                name="Tpl Pub", owner=None, is_public=True, file=self.mk_tpl("pub.xlsx")
            )
            CampaignTemplate.objects.create(
                name="Tpl Priv", owner=self.u1, is_public=False, file=self.mk_tpl("priv.xlsx")
            )
            f = SimForm(user=None)
            for fname in SimForm.UPLOAD_FIELDS:
                self.assertNotIn(fname, f.fields)
            cids = set(f.fields["collections"].queryset.values_list("id", flat=True))
            mids = set(f.fields["mapping_tables"].queryset.values_list("id", flat=True))
            tids = set(f.fields["public_template"].queryset.values_list("id", flat=True))
            self.assertEqual(cids, {self.cpub.id})
            self.assertEqual(mids, {mpub.id})
            self.assertEqual(tids, {tpub.id})

    def test_anon_cannot_upload_files(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            mpub = self.mk_map_obj("Map Pub", None, is_public=True)
            tpub = CampaignTemplate.objects.create(
                name="Tpl Pub", owner=None, is_public=True, file=self.mk_tpl("pub.xlsx")
            )
            f = SimForm(
                data={
                    "public_template": tpub.pk,
                    "collections": [self.cpub.pk],
                    "mapping_tables": [mpub.pk],
                },
                files={"filled_template": self.mk_tpl("evil.xlsx")},
                user=None,
            )
            self.assertFalse(f.is_valid())
            self.assertIn("__all__", f.errors)

    def test_valid_existing(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            f = SimForm(
                data={"collections": [self.c1.pk], "mapping_tables": [self.m1.pk]},
                files={"filled_template": self.mk_tpl()},
                user=self.u1,
            )
            self.assertTrue(f.is_valid(), f.errors)
            sim = f.save_all(user=self.u1)
            self.assertEqual(sim.user, self.u1)
            self.assertEqual(sim.collections.count(), 1)
            self.assertEqual(sim.mapping_tables.count(), 1)

    def test_valid_uploads(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            fs = MultiValueDict(
                {
                    "filled_template": [self.mk_tpl()],
                    "new_col_f": [self.mk_zip_f("arc.zip")],
                    "new_map_fs": [self.mk_map("m1.csv"), self.mk_map("m2.csv")],
                }
            )
            f = SimForm(
                data={"new_col_name": "Ma col", "new_map_name": "Map"},
                files=fs,
                user=self.u1,
            )
            self.assertTrue(f.is_valid(), f.errors)
            sim = f.save_all(user=self.u1)
            self.assertEqual(sim.collections.count(), 1)
            col = sim.collections.first()
            self.assertEqual(col.name, "Ma col")
            self.assertEqual(col.plasmids.count(), 2)
            self.assertEqual(sim.mapping_tables.count(), 2)
            self.assertEqual(sim.mapping_tables.first().entries.count(), 2)

    def test_missing_required(self):
        f1 = SimForm(
            data={"mapping_tables": [self.m1.pk]},
            files={"filled_template": self.mk_tpl()},
            user=self.u1,
        )
        self.assertFalse(f1.is_valid())

        f2 = SimForm(
            data={"collections": [self.c1.pk]},
            files={"filled_template": self.mk_tpl()},
            user=self.u1,
        )
        self.assertFalse(f2.is_valid())

    def test_bad_archives(self):
        bad = SimpleUploadedFile("bad.zip", _mk_zip({"notes.txt": b"none"}), content_type="application/zip")
        f1 = SimForm(
            data={"mapping_tables": [self.m1.pk]},
            files={"filled_template": self.mk_tpl(), "new_col_f": bad},
            user=self.u1,
        )
        self.assertFalse(f1.is_valid())
        self.assertIn("new_col_f", f1.errors)

        evil = SimpleUploadedFile("e.zip", _mk_zip({"../x.gb": b"LOCUS x"}), content_type="application/zip")
        f2 = SimForm(
            data={"mapping_tables": [self.m1.pk]},
            files={"filled_template": self.mk_tpl(), "new_col_f": evil},
            user=self.u1,
        )
        self.assertFalse(f2.is_valid())
        self.assertIn("new_col_f", f2.errors)

    def test_optional_params(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            f = SimForm(
                data={
                    "collections": [self.c1.pk],
                    "mapping_tables": [self.m1.pk],
                    "enzymes": "NotI, BsaI",
                    "primers": "P84,P134; P10,P20",
                    "plasmid_C_txt": "pYTK001=150\npYTK002=90.5",
                    "default_concentration": "200",
                    "expectd_C_out": "2.5",
                    "out_V": "10",
                    "enz_buf_V": "1.5",
                    "min_punc_V": "1.0",
                    "punc_V_10x": "2.0",
                    "min_rem_V": "5.0",
                    "extra_dil": "well_volume=200",
                },
                files={
                    "filled_template": self.mk_tpl(),
                    "primers_f": SimpleUploadedFile("p.csv", b"name,seq\nP84,ACGT\n", content_type="text/csv"),
                    "conc_f": SimpleUploadedFile("c.csv", b"plasmid_id,concentration\npYTK003,120\n", content_type="text/csv"),
                },
                user=self.u1,
            )
            self.assertTrue(f.is_valid(), f.errors)
            sim = f.save_all(user=self.u1)
            self.assertEqual(sim.get_enzymes(), ["NotI", "BsaI"])
            self.assertEqual(sim.get_primers(), [("P84", "P134"), ("P10", "P20")])
            self.assertEqual(sim.plasmid_C, {"pYTK001": 150.0, "pYTK002": 90.5})
            dil = sim.get_dil_kwargs()
            self.assertEqual(dil["default_mass_concentration"], 200.0)
            self.assertEqual(dil["expected_concentration_in_output"], 2.5)
            self.assertEqual(dil["enzyme_and_buffer_volume"], 1.5)
            self.assertEqual(dil["well_volume"], 200.0)

    def test_invalid_primers_and_vol(self):
        f = SimForm(
            data={
                "collections": [self.c1.pk],
                "mapping_tables": [self.m1.pk],
                "primers": "P84_only",
                "out_V": "5",
                "enz_buf_V": "6",
            },
            files={"filled_template": self.mk_tpl()},
            user=self.u1,
        )
        self.assertFalse(f.is_valid())
        self.assertIn("primers", f.errors)
        self.assertIn("enz_buf_V", f.errors)


class SimServiceTests(SimTestMixin, TestCase):
    def setUp(self):
        self.u = _mk_user("claire", "claire@example.com")

    def test_import_tgz(self):
        tgz = SimpleUploadedFile(
            "p.tar.gz",
            _mk_tgz({"d/p1.gb": b"LOCUS p1\nORIGIN\n1 acgt\n//\n", "README.md": b"x"}),
            content_type="application/gzip",
        )
        col = import_col_from_arch(tgz, "TgzCol", self.u)
        self.assertEqual(col.plasmids.count(), 1)
        self.assertEqual(col.plasmids.first().pid, "p1")

    def test_merge_conc(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            sim = Simulation.objects.create(
                user=self.u,
                filled_template=self.mk_tpl(),
                conc_f=SimpleUploadedFile("c.csv", b"plasmid_id,concentration\np1,100\np2,200\n", content_type="text/csv"),
                plasmid_C={"p2": 250.0, "p3": 75.0},
            )
            with tempfile.TemporaryDirectory() as tmp:
                cp = build_conc_f(sim, Path(tmp))
                self.assertIsNotNone(cp)
                txt = cp.read_text(encoding="utf-8")
                self.assertIn("p1,100.0", txt)
                self.assertIn("p2,250.0", txt)
                self.assertIn("p3,75.0", txt)

    def test_cli_cmd(self):
        cmd = build_cli_cmd(
            exe=["insillyclo"],
            tpl_p=Path("/tmp/t.xlsx"),
            map_fs=[Path("/tmp/m1.csv"), Path("/tmp/m2.csv")],
            p_dir=Path("/tmp/p"),
            out_dir=Path("/tmp/o"),
            enzs=["NotI", "BsaI"],
            pairs=[("P84", "P134")],
            prim_f=Path("/tmp/pr.csv"),
            conc_p=Path("/tmp/c.csv"),
            dil={"default_mass_concentration": 200.0, "enzyme_and_buffer_volume": 1.0},
        )
        self.assertIn("--input-template-filled", cmd)
        self.assertEqual(cmd.count("--input-parts-file"), 2)
        self.assertEqual(cmd.count("--restriction-enzyme-gel"), 2)
        self.assertIn("P84,P134", cmd)
        self.assertIn("--primers-file", cmd)
        self.assertIn("--concentration-file", cmd)
        self.assertIn("--default-mass-concentration", cmd)
        self.assertIn("--enzyme-and-buffer-volume", cmd)

    def test_run_success(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            col = self.mk_col_obj("C", self.u)
            mp = self.mk_map_obj("M", self.u)
            sim = Simulation.objects.create(
                user=self.u, filled_template=self.mk_tpl(), enzymes="NotI", default_concentration=150.0
            )
            sim.collections.add(col)
            sim.mapping_tables.add(mp)

            def fake_exec(**kw):
                od: Path = kw["out_dir"]
                (od / "assembled_01.gb").write_text("LOCUS ok", encoding="utf-8")
                (od / "dilutions.csv").write_text("well,vol\nA1,5\n", encoding="utf-8")

            with mock.patch("campaigns.services._exec_isc", side_effect=fake_exec):
                run_sim(sim)

            sim.refresh_from_db()
            self.assertEqual(sim.status, Simulation.Status.SUCCESS)
            self.assertEqual(list_res_files(sim), ["assembled_01.gb", "dilutions.csv"])

    def test_run_fail(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            col = self.mk_col_obj("C", self.u)
            mp = self.mk_map_obj("M", self.u)
            sim = Simulation.objects.create(user=self.u, filled_template=self.mk_tpl())
            sim.collections.add(col)
            sim.mapping_tables.add(mp)

            with mock.patch("campaigns.services._exec_isc", side_effect=SimulationError("Manquant")):
                with self.assertRaises(SimulationError):
                    run_sim(sim)

            sim.refresh_from_db()
            self.assertEqual(sim.status, Simulation.Status.FAILED)
            self.assertIn("Manquant", sim.err_msg)


class SimViewTests(SimTestMixin, TestCase):
    def setUp(self):
        self.u1 = _mk_user("diane", "diane@example.com")
        self.u2 = _mk_user("eve", "eve@example.com")

    def test_anon_access_and_public_templates(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            pub_tpl = CampaignTemplate.objects.create(
                name="Public Template", owner=None, is_public=True, file=self.mk_tpl("pub.xlsx")
            )
            priv_tpl = CampaignTemplate.objects.create(
                name="Private Template", owner=self.u1, is_public=False, file=self.mk_tpl("priv.xlsx")
            )

            for name in ("campaigns:simulation_list", "campaigns:simulation_create", "campaigns:template_list"):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

            r_tpl = self.client.get(reverse("campaigns:template_list"))
            self.assertContains(r_tpl, "Public Template")
            self.assertNotContains(r_tpl, "Private Template")

            self.assertEqual(
                self.client.get(reverse("campaigns:template_download", args=[pub_tpl.pk])).status_code,
                200,
            )
            self.assertEqual(
                self.client.get(reverse("campaigns:template_download", args=[priv_tpl.pk])).status_code,
                404,
            )

    def test_anon_simulation_flow_and_session_isolation(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            cpub = self.mk_col_obj("Public Col", None, is_public=True)
            mpub = self.mk_map_obj("Public Map", None, is_public=True)
            tpub = CampaignTemplate.objects.create(
                name="Public Template", owner=None, is_public=True, file=self.mk_tpl("pub.xlsx")
            )

            # Anonymous form page must not render any file inputs
            r_form = self.client.get(reverse("campaigns:simulation_create"))
            self.assertEqual(r_form.status_code, 200)
            self.assertNotContains(r_form, 'type="file"')

            # Attempting to upload a file while anonymous is rejected
            r_upload = self.client.post(
                reverse("campaigns:simulation_create"),
                data={
                    "public_template": tpub.pk,
                    "collections": [cpub.pk],
                    "mapping_tables": [mpub.pk],
                    "new_col_f": self.mk_zip_f(),
                },
            )
            self.assertEqual(r_upload.status_code, 200)
            self.assertEqual(Simulation.objects.count(), 0)

            def fake_run(sim):
                sim.status = Simulation.Status.SUCCESS
                sim.result.save(
                    f"simulation_{sim.pk}_results.zip",
                    SimpleUploadedFile("r.zip", _mk_zip({"anon_out.gb": b"LOCUS out"}), content_type="application/zip"),
                    save=False,
                )
                sim.save(update_fields=["status", "result"])
                return sim

            with mock.patch("campaigns.views.run_sim", side_effect=fake_run) as m:
                r = self.client.post(
                    reverse("campaigns:simulation_create"),
                    data={
                        "public_template": tpub.pk,
                        "collections": [cpub.pk],
                        "mapping_tables": [mpub.pk],
                    },
                )
                self.assertEqual(r.status_code, 302)
                m.assert_called_once()

            sim = Simulation.objects.get(user__isnull=True)
            self.assertEqual(sim.filled_template.name, tpub.file.name)
            self.assertEqual(self.client.get(reverse("campaigns:simulation_detail", args=[sim.pk])).status_code, 200)
            self.assertContains(self.client.get(reverse("campaigns:simulation_list")), str(sim.pk))
            self.assertEqual(
                self.client.get(reverse("campaigns:simulation_download_result", args=[sim.pk])).status_code,
                200,
            )
            with mock.patch("campaigns.views.run_sim", side_effect=fake_run) as m_rerun:
                r_re = self.client.post(reverse("campaigns:simulation_rerun", args=[sim.pk]))
                self.assertEqual(r_re.status_code, 302)
                m_rerun.assert_called_once()

            # A different anonymous session cannot see or download this simulation
            other_anon = Client()
            self.assertEqual(
                other_anon.get(reverse("campaigns:simulation_detail", args=[sim.pk])).status_code,
                404,
            )
            self.assertEqual(
                other_anon.get(reverse("campaigns:simulation_download_result", args=[sim.pk])).status_code,
                404,
            )

            # An authenticated user also cannot access an anonymous simulation
            self.client.force_login(self.u1)
            self.assertEqual(
                self.client.get(reverse("campaigns:simulation_detail", args=[sim.pk])).status_code,
                404,
            )

    def test_crud_and_isolation(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            self.client.force_login(self.u1)

            def fake_run(sim):
                sim.status = Simulation.Status.SUCCESS
                sim.result.save(
                    f"simulation_{sim.pk}_results.zip",
                    SimpleUploadedFile("r.zip", _mk_zip({"out.gb": b"LOCUS out"}), content_type="application/zip"),
                    save=False,
                )
                sim.save(update_fields=["status", "result"])
                return sim

            with mock.patch("campaigns.views.run_sim", side_effect=fake_run) as m:
                r = self.client.post(
                    reverse("campaigns:simulation_create"),
                    data={
                        "filled_template": self.mk_tpl(),
                        "new_col_f": self.mk_zip_f(),
                        "new_map_fs": self.mk_map(),
                        "enzymes": "NotI",
                        "default_concentration": "200",
                    },
                )
                self.assertEqual(r.status_code, 302)
                m.assert_called_once()

            sim = Simulation.objects.get(user=self.u1)
            r_det = self.client.get(reverse("campaigns:simulation_detail", args=[sim.pk]))
            self.assertEqual(r_det.status_code, 200)
            self.assertContains(r_det, "out.gb")

            r_dl = self.client.get(reverse("campaigns:simulation_download_result", args=[sim.pk]))
            self.assertEqual(r_dl.status_code, 200)
            self.assertIn("attachment;", r_dl["Content-Disposition"])

            self.client.force_login(self.u2)
            self.assertEqual(
                self.client.get(reverse("campaigns:simulation_detail", args=[sim.pk])).status_code,
                404,
            )
            self.assertEqual(
                self.client.get(reverse("campaigns:simulation_download_result", args=[sim.pk])).status_code,
                404,
            )


class ResultAnalysisTests(SimTestMixin, TestCase):
    """Analyse du zip de resultats : parsing, robustesse, affichage."""

    FIXTURE = Path(__file__).parent / "tests_data" / "simulation_3_results.zip"

    def mk_sim_with_result(self, result_bytes, name="r.zip", user=None):
        sim = Simulation.objects.create(
            name="Analyse test",
            user=user,
            filled_template=self.mk_tpl(),
        )
        sim.result.save(name, SimpleUploadedFile(name, result_bytes, content_type="application/zip"), save=False)
        sim.save(update_fields=["result"])
        return sim

    def test_parse_real_result_zip(self):
        sim = self.mk_sim_with_result(self.FIXTURE.read_bytes())
        a = analyze_result(sim)
        self.assertIsNotNone(a)
        self.assertEqual(a["count"], 75)
        self.assertEqual(dict(a["types"])["TU1"], 24)
        self.assertEqual(a["parts_total"], 37)
        self.assertEqual(a["parts_top"][0], ("pYTK095", 75))
        self.assertEqual(len(a["plasmids"]), 75)
        self.assertEqual(a["plasmids"][0]["length"], 4392)

    def test_broken_or_empty_zip_returns_none(self):
        self.assertIsNone(analyze_result(self.mk_sim_with_result(b"pas un zip")))
        self.assertIsNone(analyze_result(self.mk_sim_with_result(_mk_zip({"readme.txt": b"nothing"}))))

    def test_detail_page_shows_analysis_and_is_paginated(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            u = _mk_user("analyste", "analyste@example.com")
            self.client.force_login(u)
            sim = self.mk_sim_with_result(self.FIXTURE.read_bytes(), user=u)
            r = self.client.get(reverse("campaigns:simulation_detail", args=[sim.pk]))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "Analyse des résultats")
            self.assertContains(r, "Répartition par type")
            self.assertContains(r, "pYTK095")
            self.assertContains(r, "pIB001")
            self.assertEqual(len(r.context["plasmid_page"].object_list), 25)
            self.assertTrue(r.context["plasmid_page"].has_next())
            r2 = self.client.get(reverse("campaigns:simulation_detail", args=[sim.pk]) + "?p=2")
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.context["plasmid_page"].number, 2)


class GelVisualizationTests(SimTestMixin, TestCase):
    """Tests de la génération de gels ADN via InSillyClo et de leur affichage."""

    FIXTURE = Path(__file__).parent / "tests_data" / "simulation_3_results.zip"

    def mk_sim(self, result_bytes, *, user=None, enzymes="", name="gel_r.zip"):
        sim = Simulation.objects.create(
            name="Gel test",
            user=user,
            enzymes=enzymes,
            filled_template=self.mk_tpl(),
        )
        sim.result.save(
            name,
            SimpleUploadedFile(name, result_bytes, content_type="application/zip"),
            save=False,
        )
        sim.save(update_fields=["result"])
        return sim

    def test_undigested_gel_renders_all_plasmids_via_insillyclo(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            sim = self.mk_sim(self.FIXTURE.read_bytes())
            self.assertEqual(count_result_plasmids(sim), 75)

            svg_bytes, ctype_svg = render_undigested_gel(sim, fmt="svg")
            self.assertIn("image/svg+xml", ctype_svg)
            self.assertIn(b"<svg", svg_bytes)

            png_bytes, ctype_png = render_undigested_gel(sim, fmt="png")
            self.assertEqual(ctype_png, "image/png")
            self.assertTrue(png_bytes.startswith(b"\x89PNG"))

    def test_pregenerated_gels_listing_and_safe_reading(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            zbytes = _mk_zip({
                "pIB001.gb": b"LOCUS       pIB001 8 bp DNA circular\nORIGIN\n1 acgtacgt\n//\n",
                "digestion.svg": b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
                "digestion.png": b"\x89PNG\r\n\x1a\n",
                "pcr.svg": b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
                "pIB001-digestion.svg": b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
                "secret.csv": b"a,b\n1,2\n",
            })
            sim = self.mk_sim(zbytes)
            gels = list_result_gels(sim)
            self.assertTrue(gels["has_any"])
            self.assertEqual([g["filename"] for g in gels["global"]], ["digestion.svg", "pcr.svg"])
            self.assertEqual(gels["global"][0]["png"], "digestion.png")
            self.assertIn("pIB001", gels["per_plasmid"])

            raw, ctype = read_result_gel_file(sim, "digestion.svg")
            self.assertEqual(ctype, "image/svg+xml")
            self.assertIn(b"<svg", raw)
            self.assertIsNone(read_result_gel_file(sim, "secret.csv"))
            self.assertIsNone(read_result_gel_file(sim, "../digestion.svg"))

    def test_gel_views_and_access_isolation(self):
        with override_settings(MEDIA_ROOT=self._mdir):
            u1 = _mk_user("gel_u1", "gel1@example.com")
            u2 = _mk_user("gel_u2", "gel2@example.com")
            zbytes = _mk_zip({
                "DB_produced_plasmid.csv": b"pID;Name;Type\npIB001;Test;TU1\n",
                "pIB001.gb": b"LOCUS       pIB001 16 bp DNA circular\nORIGIN\n1 gcggccgcaaaaaaaa\n//\n",
                "digestion.svg": b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
            })
            sim = self.mk_sim(zbytes, user=u1, enzymes="NotI")

            self.client.force_login(u1)
            r_det = self.client.get(reverse("campaigns:simulation_detail", args=[sim.pk]))
            self.assertEqual(r_det.status_code, 200)
            self.assertContains(r_det, "Gel non digéré")
            self.assertContains(r_det, "Digestion globale (InSillyClo)")

            r_svg = self.client.get(reverse("campaigns:simulation_gel_undigested", args=[sim.pk]) + "?download=1")
            self.assertEqual(r_svg.status_code, 200)
            self.assertIn("image/svg+xml", r_svg["Content-Type"])
            self.assertIn("attachment;", r_svg["Content-Disposition"])
            self.assertIn(b"<svg", r_svg.content)

            r_png = self.client.get(reverse("campaigns:simulation_gel_undigested", args=[sim.pk]) + "?fmt=png")
            self.assertEqual(r_png.status_code, 200)
            self.assertEqual(r_png["Content-Type"], "image/png")
            self.assertTrue(r_png.content.startswith(b"\x89PNG"))

            r_file = self.client.get(reverse("campaigns:simulation_gel_file", args=[sim.pk, "digestion.svg"]))
            self.assertEqual(r_file.status_code, 200)
            self.assertIn("image/svg+xml", r_file["Content-Type"])

            # Isolation pour un autre utilisateur
            self.client.force_login(u2)
            self.assertEqual(self.client.get(reverse("campaigns:simulation_gel_undigested", args=[sim.pk])).status_code, 404)
            self.assertEqual(
                self.client.get(reverse("campaigns:simulation_gel_file", args=[sim.pk, "digestion.svg"])).status_code,
                404,
            )
