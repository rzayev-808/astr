from importlib import import_module

from django.apps import apps
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from pricing.models import Pricing
from space.models import Space
from squads.models import Squad
from task.models import Comment, Project, Task
from user.models import User


def client_for(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


class TaskAccessTests(TestCase):
    """Task-ı yalnız girişi olan görür/silir/yaradır: space yaradanı/üzvü, squad üzvü, task üzvü."""

    def setUp(self):
        Pricing.objects.create(name="Free")
        self.owner = User.objects.create(email="owner@test.az", fullname="Owner")
        self.member = User.objects.create(email="member@test.az", fullname="Member")
        self.task_member = User.objects.create(email="tm@test.az", fullname="TM")
        self.stranger = User.objects.create(email="x@test.az", fullname="X")
        self.space = Space.objects.filter(creater_user=self.owner).first()
        self.space.members.add(self.member)
        self.squad = Squad.objects.create(name="Alpha", space=self.space)
        self.squad_member = User.objects.create(email="sq@test.az", fullname="Sq")
        self.squad.squad_members.add(self.squad_member)
        self.project = Project.objects.create(name="P", space=self.space)
        self.task = Task.objects.create(name="T1", squad=self.squad, deadline=timezone.now(),
                                        project=self.project, description="d", story_point="3")
        self.task.members.add(self.task_member)
        self.url = f"/task/api/{self.task.id}/"

    def test_anonymous_is_rejected(self):
        self.assertIn(APIClient().get("/task/api/").status_code, (401, 403))
        self.assertIn(APIClient().delete(self.url).status_code, (401, 403))
        self.assertTrue(Task.objects.filter(pk=self.task.id).exists())

    def test_owner_space_member_squad_member_and_task_member_can_see(self):
        for u in (self.owner, self.member, self.squad_member, self.task_member):
            self.assertEqual(client_for(u).get(self.url).status_code, 200, u.email)
            self.assertIn(self.task.id, [t["id"] for t in client_for(u).get("/task/api/").json()])

    def test_stranger_cannot_see_or_delete(self):
        # login olub, amma bu space-də deyil → başqa space-in squad task-larını görmür
        c = client_for(self.stranger)
        self.assertEqual(c.get(self.url).status_code, 404)
        self.assertEqual(c.get("/task/api/").json(), [])
        self.assertEqual(c.get(f"/task/api/?squad_id={self.squad.id}").json(), [])
        self.assertEqual(c.delete(self.url).status_code, 404)
        self.assertEqual(c.delete(f"/task/api/action/{self.task.id}").status_code, 404)
        self.assertTrue(Task.objects.filter(pk=self.task.id).exists())

    def test_create_only_in_accessible_squad(self):
        body = {"name": "New", "squad": self.squad.id, "deadline": "2030-01-01T10:00:00Z",
                "project": self.project.id, "description": "d", "story_point": "1"}
        self.assertEqual(client_for(self.stranger).post("/task/api/create/", body, format="json").status_code, 403)
        # dəvətlə gələn space üzvü squad-da task yarada bilir
        for u in (self.member, self.squad_member, self.owner):
            self.assertEqual(client_for(u).post("/task/api/create/", body, format="json").status_code, 201, u.email)

    def test_comment_only_on_accessible_task(self):
        body = {"user": self.stranger.id, "task": self.task.id, "comment": "hi"}
        self.assertEqual(client_for(self.stranger).post("/task/api/add/comment/", body, format="json").status_code, 403)
        body = {"user": self.member.id, "task": self.task.id, "comment": "hi"}
        self.assertEqual(client_for(self.member).post("/task/api/add/comment/", body, format="json").status_code, 201)
        self.assertEqual(Comment.objects.filter(task=self.task).count(), 1)


class ProjectSpaceTests(TestCase):
    """Project space-ə bağlıdır: space dəyişəndə yalnız həmin space-in project-ləri gəlir."""

    URL = "/task/api/project/"

    def setUp(self):
        Pricing.objects.create(name="Free")
        self.owner = User.objects.create(email="owner@test.az", fullname="Owner")
        self.stranger = User.objects.create(email="x@test.az", fullname="X")
        self.a = Space.objects.get(creater_user=self.owner)
        self.b = Space.objects.create(creater_user=self.owner, space_name="B", pricing_plans=self.a.pricing_plans)
        self.squad_a = Squad.objects.create(name="SA", space=self.a)
        self.squad_b = Squad.objects.create(name="SB", space=self.b)
        self.pa = Project.objects.create(name="PA", space=self.a)
        self.pb = Project.objects.create(name="PB", space=self.b)
        self.c = client_for(self.owner)

    def names(self, client, query=""):
        r = client.get(self.URL + query)
        self.assertEqual(r.status_code, 200, r.content)
        return sorted(p["name"] for p in r.json())

    def task(self, squad, project):
        return Task.objects.create(name="T", squad=squad, project=project, deadline=timezone.now(),
                                   description="d", story_point="1")

    def test_list_is_filtered_by_space(self):
        self.assertEqual(self.names(self.c, f"?space={self.a.id}"), ["PA"])
        self.assertEqual(self.names(self.c, f"?space={self.b.id}"), ["PB"])
        self.assertEqual(self.names(self.c), ["PA", "PB"])
        # front-end siyahını cavabdakı space id-si ilə süzür
        self.assertEqual({p["name"]: p["space"] for p in self.c.get(self.URL).json()},
                         {"PA": self.a.id, "PB": self.b.id})

    def test_stranger_cannot_see_change_or_delete(self):
        c = client_for(self.stranger)
        self.assertEqual(self.names(c), [])
        self.assertEqual(self.names(c, f"?space={self.a.id}"), [])
        url = f"{self.URL}{self.pa.id}/"
        self.assertEqual(c.get(url).status_code, 404)
        self.assertEqual(c.patch(url, {"name": "H"}, format="json").status_code, 404)
        self.assertEqual(c.delete(url).status_code, 404)
        self.assertTrue(Project.objects.filter(pk=self.pa.id, name="PA").exists())

    def test_squad_member_sees_only_that_spaces_projects(self):
        self.squad_a.squad_members.add(self.stranger)
        self.assertEqual(self.names(client_for(self.stranger)), ["PA"])

    def test_create(self):
        r = self.c.post(self.URL, {"name": "N", "space": self.b.id}, format="json")
        self.assertEqual((r.status_code, r.json()["space"]), (201, self.b.id))
        # bir neçə space-i olan space göndərməlidir; tək space-i olan üçün özü seçilir
        self.assertEqual(self.c.post(self.URL, {"name": "N"}, format="json").status_code, 400)
        c = client_for(self.stranger)
        r = c.post(self.URL, {"name": "N"}, format="json")
        self.assertEqual((r.status_code, r.json()["space"]), (201, Space.objects.get(creater_user=self.stranger).id))
        self.assertEqual(c.post(self.URL, {"name": "N", "space": self.a.id}, format="json").status_code, 403)

    def test_rename_allowed_but_space_is_fixed(self):
        url = f"{self.URL}{self.pa.id}/"
        self.assertEqual(self.c.patch(url, {"name": "PA2"}, format="json").status_code, 200)
        self.assertEqual(self.c.patch(url, {"space": self.b.id}, format="json").status_code, 400)
        self.pa.refresh_from_db()
        self.assertEqual((self.pa.name, self.pa.space_id), ("PA2", self.a.id))

    def test_task_project_must_be_in_squads_space(self):
        body = {"name": "T", "squad": self.squad_a.id, "deadline": "2030-01-01T10:00:00Z",
                "project": self.pb.id, "description": "d", "story_point": "1"}
        self.assertEqual(self.c.post("/task/api/create/", body, format="json").status_code, 400)
        r = self.c.post("/task/api/create/", {**body, "project": self.pa.id}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        url = f"/task/api/action/{r.json()['id']}"
        self.assertEqual(self.c.patch(url, {"project": self.pb.id}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(url, {"squad": self.squad_b.id}, format="json").status_code, 400)
        both = {"squad": self.squad_b.id, "project": self.pb.id}
        self.assertEqual(self.c.patch(url, both, format="json").status_code, 200)

    def test_old_task_with_mismatched_project_can_still_be_edited(self):
        t = self.task(self.squad_a, self.pb)
        r = self.c.patch(f"/task/api/action/{t.id}", {"status": "Done"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_migration_splits_shared_projects(self):
        shared = Project.objects.create(name="Shared")
        unused = Project.objects.create(name="Unused")
        a1, a2, b1 = (self.task(s, shared) for s in (self.squad_a, self.squad_a, self.squad_b))
        import_module("task.migrations.0011_fill_project_space").fill_project_space(apps, None)

        for obj in (shared, unused, a1, a2, b1):
            obj.refresh_from_db()
        self.assertEqual(shared.space, self.a)  # task-ı çox olan space əslini saxlayır
        self.assertEqual((a1.project, a2.project), (shared, shared))
        self.assertNotEqual(b1.project, shared)
        self.assertEqual((b1.project.name, b1.project.space), ("Shared", self.b))
        self.assertEqual(set(b1.history.values_list("project_id", flat=True)), {b1.project_id})
        self.assertIsNone(unused.space)
        self.assertEqual(Task.objects.count(), 3)
